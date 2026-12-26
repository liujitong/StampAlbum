"""数据访问层。所有查询均排除软删除记录；旧表结构与列名保持不变。"""
from __future__ import annotations

import sqlite3
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Iterable, Optional

from . import achievements as achievement_engine
from . import regions, schedule
from .db import sha256_bytes, utc_now

SORTS = {
    "id": 'p."ID" ASC',
    "name": 'p."Sitename" ASC, p."ID" ASC',
    "region": 'p."Province", p."City", p."County", p."Sitename", p."ID"',
    "updated": 'COALESCE(p."UpdatedAt", "") DESC, p."ID" DESC',
}

STATUS_SQL = {
    "done": '(COALESCE(pm."Status_ri", 0) = 1 AND COALESCE(pm."Status_jing", 0) IN (1, 2))',
    "partial": '((COALESCE(pm."Status_ri", 0) = 1 AND COALESCE(pm."Status_jing", 0) = 0) '
               'OR (COALESCE(pm."Status_ri", 0) = 0 AND COALESCE(pm."Status_jing", 0) = 1))',
    "todo": '(COALESCE(pm."Status_ri", 0) = 0 AND COALESCE(pm."Status_jing", 0) = 0)',
    "ri_done": 'COALESCE(pm."Status_ri", 0) = 1',
    "ri_todo": 'COALESCE(pm."Status_ri", 0) = 0',
    "jing_done": 'COALESCE(pm."Status_jing", 0) = 1',
    "jing_todo": 'COALESCE(pm."Status_jing", 0) = 0',
}


def _filters(search: str = "", province: str = "", city: str = "", county: str = "",
             status: str = "", favorite: bool = False,
             alias: str = "p", pm_alias: str = "pm") -> tuple[str, list]:
    p = alias
    pm = pm_alias
    conditions = [f'{p}."DeletedAt" IS NULL']
    params: list = []
    if search:
        needle = f"%{search.strip()}%"
        conditions.append(
            f'({p}."Sitename" LIKE ? OR {p}."Address" LIKE ? OR {p}."ZipCode" LIKE ? '
            f'OR {p}."Phone" LIKE ? OR {p}."County" LIKE ? OR {p}."City" LIKE ?)'
        )
        params.extend([needle] * 6)
    if province:
        conditions.append(f'{p}."Province" = ?')
        params.append(province)
    if city:
        conditions.append(f'{p}."City" = ?')
        params.append(city)
    if county:
        conditions.append(f'{p}."County" = ?')
        params.append(county)
    if favorite:
        conditions.append(f'COALESCE({p}."Favorite", 0) = 1')
    sql = STATUS_SQL.get(status)
    if sql:
        conditions.append(sql.replace('pm."', f'{pm}."'))
    return " WHERE " + " AND ".join(conditions), params


def list_provinces(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        'SELECT DISTINCT "Province" FROM "PostOfficeInformation" '
        'WHERE "DeletedAt" IS NULL AND "Province" IS NOT NULL AND "Province" != "" ORDER BY "Province"'
    ).fetchall()
    return [r[0] for r in rows if not regions.is_excluded_province(r[0])]


def list_cities(conn: sqlite3.Connection, province: str = "") -> list[str]:
    sql = ('SELECT DISTINCT "City" FROM "PostOfficeInformation" '
           'WHERE "DeletedAt" IS NULL AND "City" IS NOT NULL AND "City" != ""')
    params: list = []
    if province:
        sql += ' AND "Province" = ?'
        params.append(province)
    sql += ' ORDER BY "City"'
    return [r[0] for r in conn.execute(sql, params).fetchall()]


def list_counties(conn: sqlite3.Connection, province: str = "", city: str = "") -> list[str]:
    sql = ('SELECT DISTINCT "County" FROM "PostOfficeInformation" '
           'WHERE "DeletedAt" IS NULL AND "County" IS NOT NULL AND "County" != ""')
    params: list = []
    if province:
        sql += ' AND "Province" = ?'
        params.append(province)
    if city:
        sql += ' AND "City" = ?'
        params.append(city)
    sql += ' ORDER BY "County"'
    return [r[0] for r in conn.execute(sql, params).fetchall()]


