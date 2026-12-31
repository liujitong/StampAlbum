"""中国邮政官网数据接口与后台更新引擎（v3）。

能力：
- 分页抓取、失败重试、全局限速（对官网友好）
- 多区域任务并发（省/市/县粒度），网络并发、SQLite 写入串行
- 三种模式：add 仅新增 / smart 新增+字段更新 / full 新增+更新+缺失标记疑似撤销
- 试运行（dry-run）不改库
- 状态快照可持久化到 AppMeta，支持页面切换/后台继续、停止、恢复
- 月度定时调度辅助函数
"""
from __future__ import annotations

import copy
import json
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable, Optional

import requests

from . import regions, schedule
from .db import connect, get_meta, set_meta, utc_now, stable_office_uid, stable_postmark_uid

API_URL = "https://iframe.chinapost.com.cn/api/institutionalsite/findlist.do"
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Content-Type": "application/x-www-form-urlencoded",
    "Referer": "https://iframe.chinapost.com.cn/jsp/type/institutionalsite/SiteSearchJTApi.jsp?community=ChinaPostJT",
    "Accept": "*/*",
}
MISSING_MARK = "（疑似撤销）"
MAX_PAGES = 400
NATIONAL_FILL_META = "national_fill_v1"

# 官网字段 -> 数据库列
OFFICIAL_COLUMNS = {
    "zipcode": "ZipCode",
    "address": "Address",
    "flagjr": "Jinrong",
    "phone": "Phone",
    "time": "Time",
    "sitesuffix": "SiteSuffix",
}
FIELD_NAMES = {
    "province": "省", "city": "市", "county": "县", "sitename": "网点名称",
    "sitesuffix": "名称后缀", "zipcode": "邮编", "address": "地址",
    "flagjr": "金融业务", "phone": "电话", "time": "营业时间",
}
MODE_NAMES = {"add": "仅新增缺失网点", "smart": "智能更新（新增 + 字段同步）", "full": "全量校准（新增 + 更新 + 疑似撤销）"}


class OfficialError(Exception):
    pass


def generate_business_hours(day_flags) -> str:
    """兼容旧调用：生成“周一营业；周六不营业”的文本摘要。"""
    if not day_flags or len(day_flags) != 7:
        return "未知"
    return schedule.legacy_text(schedule.normalize_flags(day_flags))


def official_fields(item: dict) -> dict:
    flags = schedule.normalize_flags(item.get("dayFlags"))
    hours = schedule.pick_official_hours(item)
    return {
        "province": (item.get("province") or "").strip(),
        "city": (item.get("cities") or "").strip(),
        "county": (item.get("county") or "").strip(),
        "sitename": (item.get("sitename") or "").strip(),
        "sitesuffix": (item.get("sitenameSuffix") or "").strip(),
        "zipcode": (item.get("zipcode") or "").strip(),
        "address": (item.get("address") or "").strip(),
        "flagjr": (item.get("flagjr") or "").strip() or "否",
        "phone": (item.get("phone") or "").strip(),
        "time": schedule.summarize(flags, hours),
        "open_flags": flags,
        "open_hours": hours,
    }


def natural_key(province: str, city: str, county: str, sitename: str) -> tuple[str, str, str, str]:
    return (province or "").strip(), (city or "").strip(), (county or "").strip(), (sitename or "").strip()


class RateLimiter:
    def __init__(self, min_interval: float = 0.08):
        self.min_interval = max(0.0, min_interval)
        self._lock = threading.Lock()
        self._next_at = 0.0

    def wait(self) -> None:
        if self.min_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            wait_for = max(0.0, self._next_at - now)
            self._next_at = max(now, self._next_at) + self.min_interval
        if wait_for > 0:
            time.sleep(wait_for)


