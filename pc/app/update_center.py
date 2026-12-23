"""官网更新后台控制器：页面切换/关闭对话框后任务继续运行，供 UI 轮询状态。"""
from __future__ import annotations

import json
import threading
from typing import Callable, Optional

from . import official
from .db import connect, get_meta, set_meta


class UpdateController:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._state: dict = {}
        self._stop_event: Optional[threading.Event] = None
        self._thread: Optional[threading.Thread] = None
        self._listeners: list[Callable[[dict], None]] = []
        self._load_last()

    # ------------------------------------------------------------ 状态
    def _load_last(self) -> None:
        try:
            conn = connect(self.db_path)
            try:
                official.recover_stale_state(conn)
                raw = get_meta(conn, "update_job")
                if raw:
                    self._state = json.loads(raw)
            finally:
                conn.close()
        except Exception:
            self._state = {}

    def add_listener(self, callback: Callable[[dict], None]) -> None:
        self._listeners.append(callback)

    def _notify(self) -> None:
        snapshot = self.snapshot()
        for callback in list(self._listeners):
            try:
                callback(snapshot)
            except Exception:
                pass

    def snapshot(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self._state, ensure_ascii=False))

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def last_state(self) -> dict:
        return self.snapshot()

    def history(self) -> list[dict]:
        try:
            conn = connect(self.db_path)
            try:
                return official.update_history(conn)
            finally:
                conn.close()
        except Exception:
            return []

    # ------------------------------------------------------------ 启动/停止
    def start(self, jobs: list[dict], mode: str = "smart", concurrency: int = 4,
              dry_run: bool = False) -> bool:
        if self.running:
            return False
        if not jobs:
            return False
        self._stop_event = threading.Event()
        stop_event = self._stop_event

        def on_change(state: dict) -> None:
            with self._lock:
                self._state = state
            self._notify()

        def target() -> None:
            try:
                result = official.run_update_job(
                    self.db_path, jobs=jobs, mode=mode, concurrency=concurrency,
                    dry_run=dry_run, stop_event=stop_event, on_change=on_change,
                )
                with self._lock:
                    self._state = result
            finally:
                self._notify()

        # 使用 run_update_job 返回的新字典，避免和旧 state 混用
        with self._lock:
            self._state = {
                "id": "", "status": "starting", "mode": mode, "mode_name": official.MODE_NAMES.get(mode, mode),
                "dry_run": bool(dry_run), "concurrency": int(concurrency), "started_at": "",
                "total_jobs": len(jobs), "done_jobs": 0, "current": "", "fetched": 0, "added": 0,
                "updated": 0, "unchanged": 0, "missing": 0, "failed": 0, "results": [], "logs": [],
                "errors": [],
            }
        self._thread = threading.Thread(target=target, daemon=True, name="official-update")
        self._thread.start()
        return True

    def stop(self) -> None:
        if self._stop_event:
            self._stop_event.set()

    def wait(self, timeout: Optional[float] = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    # ------------------------------------------------------------ 调度
    def maybe_run_scheduled(self, settings: dict, jobs: Optional[list[dict]] = None,
                            now=None) -> bool:
        """检查月度计划是否到期；到期则在后台启动，并记录本月已执行。"""
        if self.running:
            return False
        conn = connect(self.db_path)
        try:
            last_auto = get_meta(conn, "auto_update_last")
        finally:
            conn.close()
        status = official.schedule_status(settings, last_auto, now=now)
        if not status["due"]:
            return False
        if jobs is None:
            scope = settings.get("auto_update_scope", "imported")
            if scope == "all":
                jobs = official.build_jobs(include_all=True)
            else:
                conn = connect(self.db_path)
                try:
                    from . import repo
                    provinces = repo.list_provinces(conn)
                finally:
                    conn.close()
                jobs = official.build_jobs(provinces)
        if not jobs:
            return False
        started = self.start(jobs, mode=str(settings.get("update_mode", "smart")),
                             concurrency=int(settings.get("update_concurrency", 4)), dry_run=False)
        if started:
            conn = connect(self.db_path)
            try:
                from datetime import datetime, date
                set_meta(conn, "auto_update_last", (now or datetime.now()).date().isoformat())
                conn.commit()
            finally:
                conn.close()
        return started