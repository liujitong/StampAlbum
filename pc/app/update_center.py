"""官网更新后台控制器：页面切换/关闭对话框后任务继续运行，供 UI 轮询状态。"""
from __future__ import annotations

import copy
import json
import logging
import threading
import time
from typing import Callable, Optional

from . import official
from .db import connect, get_meta, set_meta

log = logging.getLogger(__name__)


class UpdateController:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._state: dict = {}
        self._stop_event: Optional[threading.Event] = None
        self._thread: Optional[threading.Thread] = None
        self._listeners: list[Callable[[dict], None]] = []
        self._auto_fill_last_attempt = 0.0
        self._auto_fill_reason = ""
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
            except Exception:  # noqa: BLE001
                log.exception("更新状态监听器执行失败")

    def snapshot(self) -> dict:
        """返回与后台线程完全隔离的深拷贝快照，避免 json 序列化遍历到正在修改的对象。"""
        with self._lock:
            try:
                return copy.deepcopy(self._state)
            except Exception:  # noqa: BLE001
                log.exception("复制更新状态快照失败")
                return {}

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
              dry_run: bool = False, auto_fill: bool = False,
              auto_fill_reason: str = "") -> bool:
        if self.running:
            return False
        if not jobs:
            return False
        self._stop_event = threading.Event()
        stop_event = self._stop_event

        def on_change(snapshot: dict) -> None:
            # official.run_update_job 已传入独立快照；再复制一层防止监听器改动内部状态
            with self._lock:
                self._state = copy.deepcopy(snapshot)
            self._notify()

        def target() -> None:
            try:
                result = official.run_update_job(
                    self.db_path, jobs=jobs, mode=mode, concurrency=concurrency,
                    dry_run=dry_run, stop_event=stop_event, on_change=on_change,
                    auto_fill=auto_fill, auto_fill_reason=auto_fill_reason,
                )
            except Exception:  # noqa: BLE001
                log.exception("官网更新后台线程异常")
                with self._lock:
                    failed_state = copy.deepcopy(self._state) if isinstance(self._state, dict) else {}
                    failed_state["status"] = "failed"
                    failed_state["errors"] = list(failed_state.get("errors") or []) + [
                        "更新任务意外中断，详情已写入 error.log"
                    ]
                    self._state = failed_state
            else:
                with self._lock:
                    self._state = copy.deepcopy(result)
            finally:
                self._notify()
                final = self.snapshot()
                log.info(
                    "官网更新线程结束：id=%s status=%s added=%s updated=%s failed=%s",
                    final.get("id", ""), final.get("status", ""), final.get("added", 0),
                    final.get("updated", 0), final.get("failed", 0),
                )

        # 使用 run_update_job 返回的新字典，避免和旧 state 混用
        with self._lock:
            self._state = {
                "id": "", "status": "starting", "mode": mode, "mode_name": official.MODE_NAMES.get(mode, mode),
                "dry_run": bool(dry_run), "auto_fill": bool(auto_fill), "auto_fill_reason": auto_fill_reason,
                "concurrency": int(concurrency), "started_at": "",
                "total_jobs": len(jobs), "done_jobs": 0, "current": "", "fetched": 0, "added": 0,
                "updated": 0, "unchanged": 0, "missing": 0, "failed": 0, "results": [], "logs": [],
                "errors": [],
            }
        log.info("启动官网更新：jobs=%s mode=%s concurrency=%s dry_run=%s auto_fill=%s",
                 len(jobs), mode, concurrency, dry_run, auto_fill)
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
    def maybe_run_auto_fill(self, settings: dict) -> bool:
        """全新数据库或省份不完整时，后台按“仅新增”自动补齐全国 31 省网点记录。"""
        if self.running:
            return False
        if not bool(settings.get("auto_fill_enabled", True)):
            return False
        now = time.time()
        if now - self._auto_fill_last_attempt < 600:
            return False
        conn = connect(self.db_path)
        try:
            needed, reason = official.needs_national_fill(conn)
        finally:
            conn.close()
        if not needed:
            return False
        jobs = official.build_jobs(include_all=True)
        if not jobs:
            return False
        self._auto_fill_last_attempt = now
        self._auto_fill_reason = reason
        log.info("触发全国网点自动补齐：%s，省份任务 %s 个", reason, len(jobs))
        return self.start(
            jobs, mode="add", concurrency=int(settings.get("update_concurrency", 4) or 4),
            dry_run=False, auto_fill=True, auto_fill_reason=reason,
        )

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