def _post_page(session: requests.Session, params: dict, timeout: float, retries: int,
               backoff: float, limiter: Optional[RateLimiter]) -> dict:
    last_error = ""
    for attempt in range(retries + 1):
        if limiter:
            limiter.wait()
        try:
            resp = session.post(API_URL, data=params, headers=HEADERS, timeout=timeout)
            resp.raise_for_status()
            resp.encoding = "utf-8"
            payload = resp.json()
            if payload.get("code") != 0 or not payload.get("success"):
                raise OfficialError(str(payload.get("msg") or payload)[:200])
            return payload
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            if attempt < retries:
                time.sleep(backoff * (2 ** attempt))
    raise OfficialError(f"请求失败：{last_error}")


@dataclass
class RegionFetch:
    items: list = field(default_factory=list)
    total: int = 0
    pages: int = 0
    ok: bool = True
    error: str = ""
    stopped: bool = False


def fetch_region_result(province: str, cities: str = "", county: str = "", sitename: str = "",
                        size: int = 100, session: Optional[requests.Session] = None,
                        limiter: Optional[RateLimiter] = None,
                        log: Optional[Callable[[str], None]] = None,
                        should_stop: Optional[Callable[[], bool]] = None,
                        retries: int = 3, timeout: float = 15.0, backoff: float = 0.5) -> RegionFetch:
    session = session or requests.Session()
    result = RegionFetch()
    if regions.is_excluded_province(province):
        if log:
            log("  港澳台不属于中国邮政网点范围，已跳过")
        return result
    page = 1
    total: Optional[int] = None
    while True:
        if should_stop and should_stop():
            result.stopped = True
            break
        if page > MAX_PAGES:
            result.error = "页数超过安全上限"
            result.ok = False
            break
        params = {
            "list": "", "community": "ChinaPostJT", "province": province,
            "cities": cities, "county": county, "size": size, "page": page,
        }
        if sitename:
            params["sitename"] = sitename
        try:
            payload = _post_page(session, params, timeout, retries, backoff, limiter)
        except OfficialError as exc:
            result.ok = False
            result.error = str(exc)
            if log:
                log(f"  请求失败：{exc}")
            break
        if total is None:
            total = int(payload.get("total") or 0)
            result.total = total
            if total == 0:
                if log:
                    log("  该区域无数据")
                break
            if log:
                log(f"  共 {total} 条记录")
        page_items = payload.get("list") or []
        result.items.extend(page_items)
        result.pages = page
        if log:
            log(f"  第 {page} 页：{len(page_items)} 条，累计 {len(result.items)} 条")
        if len(result.items) >= (total or 0) or len(page_items) < size:
            break
        page += 1
        if page > 1 and limiter is None:
            time.sleep(0.05)
    return result


def fetch_region(province: str, cities: str = "", county: str = "", sitename: str = "",
                 size: int = 100, log: Optional[Callable[[str], None]] = None,
                 should_stop: Optional[Callable[[], bool]] = None,
                 session: Optional[requests.Session] = None,
                 limiter: Optional[RateLimiter] = None) -> list[dict]:
    """兼容旧接口：返回网点列表（失败时返回已取到的部分）。"""
    return fetch_region_result(province, cities, county, sitename=sitename, size=size, log=log,
                               should_stop=should_stop, session=session, limiter=limiter).items


def fetch_single(province: str, cities: str, county: str, sitename: str,
                 log: Optional[Callable[[str], None]] = None,
                 session: Optional[requests.Session] = None) -> Optional[dict]:
    """查询单个网点：按名称包含匹配，优先完全一致。"""
    session = session or requests.Session()
    target = (sitename or "").strip()
    result = fetch_region_result(province, cities, county, sitename=target, log=log, session=session)
    items = result.items
    for item in items:
        if (item.get("sitename") or "").strip() == target:
            return item
    for item in items:
        name = (item.get("sitename") or "").strip()
        if name and target and (target in name or name in target):
            return item
    return items[0] if items and not target else None