def count_offices(conn: sqlite3.Connection, search: str = "", province: str = "", city: str = "",
                  county: str = "", status: str = "", favorite: bool = False) -> int:
    where, params = _filters(search, province, city, county, status, favorite)
    return conn.execute(
        f'SELECT COUNT(*) FROM "PostOfficeInformation" p '
        f'LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL{where}',
        params,
    ).fetchone()[0]


def list_offices(conn: sqlite3.Connection, search: str = "", province: str = "", city: str = "",
                 county: str = "", limit: int = 20, offset: int = 0,
                 status: str = "", favorite: bool = False, sort: str = "id") -> list[sqlite3.Row]:
    where, params = _filters(search, province, city, county, status, favorite)
    order = SORTS.get(sort, SORTS["id"])
    sql = f'''
        SELECT p.*, pm."Status_ri", pm."Status_jing"
        FROM "PostOfficeInformation" p
        LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
        {where}
        ORDER BY {order}
        LIMIT ? OFFSET ?
    '''
    return conn.execute(sql, params + [limit, offset]).fetchall()


def get_office(conn: sqlite3.Connection, office_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(
        'SELECT p.*, pm."Status_ri", pm."Status_jing", pm."Note", pm."JingInformation", pm."JingCards" '
        'FROM "PostOfficeInformation" p '
        'LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL '
        'WHERE p."ID" = ? AND p."DeletedAt" IS NULL',
        (office_id,),
    ).fetchone()


def save_office(conn: sqlite3.Connection, office_id: int, values: Iterable[str],
                open_days: Optional[list[int | None]] = None,
                open_hours: Optional[str] = None) -> None:
    fields = list(values)
    now = utc_now()
    conn.execute(
        'UPDATE "PostOfficeInformation" SET "Province" = ?, "City" = ?, "County" = ?, "Sitename" = ?, '
        '"SiteSuffix" = ?, "ZipCode" = ?, "Address" = ?, "Jinrong" = ?, "Phone" = ?, "Time" = ?, '
        '"Update_time" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
        fields + [date.today().isoformat(), now, office_id],
    )
    if open_days is not None:
        flags = schedule.normalize_flags(open_days)
        assignments = ", ".join(f'"{column}" = ?' for column in schedule.DAY_COLUMNS)
        conn.execute(
            f'UPDATE "PostOfficeInformation" SET {assignments}, "OpenHours" = ? WHERE "ID" = ?',
            [*flags, schedule.normalize_hours(open_hours), office_id],
        )
    conn.commit()


def save_office_schedule(conn: sqlite3.Connection, office_id: int,
                         open_days: list[int | None], open_hours: str = "") -> None:
    """单独保存营业日程（编辑资料弹窗使用）。"""
    flags = schedule.normalize_flags(open_days)
    hours = schedule.normalize_hours(open_hours)
    summary = schedule.summarize(flags, hours)
    assignments = ", ".join(f'"{column}" = ?' for column in schedule.DAY_COLUMNS)
    conn.execute(
        f'UPDATE "PostOfficeInformation" SET {assignments}, "OpenHours" = ?, "Time" = ?, '
        f'"Update_time" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
        [*flags, hours, summary, date.today().isoformat(), utc_now(), office_id],
    )
    conn.commit()


def add_office(conn: sqlite3.Connection, province: str, city: str, county: str, sitename: str) -> int:
    now = utc_now()
    today = date.today().isoformat()
    office_uid = uuid.uuid4().hex
    cursor = conn.execute(
        'INSERT INTO "PostOfficeInformation" '
        '("Province", "City", "County", "Sitename", "Update_time", "UID", "UpdatedAt", "Favorite") '
        'VALUES (?, ?, ?, ?, ?, ?, ?, 0)',
        (province, city, county, sitename, today, office_uid, now),
    )
    office_id = cursor.lastrowid
    conn.execute(
        'INSERT INTO "Postmark" '
        '("PostOfficeID", "Status_ri", "Status_jing", "Update_time", "UID", "PostOfficeUID", "UpdatedAt") '
        'VALUES (?, 0, 0, ?, ?, ?, ?)',
        (office_id, today, uuid.uuid4().hex, office_uid, now),
    )
    conn.commit()
    return office_id


def delete_office(conn: sqlite3.Connection, office_id: int) -> None:
    now = utc_now()
    conn.execute(
        'UPDATE "PostOfficeInformation" SET "DeletedAt" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
        (now, now, office_id),
    )
    conn.execute(
        'UPDATE "Postmark" SET "DeletedAt" = ?, "UpdatedAt" = ? WHERE "PostOfficeID" = ? AND "DeletedAt" IS NULL',
        (now, now, office_id),
    )
    conn.execute(
        'UPDATE "Image" SET "DeletedAt" = ?, "UpdatedAt" = ?, "img" = NULL WHERE "PostOfficeID" = ? AND "DeletedAt" IS NULL',
        (now, now, office_id),
    )
    conn.commit()


def ensure_postmark(conn: sqlite3.Connection, office_id: int) -> sqlite3.Row:
    row = conn.execute(
        'SELECT * FROM "Postmark" WHERE "PostOfficeID" = ? AND "DeletedAt" IS NULL', (office_id,)
    ).fetchone()
    if row:
        return row
    now = utc_now()
    today = date.today().isoformat()
    office = conn.execute(
        'SELECT "UID" FROM "PostOfficeInformation" WHERE "ID" = ?', (office_id,)
    ).fetchone()
    office_uid = office["UID"] if office else None
    conn.execute(
        'INSERT OR REPLACE INTO "Postmark" '
        '("PostOfficeID", "Status_ri", "Status_jing", "Update_time", "UID", "PostOfficeUID", "UpdatedAt", "DeletedAt") '
        'VALUES (?, 0, 0, ?, ?, ?, ?, NULL)',
        (office_id, today, uuid.uuid4().hex, office_uid, now),
    )
    conn.commit()
    return conn.execute(
        'SELECT * FROM "Postmark" WHERE "PostOfficeID" = ?', (office_id,)
    ).fetchone()


def save_postmark(conn: sqlite3.Connection, office_id: int, status_ri: int, note: str,
                  status_jing: int, jing_info: str, jing_cards: Optional[str] = None) -> None:
    ensure_postmark(conn, office_id)
    now = utc_now()
    if jing_cards is None:
        conn.execute(
            'UPDATE "Postmark" SET "Status_ri" = ?, "Note" = ?, "Status_jing" = ?, "JingInformation" = ?, '
            '"Update_time" = ?, "UpdatedAt" = ? WHERE "PostOfficeID" = ?',
            (status_ri, note, status_jing, jing_info, date.today().isoformat(), now, office_id),
        )
    else:
        conn.execute(
            'UPDATE "Postmark" SET "Status_ri" = ?, "Note" = ?, "Status_jing" = ?, "JingInformation" = ?, '
            '"JingCards" = ?, "Update_time" = ?, "UpdatedAt" = ? WHERE "PostOfficeID" = ?',
            (status_ri, note, status_jing, jing_info, jing_cards, date.today().isoformat(), now, office_id),
        )
    conn.commit()


def set_favorite(conn: sqlite3.Connection, office_id: int, value: Optional[bool] = None) -> bool:
    row = conn.execute(
        'SELECT "Favorite" FROM "PostOfficeInformation" WHERE "ID" = ? AND "DeletedAt" IS NULL', (office_id,)
    ).fetchone()
    if not row:
        return False
    new_value = (not bool(row["Favorite"])) if value is None else bool(value)
    conn.execute(
        'UPDATE "PostOfficeInformation" SET "Favorite" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
        (1 if new_value else 0, utc_now(), office_id),
    )
    conn.commit()
    return new_value


def list_images(conn: sqlite3.Connection, office_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        'SELECT "ID", "img", "UID", "Name", "UpdatedAt" FROM "Image" '
        'WHERE "PostOfficeID" = ? AND "DeletedAt" IS NULL AND "img" IS NOT NULL ORDER BY "ID"',
        (office_id,),
    ).fetchall()


def get_image(conn: sqlite3.Connection, image_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(
        'SELECT "ID", "img", "Name" FROM "Image" WHERE "ID" = ? AND "DeletedAt" IS NULL', (image_id,)
    ).fetchone()


def add_image(conn: sqlite3.Connection, office_id: int, data: bytes, name: str = "") -> int:
    office = conn.execute(
        'SELECT "UID" FROM "PostOfficeInformation" WHERE "ID" = ?', (office_id,)
    ).fetchone()
    clean_name = " ".join(str(name or "").split())[:80]
    cursor = conn.execute(
        'INSERT INTO "Image" ("PostOfficeID", "img", "UID", "PostOfficeUID", "SHA256", "UpdatedAt", "Name") '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (office_id, data, uuid.uuid4().hex, office["UID"] if office else None,
         sha256_bytes(data), utc_now(), clean_name or None),
    )
    conn.commit()
    return cursor.lastrowid


def rename_image(conn: sqlite3.Connection, image_id: int, name: str) -> bool:
    clean_name = " ".join(str(name or "").split())[:80]
    cursor = conn.execute(
        'UPDATE "Image" SET "Name" = ?, "UpdatedAt" = ? WHERE "ID" = ? AND "DeletedAt" IS NULL',
        (clean_name or None, utc_now(), image_id),
    )
    conn.commit()
    return cursor.rowcount > 0


def delete_image(conn: sqlite3.Connection, image_id: int) -> None:
    now = utc_now()
    conn.execute(
        'UPDATE "Image" SET "DeletedAt" = ?, "UpdatedAt" = ?, "img" = NULL WHERE "ID" = ?',
        (now, now, image_id),
    )
    conn.commit()


def completion_data(conn: sqlite3.Connection, province: str = "", city: str = "",
                    county: str = "") -> dict:
    where, params = _filters("", province, city, county)
    rows = conn.execute(
        f'''SELECT p."ID", p."Province", p."City", p."County", p."Sitename",
                   pm."Status_ri", pm."Status_jing"
            FROM "PostOfficeInformation" p
            LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
            {where}
            ORDER BY p."Province", p."City", p."County", p."Sitename"''',
        params,
    ).fetchall()
    completed = partial = not_completed = 0
    for row in rows:
        ri = row["Status_ri"] or 0
        jing = row["Status_jing"] or 0
        if (ri == 1 and jing == 1) or (ri == 1 and jing == 2):
            completed += 1
        elif (ri == 1 and jing == 0) or (ri == 0 and jing == 1):
            partial += 1
        else:
            not_completed += 1
    total = len(rows)
    return {
        "rows": rows,
        "total": total,
        "completed": completed,
        "partial": partial,
        "not_completed": not_completed,
        "rate": (completed / total * 100) if total else 0.0,
    }


def postmark_counts(conn: sqlite3.Connection) -> dict:
    base = ('FROM "Postmark" pm JOIN "PostOfficeInformation" p ON p."ID" = pm."PostOfficeID" '
            'WHERE p."DeletedAt" IS NULL AND pm."DeletedAt" IS NULL')
    ri = conn.execute(f'SELECT SUM(pm."Status_ri" = 1), SUM(pm."Status_ri" = 0) {base}').fetchone()
    jing = conn.execute(
        f'SELECT SUM(pm."Status_jing" = 1), SUM(pm."Status_jing" = 0), SUM(pm."Status_jing" = 2) {base}'
    ).fetchone()
    return {
        "ri_done": ri[0] or 0, "ri_todo": ri[1] or 0,
        "jing_done": jing[0] or 0, "jing_todo": jing[1] or 0, "jing_none": jing[2] or 0,
    }


def ri_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        '''SELECT p."ID", p."Province", p."City", p."County", p."Sitename"
           FROM "PostOfficeInformation" p
           JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL AND pm."Status_ri" = 1
           ORDER BY p."Province", p."City", p."County", p."Sitename"'''
    ).fetchall()


def jing_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        '''SELECT p."ID", p."Province", p."City", p."County", p."Sitename", pm."JingInformation"
           FROM "PostOfficeInformation" p
           JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL AND pm."Status_jing" = 1
           ORDER BY p."Province", p."City", p."County", p."Sitename"'''
    ).fetchall()