def _load_existing(conn, province: str, city: str, county: str) -> tuple[dict, dict]:
    sql = ('SELECT * FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL AND "Province" = ?')
    params: list = [province]
    if city:
        sql += ' AND "City" = ?'
        params.append(city)
    if county:
        sql += ' AND "County" = ?'
        params.append(county)
    by_key: dict[tuple, object] = {}
    by_short: dict[tuple, object] = {}
    for row in conn.execute(sql, params).fetchall():
        key = natural_key(row["Province"] or "", row["City"] or "", row["County"] or "", row["Sitename"] or "")
        by_key.setdefault(key, row)
        by_short.setdefault((key[2], key[3]), row)
    return by_key, by_short


def apply_items_to_db(db_path: str, items: list[dict], mode: str = "smart", dry_run: bool = False,
                      scope_province: str = "", scope_city: str = "", scope_county: str = "") -> dict:
    """把一次抓取结果写入数据库（单事务），返回新增/更新/未变/缺失统计。"""
    stats = {"total": len(items), "added": 0, "updated": 0, "unchanged": 0, "missing": 0}
    if regions.is_excluded_province(scope_province) or not items or mode not in MODE_NAMES:
        return stats
    items = [item for item in items if not regions.is_excluded_province(item.get("province"))]
    stats["total"] = len(items)
    if not items:
        return stats
    conn = connect(db_path)
    now = utc_now()
    today = date.today().isoformat()
    try:
        conn.execute("BEGIN IMMEDIATE")
        by_key, by_short = _load_existing(conn, scope_province, scope_city, scope_county)
        seen_ids: set[int] = set()
        for item in items:
            f = official_fields(item)
            key = natural_key(f["province"], f["city"], f["county"], f["sitename"])
            if not key[3]:
                continue
            row = by_key.get(key) or by_short.get((f["county"], f["sitename"]))
            if row is not None:
                seen_ids.add(row["ID"])
                if mode == "add":
                    stats["unchanged"] += 1
                    continue
                changes = {}
                for field_key, column in OFFICIAL_COLUMNS.items():
                    incoming = f.get(field_key) or ""
                    current = (row[column] or "").strip()
                    if incoming and incoming != current:
                        if field_key == "time" and incoming == "未知":
                            continue
                        changes[column] = incoming
                incoming_flags = f.get("open_flags") or [None] * 7
                current_flags = schedule.row_flags(row)
                if schedule.flags_known(incoming_flags) and incoming_flags != current_flags:
                    for column, flag in zip(schedule.DAY_COLUMNS, incoming_flags):
                        changes[column] = flag
                incoming_hours = schedule.normalize_hours(f.get("open_hours"))
                if incoming_hours and incoming_hours != (row["OpenHours"] or "").strip():
                    changes["OpenHours"] = incoming_hours
                if changes:
                    stats["updated"] += 1
                    if not dry_run:
                        assignments = ", ".join(f'"{column}" = ?' for column in changes)
                        params = list(changes.values()) + [today, now, row["ID"]]
                        conn.execute(
                            f'UPDATE "PostOfficeInformation" SET {assignments}, '
                            f'"Update_time" = ?, "UpdatedAt" = ? WHERE "ID" = ?', params
                        )
                else:
                    stats["unchanged"] += 1
            else:
                stats["added"] += 1
                if dry_run:
                    continue
                uid = stable_office_uid(f["province"], f["city"], f["county"], f["sitename"])
                day_columns = ", ".join(f'"{column}"' for column in schedule.DAY_COLUMNS)
                day_marks = ", ".join("?" for _ in schedule.DAY_COLUMNS)
                cursor = conn.execute(
                    'INSERT INTO "PostOfficeInformation" '
                    '("Province", "City", "County", "Sitename", "ZipCode", "Jinrong", "Address", '
                    '"Phone", "Time", "SiteSuffix", "Update_time", "UID", "UpdatedAt", "Favorite", '
                    + day_columns + ', "OpenHours") '
                    'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ' + day_marks + ', ?)',
                    (f["province"] or None, f["city"] or None, f["county"] or None, f["sitename"] or None,
                     f["zipcode"] or None, f["flagjr"] or None, f["address"] or None,
                     f["phone"] or None, f["time"], f["sitesuffix"] or None, today, uid, now,
                     *f.get("open_flags", [None] * 7), f.get("open_hours") or ""),
                )
                new_id = cursor.lastrowid
                seen_ids.add(new_id)
                conn.execute(
                    'INSERT OR REPLACE INTO "Postmark" '
                    '("PostOfficeID", "Status_ri", "Status_jing", "Update_time", "UID", "PostOfficeUID", "UpdatedAt") '
                    'VALUES (?, 0, 0, ?, ?, ?, ?)',
                    (new_id, today, stable_postmark_uid(uid), uid, now),
                )
        if mode == "full" and items:
            for row in by_key.values():
                if row["ID"] in seen_ids:
                    continue
                suffix = (row["SiteSuffix"] or "").strip()
                if MISSING_MARK in suffix:
                    continue
                new_suffix = (suffix + MISSING_MARK) if suffix else MISSING_MARK
                stats["missing"] += 1
                if not dry_run:
                    conn.execute(
                        'UPDATE "PostOfficeInformation" SET "SiteSuffix" = ?, "Update_time" = ?, '
                        '"UpdatedAt" = ? WHERE "ID" = ?',
                        (new_suffix, today, now, row["ID"]),
                    )
        if dry_run:
            conn.execute("ROLLBACK")
        else:
            conn.execute("COMMIT")
        return stats
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def _persist_state(conn, state: dict) -> None:
    try:
        set_meta(conn, "update_job", json.dumps(state, ensure_ascii=False, separators=(",", ":")))
        conn.commit()
    except Exception:
        pass


def _append_history(conn, summary: dict) -> None:
    try:
        raw = get_meta(conn, "update_history")
        history = json.loads(raw) if raw else []
        if not isinstance(history, list):
            history = []
        history.insert(0, summary)
        set_meta(conn, "update_history", json.dumps(history[:20], ensure_ascii=False))
        conn.commit()
    except Exception:
        pass


def update_history(conn) -> list[dict]:
    try:
        raw = get_meta(conn, "update_history")
        data = json.loads(raw) if raw else []
        return data if isinstance(data, list) else []
    except Exception:
        return []


def recover_stale_state(conn) -> None:
    """应用上次异常退出时，把持久化的 running 状态标为 interrupted。"""
    try:
        raw = get_meta(conn, "update_job")
        if not raw:
            return
        state = json.loads(raw)
        if state.get("status") == "running":
            state["status"] = "interrupted"
            state["finished_at"] = utc_now()
            state.setdefault("logs", []).append("上次更新未正常结束（程序退出），已标记为中断")
            set_meta(conn, "update_job", json.dumps(state, ensure_ascii=False, separators=(",", ":")))
            conn.commit()
    except Exception:
        pass


def run_update_job(db_path: str, jobs: list[dict], mode: str = "smart", concurrency: int = 4,
                   dry_run: bool = False, stop_event: Optional[threading.Event] = None,
                   on_change: Optional[Callable[[dict], None]] = None,
                   persist: bool = True, min_interval: float = 0.08,
                   initial_state: Optional[dict] = None, auto_fill: bool = False,
                   auto_fill_reason: str = "") -> dict:
    """执行一批官网更新任务。

    jobs: [{"province": "江西省", "city": "", "county": ""}, ...]
    网络请求在线程池内并发；每个任务完成抓取后在数据库写锁内应用（单事务）。
    auto_fill=True 表示这是“全国完整补齐”后台任务：全部任务成功且每个省份都有数据时写入完成标记。
    """
    stop_event = stop_event or threading.Event()
    started = time.time()
    state = copy.deepcopy(initial_state) if initial_state else {}
    state.update({
        "id": state.get("id") or uuid.uuid4().hex[:12],
        "status": "running",
        "mode": mode,
        "mode_name": MODE_NAMES.get(mode, mode),
        "dry_run": bool(dry_run),
        "auto_fill": bool(auto_fill),
        "auto_fill_reason": auto_fill_reason,
        "concurrency": int(concurrency),
        "started_at": utc_now(),
        "finished_at": "",
        "total_jobs": len(jobs),
        "done_jobs": 0,
        "current": "",
        "fetched": 0, "added": 0, "updated": 0, "unchanged": 0, "missing": 0, "failed": 0,
        "results": [],
        "logs": [],
        "errors": [],
    })
    state_lock = threading.Lock()
    db_lock = threading.Lock()
    limiter = RateLimiter(min_interval)
    log = logging.getLogger(__name__)

    def snapshot_state() -> dict:
        """在状态锁内复制一份完整快照，UI/持久化永远不会看到正在变化的 dict。"""
        with state_lock:
            return copy.deepcopy(state)

    def emit_change() -> None:
        if not on_change:
            return
        snap = snapshot_state()
        try:
            on_change(snap)
        except Exception:  # noqa: BLE001
            log.exception("更新状态回调失败")

    def log_line(message: str) -> None:
        line = f"{time.strftime('%H:%M:%S')} {message}"
        with state_lock:
            state["logs"].append(line)
            if len(state["logs"]) > 400:
                state["logs"] = state["logs"][-400:]
        emit_change()

    def persist_state() -> None:
        if not persist:
            return
        snap = snapshot_state()
        try:
            conn = connect(db_path)
            try:
                _persist_state(conn, snap)
            finally:
                conn.close()
        except Exception:  # noqa: BLE001
            log.exception("官网更新状态持久化失败")

    if auto_fill:
        detail = f"（判定：{auto_fill_reason}）" if auto_fill_reason else ""
        log_line(f"检测到全新数据库或省份数据不完整{detail}，自动补齐全国 {len(regions.province_names())} 个省份网点（仅新增，不覆盖已有记录）")
    log_line(f"更新任务开始：{len(jobs)} 个区域 · {state['mode_name']} · 并发 {concurrency}"
             + (" · 试运行" if dry_run else ""))
    persist_state()

    def run_one(index: int, job: dict) -> dict:
        province = job.get("province", "")
        city = job.get("city", "")
        county = job.get("county", "")
        label = " ".join(part for part in [province, city, county] if part)
        with state_lock:
            state["current"] = label
        emit_change()
        log_line(f"[{index}/{len(jobs)}] 开始：{label}")
        if stop_event.is_set():
            return {"province": province, "city": city, "county": county, "label": label,
                    "status": "stopped", "total": 0, "added": 0, "updated": 0,
                    "unchanged": 0, "missing": 0, "error": ""}
        session = requests.Session()
        fetched = fetch_region_result(province, city, county, session=session, limiter=limiter,
                                      log=lambda message: log_line(f"{label} {message.strip()}"),
                                      should_stop=stop_event.is_set)
        entry = {"province": province, "city": city, "county": county, "label": label,
                 "status": "done", "total": len(fetched.items), "added": 0, "updated": 0,
                 "unchanged": 0, "missing": 0, "error": ""}
        if fetched.stopped or stop_event.is_set():
            entry["status"] = "stopped"
            return entry
        if not fetched.ok:
            entry["status"] = "failed"
            entry["error"] = fetched.error or "抓取失败"
            log_line(f"  ✗ {label} 抓取失败：{entry['error']}")
            return entry
        if not fetched.items:
            entry["status"] = "empty"
            log_line(f"  · {label} 官网无数据，跳过写入")
            return entry
        try:
            with db_lock:
                stats = apply_items_to_db(db_path, fetched.items, mode=mode, dry_run=dry_run,
                                          scope_province=province, scope_city=city, scope_county=county)
            entry.update({
                "added": stats["added"], "updated": stats["updated"],
                "unchanged": stats["unchanged"], "missing": stats["missing"],
            })
            log_line(f"  ✓ {label}：抓取 {len(fetched.items)} · 新增 {stats['added']} · "
                     f"更新 {stats['updated']} · 未变 {stats['unchanged']} · 疑似撤销 {stats['missing']}")
        except Exception as exc:  # noqa: BLE001
            entry["status"] = "failed"
            entry["error"] = str(exc)[:200]
            log_line(f"  ✗ {label} 写入失败：{entry['error']}")
        return entry

    try:
        with ThreadPoolExecutor(max_workers=max(1, min(int(concurrency), 8))) as pool:
            futures = {pool.submit(run_one, index, job): index for index, job in enumerate(jobs, 1)}
            for future in as_completed(futures):
                try:
                    entry = future.result()
                except Exception as exc:  # noqa: BLE001
                    entry = {"province": "", "city": "", "county": "", "label": "未知任务",
                             "status": "failed", "total": 0, "added": 0, "updated": 0,
                             "unchanged": 0, "missing": 0, "error": str(exc)[:200]}
                with state_lock:
                    state["results"].append(entry)
                    state["done_jobs"] += 1
                    state["fetched"] += entry["total"]
                    state["added"] += entry["added"]
                    state["updated"] += entry["updated"]
                    state["unchanged"] += entry["unchanged"]
                    state["missing"] += entry["missing"]
                    if entry["status"] == "failed":
                        state["failed"] += 1
                        state["errors"].append(f"{entry['label']}：{entry['error']}")
                    state["current"] = entry["label"]
                persist_state()
                emit_change()
        with state_lock:
            if stop_event.is_set():
                state["status"] = "stopped"
            else:
                state["status"] = "failed" if state["failed"] and state["failed"] == len(jobs) else "done"
    except Exception as exc:  # noqa: BLE001
        with state_lock:
            state["status"] = "failed"
            state["errors"].append(str(exc))
        log_line(f"任务异常：{exc}")
    finally:
        with state_lock:
            state["finished_at"] = utc_now()
            state["elapsed"] = round(time.time() - started, 1)
            end_line = (f"{time.strftime('%H:%M:%S')} 任务结束：{state['status']} · 新增 {state['added']} · "
                        f"更新 {state['updated']} · 疑似撤销 {state['missing']} · 失败 {state['failed']} · "
                        f"用时 {state['elapsed']}s")
            state["logs"].append(end_line)
            if len(state["logs"]) > 400:
                state["logs"] = state["logs"][-400:]
        final_snap = snapshot_state()
        if persist:
            try:
                conn = connect(db_path)
                try:
                    results = final_snap.get("results") or []
                    all_ok = (
                        auto_fill and not dry_run and final_snap.get("status") == "done"
                        and int(final_snap.get("failed") or 0) == 0
                        and len(results) == len(jobs) and bool(results)
                        and all(r.get("status") == "done" and int(r.get("total") or 0) > 0 for r in results)
                    )
                    if all_ok:
                        set_meta(conn, NATIONAL_FILL_META, utc_now())
                    _persist_state(conn, final_snap)
                    _append_history(conn, {
                        "id": final_snap["id"], "at": final_snap["started_at"], "mode": final_snap["mode"],
                        "mode_name": final_snap["mode_name"], "dry_run": final_snap["dry_run"],
                        "status": final_snap["status"], "jobs": final_snap["total_jobs"],
                        "fetched": final_snap["fetched"], "added": final_snap["added"],
                        "updated": final_snap["updated"], "missing": final_snap["missing"],
                        "failed": final_snap["failed"], "elapsed": final_snap.get("elapsed", 0),
                    })
                finally:
                    conn.close()
            except Exception:  # noqa: BLE001
                log.exception("官网更新历史写入失败")
        emit_change()
    return snapshot_state()