def not_collected_rows(conn: sqlite3.Connection, filter_type: int = 0) -> list[sqlite3.Row]:
    extra = ""
    if filter_type == 1:
        extra = ' AND pm."Status_ri" = 0'
    elif filter_type == 2:
        extra = ' AND pm."Status_jing" = 0'
    elif filter_type == 3:
        extra = ' AND pm."Status_ri" = 0 AND pm."Status_jing" = 0'
    return conn.execute(
        f'''SELECT p."ID", p."Province", p."City", p."County", p."Sitename",
                  CASE WHEN pm."Status_ri" = 1 THEN '已集' ELSE '未集' END,
                  CASE pm."Status_jing" WHEN 0 THEN '未集' WHEN 1 THEN '已集'
                       WHEN 2 THEN '本局无景戳' ELSE '未集' END
           FROM "PostOfficeInformation" p
           JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL{extra}
           ORDER BY p."Province", p."City", p."County", p."Sitename"'''
    ).fetchall()


def gallery_count(conn: sqlite3.Connection, search: str = "") -> int:
    sql = ('SELECT COUNT(*) FROM "Image" i JOIN "PostOfficeInformation" p ON i."PostOfficeID" = p."ID" '
           'WHERE p."DeletedAt" IS NULL AND i."DeletedAt" IS NULL AND i."img" IS NOT NULL')
    params: list = []
    if search:
        sql += (' AND (p."Sitename" LIKE ? OR p."County" LIKE ? OR p."City" LIKE ? '
                'OR p."Province" LIKE ? OR i."UID" LIKE ? OR i."Name" LIKE ?)')
        params.extend([f"%{search.strip()}%"] * 6)
    return conn.execute(sql, params).fetchone()[0]