# ---------------------------------------------------------------- 调度
def _scheduled_datetime(year: int, month: int, day: int, hour: int) -> datetime:
    import calendar
    last_day = calendar.monthrange(year, month)[1]
    return datetime(year, month, max(1, min(int(day), last_day)), max(0, min(int(hour), 23)), 0)


def schedule_status(settings: dict, last_auto_date: str = "", now: Optional[datetime] = None) -> dict:
    """返回下次自动更新时间和本月是否已执行。"""
    now = now or datetime.now()
    enabled = bool(settings.get("auto_update_enabled"))
    day = int(settings.get("auto_update_day", 1) or 1)
    hour = int(settings.get("auto_update_hour", 3) or 0)
    scheduled_this = _scheduled_datetime(now.year, now.month, day, hour)
    last = (last_auto_date or "")[:10]
    executed_this = bool(last) and last >= scheduled_this.date().isoformat() and last[:7] == now.strftime("%Y-%m")
    due = bool(enabled and now >= scheduled_this and not executed_this)
    if not executed_this and now < scheduled_this:
        next_run = scheduled_this
    else:
        if now.month == 12:
            next_run = _scheduled_datetime(now.year + 1, 1, day, hour)
        else:
            next_run = _scheduled_datetime(now.year, now.month + 1, day, hour)
    return {
        "enabled": enabled, "due": due, "executed_this_month": executed_this,
        "next_run": next_run.isoformat(timespec="minutes"),
        "scheduled_this_month": scheduled_this.isoformat(timespec="minutes"),
    }