def gallery_page(conn: sqlite3.Connection, limit: int, offset: int, search: str = "") -> list[sqlite3.Row]:
    sql = '''SELECT i."ID", i."img", i."Name", p."ID" AS post_id, p."Province", p."City", p."County", p."Sitename", p."SiteSuffix"
           FROM "Image" i
           JOIN "PostOfficeInformation" p ON i."PostOfficeID" = p."ID"
           WHERE p."DeletedAt" IS NULL AND i."DeletedAt" IS NULL AND i."img" IS NOT NULL'''
    params: list = []
    if search:
        sql += (' AND (p."Sitename" LIKE ? OR p."County" LIKE ? OR p."City" LIKE ? '
                'OR p."Province" LIKE ? OR i."UID" LIKE ? OR i."Name" LIKE ?)')
        params.extend([f"%{search.strip()}%"] * 6)
    sql += ' ORDER BY i."ID" DESC LIMIT ? OFFSET ?'
    params.extend([limit, offset])
    return conn.execute(sql, params).fetchall()


def status_text(ri: int | None, jing: int | None) -> tuple[str, str]:
    ri = ri or 0
    jing = jing or 0
    if ri == 1 and jing == 1:
        return "全集", "green"
    if ri == 1 and jing == 2:
        return "已集(无景)", "green"
    if (ri == 1 and jing == 0) or (ri == 0 and jing == 1):
        return "部分", "yellow"
    return "未集", "red"


def database_counts(conn: sqlite3.Connection) -> dict:
    return {
        "offices": conn.execute('SELECT COUNT(*) FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL').fetchone()[0],
        "postmarks": conn.execute('SELECT COUNT(*) FROM "Postmark" pm JOIN "PostOfficeInformation" p ON p."ID" = pm."PostOfficeID" WHERE p."DeletedAt" IS NULL AND pm."DeletedAt" IS NULL').fetchone()[0],
        "images": gallery_count(conn),
    }


def province_progress(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        '''SELECT p."Province", p."ID",
                  COALESCE(pm."Status_ri", 0) AS ri, COALESCE(pm."Status_jing", 0) AS jing
           FROM "PostOfficeInformation" p
           LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL AND p."Province" IS NOT NULL AND p."Province" != ''
           ORDER BY p."Province"'''
    ).fetchall()
    stats: dict[str, dict] = {}
    for row in rows:
        entry = stats.setdefault(row["Province"], {
            "province": row["Province"], "total": 0, "completed": 0, "partial": 0,
            "not_completed": 0, "ri_done": 0, "jing_done": 0,
        })
        entry["total"] += 1
        ri, jing = row["ri"], row["jing"]
        if ri == 1:
            entry["ri_done"] += 1
        if jing == 1:
            entry["jing_done"] += 1
        if (ri == 1 and jing in (1, 2)):
            entry["completed"] += 1
        elif (ri == 1 and jing == 0) or (ri == 0 and jing == 1):
            entry["partial"] += 1
        else:
            entry["not_completed"] += 1
    result = []
    for entry in stats.values():
        entry["rate"] = round(entry["completed"] / entry["total"] * 100, 1) if entry["total"] else 0.0
        result.append(entry)
    result.sort(key=lambda item: (-item["rate"], -item["completed"], item["province"]))
    return result