def build_jobs(scope_provinces: Optional[list[str]] = None, include_all: bool = False) -> list[dict]:
    """按省份生成任务；scope_provinces 为空时使用全国省份列表（自动剔除港澳台）。"""
    if not include_all and scope_provinces:
        provinces = list(dict.fromkeys(
            p for p in scope_provinces if p and not regions.is_excluded_province(p)
        ))
    else:
        provinces = regions.province_names()
    return [{"province": province, "city": "", "county": ""} for province in provinces]


def coverage_missing_provinces(conn) -> list[str]:
    """返回中国邮政 31 个省级行政区中当前没有任何有效网点的省份。"""
    rows = conn.execute(
        'SELECT DISTINCT "Province" FROM "PostOfficeInformation" '
        'WHERE "DeletedAt" IS NULL AND "Province" IS NOT NULL AND "Province" != ""'
    ).fetchall()
    present = {
        str(row[0] or "").strip() for row in rows
        if row[0] and not regions.is_excluded_province(row[0])
    }
    return [name for name in regions.province_names() if name not in present]


def needs_national_fill(conn) -> tuple[bool, str]:
    """判断数据库是否需要在后台自动补齐全国 31 省网点记录。

    触发条件：
    - 全新数据库 / 当前没有任何有效网点；
    - 任一省份尚无有效网点记录；
    - 旧版本升级后首次启用全国完整性补齐（尚无完成标记）。
    """
    total = conn.execute(
        'SELECT COUNT(*) FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL'
    ).fetchone()[0]
    if not total:
        return True, "全新数据库"
    missing = coverage_missing_provinces(conn)
    if missing:
        preview = "、".join(missing[:5]) + ("…" if len(missing) > 5 else "")
        return True, f"缺少 {len(missing)} 个省份（{preview}）"
    if not get_meta(conn, NATIONAL_FILL_META):
        return True, "首次升级后校验全国网点完整性"
    return False, ""