def achievements(conn: sqlite3.Connection) -> list[dict]:
    """兼容旧接口：返回成就条目列表（完整汇总见 achievement_summary）。"""
    return achievement_engine.compute_achievements(conn)["items"]


def achievement_summary(conn: sqlite3.Connection) -> dict:
    return achievement_engine.compute_achievements(conn)


def log_event(conn: sqlite3.Connection, kind: str, summary: str, device: str = "") -> None:
    try:
        conn.execute(
            'INSERT INTO "SyncLog" ("Ts", "Kind", "Summary", "Device") VALUES (?, ?, ?, ?)',
            (utc_now(), kind, summary[:500], device[:80]),
        )
        conn.execute(
            'DELETE FROM "SyncLog" WHERE "ID" NOT IN (SELECT "ID" FROM "SyncLog" ORDER BY "ID" DESC LIMIT 200)'
        )
        conn.commit()
    except sqlite3.Error:
        pass


def list_logs(conn: sqlite3.Connection, limit: int = 30) -> list[sqlite3.Row]:
    try:
        return conn.execute(
            'SELECT * FROM "SyncLog" ORDER BY "ID" DESC LIMIT ?', (limit,)
        ).fetchall()
    except sqlite3.Error:
        return []


def _daily_activity(conn: sqlite3.Connection) -> Counter:
    """按自然日统计活跃：每条同步/操作日志记一次；仅有邮戳更新日期时补记 1 次。"""
    days: Counter = Counter()
    try:
        for row in conn.execute('SELECT "Ts" FROM "SyncLog"'):
            raw = str(row[0] or "").strip()
            if len(raw) >= 10:
                try:
                    days[date.fromisoformat(raw[:10])] += 1
                except Exception:
                    pass
    except Exception:
        pass
    try:
        for row in conn.execute('SELECT DISTINCT "Update_time" FROM "Postmark" WHERE "DeletedAt" IS NULL'):
            raw = str(row[0] or "").strip()
            if len(raw) >= 10:
                try:
                    day = date.fromisoformat(raw[:10])
                except Exception:
                    continue
                if days.get(day, 0) == 0:
                    days[day] += 1
    except Exception:
        pass
    return days


def _streaks(days: set) -> tuple[int, int]:
    if not days:
        return 0, 0
    ordered = sorted(days)
    longest = run = 1
    for prev, cur in zip(ordered, ordered[1:]):
        if (cur - prev).days == 1:
            run += 1
            longest = max(longest, run)
        else:
            run = 1
    today = date.today()
    cursor = today if today in days else today - timedelta(days=1)
    current = 0
    while cursor in days:
        current += 1
        cursor -= timedelta(days=1)
    return current, longest


def stats_overview(conn: sqlite3.Connection) -> dict:
    """v3.1 统计中心数据：完成度构成、活跃热力、月度趋势、省份/城市排行与成就汇总。"""
    completion = completion_data(conn)
    pm = postmark_counts(conn)
    provinces = province_progress(conn)
    summary = achievement_engine.compute_achievements(conn)
    daily = _daily_activity(conn)
    day_set = set(daily.keys())
    current_streak, longest_streak = _streaks(day_set)

    today = date.today()
    # 近 12 个月（含本月）
    months: list[dict] = []
    y, m = today.year, today.month
    month_keys = []
    for _ in range(12):
        month_keys.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    month_keys.reverse()
    for key in month_keys:
        day_count = sum(1 for d in day_set if f"{d.year:04d}-{d.month:02d}" == key)
        events = sum(c for d, c in daily.items() if f"{d.year:04d}-{d.month:02d}" == key)
        months.append({"month": key, "label": key[2:].replace("-", "/"), "days": day_count, "events": events})

    # 近 182 天热力图（按周对齐，周一为一周开始）
    heatmap: list[dict] = []
    start = today - timedelta(days=181)
    start -= timedelta(days=start.weekday())
    cursor = start
    while cursor <= today:
        heatmap.append({"date": cursor.isoformat(), "count": int(daily.get(cursor, 0))})
        cursor += timedelta(days=1)
    # 末尾补齐到整周，保证热力图按 7 行矩阵稳定渲染
    while len(heatmap) % 7 != 0:
        heatmap.append({"date": cursor.isoformat(), "count": 0})
        cursor += timedelta(days=1)

    # 城市排行（有戳的网点数）
    try:
        city_rows = conn.execute(
            '''SELECT p."Province" AS prov, p."City" AS city,
                      SUM(CASE WHEN COALESCE(pm."Status_ri",0)=1 OR COALESCE(pm."Status_jing",0)=1 THEN 1 ELSE 0 END) AS collected,
                      COUNT(*) AS total
               FROM "PostOfficeInformation" p
               LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
               WHERE p."DeletedAt" IS NULL
               GROUP BY p."Province", p."City"
               HAVING collected > 0
               ORDER BY collected DESC, p."Province", p."City" LIMIT 10'''
        ).fetchall()
        top_cities = [{"province": r["prov"], "city": r["city"] or "未知", "collected": r["collected"],
                       "total": r["total"]} for r in city_rows]
    except Exception:
        top_cities = []

    # 省份完成率分布
    buckets = [("0%", 0, 0), ("1-25%", 0.01, 25), ("25-50%", 25.01, 50), ("50-75%", 50.01, 75),
               ("75-99%", 75.01, 99.99), ("100%", 100, 100)]
    province_buckets = []
    for label, low, high in buckets:
        count = sum(1 for p in provinces if low <= p["rate"] <= high)
        province_buckets.append({"label": label, "count": count})

    hours_known = conn.execute(
        '''SELECT COUNT(*) FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL AND TRIM(COALESCE("OpenHours", '')) != '' '''
    ).fetchone()[0] or 0
    schedule_known = conn.execute(
        'SELECT COUNT(*) FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL AND '
        '("OpenMon" IS NOT NULL OR "OpenSun" IS NOT NULL)'
    ).fetchone()[0] or 0
    try:
        counties_total = conn.execute(
            '''SELECT COUNT(*) FROM (SELECT DISTINCT COALESCE("Province",'') || '|' || COALESCE("City",'') || '|' || COALESCE("County",'')
               FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL)'''
        ).fetchone()[0] or 0
        cities_total = conn.execute(
            '''SELECT COUNT(*) FROM (SELECT DISTINCT COALESCE("Province",'') || '|' || COALESCE("City",'')
               FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL)'''
        ).fetchone()[0] or 0
    except Exception:
        counties_total = cities_total = 0
    collected_counties = conn.execute(
        '''SELECT COUNT(*) FROM (SELECT DISTINCT COALESCE(p."Province",'') || '|' || COALESCE(p."City",'') || '|' || COALESCE(p."County",'')
           FROM "PostOfficeInformation" p JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL AND (COALESCE(pm."Status_ri",0)=1 OR COALESCE(pm."Status_jing",0)=1))'''
    ).fetchone()[0] or 0
    collected_cities = conn.execute(
        '''SELECT COUNT(*) FROM (SELECT DISTINCT COALESCE(p."Province",'') || '|' || COALESCE(p."City",'')
           FROM "PostOfficeInformation" p JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL AND (COALESCE(pm."Status_ri",0)=1 OR COALESCE(pm."Status_jing",0)=1))'''
    ).fetchone()[0] or 0
    notes = 0
    try:
        notes = conn.execute(
            '''SELECT COUNT(*) FROM "Postmark" pm JOIN "PostOfficeInformation" p ON p."ID" = pm."PostOfficeID"
               WHERE p."DeletedAt" IS NULL AND pm."DeletedAt" IS NULL AND TRIM(COALESCE(pm."Note",'')) != '' '''
        ).fetchone()[0] or 0
    except Exception:
        pass

    return {
        "completion": {
            "total": completion["total"], "completed": completion["completed"],
            "partial": completion["partial"], "not_completed": completion["not_completed"],
            "rate": completion["rate"],
        },
        "postmark": pm,
        "provinces": provinces,
        "top_cities": top_cities,
        "province_buckets": province_buckets,
        "months": months,
        "heatmap": heatmap,
        "streak_current": current_streak,
        "streak_longest": longest_streak,
        "active_days": len(day_set),
        "events_total": sum(daily.values()),
        "achievements": summary,
        "coverage": {
            "provinces_total": len(provinces),
            "provinces_lit": sum(1 for p in provinces if p["ri_done"] + p["jing_done"] > 0),
            "provinces_cleared": sum(1 for p in provinces if p["total"] > 0 and p["completed"] == p["total"]),
            "cities_total": cities_total, "cities_collected": collected_cities,
            "counties_total": counties_total, "counties_collected": collected_counties,
            "hours_known": hours_known, "schedule_known": schedule_known, "offices": completion["total"],
            "notes": notes,
            "favorites": conn.execute(
                'SELECT COUNT(*) FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL AND COALESCE("Favorite",0) = 1'
            ).fetchone()[0] or 0,
        },
    }


def dashboard_stats(conn: sqlite3.Connection) -> dict:
    completion = completion_data(conn)
    counts = database_counts(conn)
    schedule_stats = {
        "with_days": conn.execute(
            'SELECT COUNT(*) FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL AND '
            '("OpenMon" IS NOT NULL OR "OpenSun" IS NOT NULL)'
        ).fetchone()[0] or 0,
        "total": completion["total"],
    }
    favorites = conn.execute(
        'SELECT COUNT(*) FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL AND COALESCE("Favorite", 0) = 1'
    ).fetchone()[0]
    summary = achievement_engine.compute_achievements(conn)
    return {
        "counts": counts,
        "postmark": postmark_counts(conn),
        "completion": {
            "total": completion["total"], "completed": completion["completed"],
            "partial": completion["partial"], "not_completed": completion["not_completed"],
            "rate": completion["rate"],
        },
        "provinces": province_progress(conn),
        "favorites": favorites,
        "schedule": schedule_stats,
        "achievements": summary["items"],
        "achievement_summary": summary,
        "logs": [dict(row) for row in list_logs(conn, 12)],
    }