def import_regions(db_path: str, regions: list[tuple[str, str, str]],
                   log: Callable[[str], None],
                   progress: Optional[Callable[[int, int], None]] = None,
                   should_stop: Optional[Callable[[], bool]] = None) -> dict:
    """旧接口兼容：仅新增模式，返回 imported/skipped/failed。"""
    tasks = []
    total = len(regions)
    imported = skipped = failed = 0
    for index, (province, city, county) in enumerate(regions, 1):
        if should_stop and should_stop():
            break
        if progress:
            progress(index, total)
        log(f"[{index}/{total}] 查询：{province} {city} {county}")
        fetched = fetch_region_result(province, city, county, log=log, should_stop=should_stop)
        if not fetched.ok:
            failed += 1
            continue
        if not fetched.items:
            skipped += 1
            continue
        stats = apply_items_to_db(db_path, fetched.items, mode="add",
                                  scope_province=province, scope_city=city, scope_county=county)
        imported += stats["added"]
        skipped += stats["unchanged"]
        log(f"  ✓ 新增 {stats['added']} 条，已存在 {stats['unchanged']} 条")
    log(f"导入完成：新增 {imported} 条，跳过 {skipped} 条，失败 {failed} 个区域")
    return {"imported": imported, "skipped": skipped, "failed": failed}