"""数据访问层。所有查询均排除软删除记录；旧表结构与列名保持不变。"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import date
from typing import Iterable, Optional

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
    return [r[0] for r in rows]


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
        'SELECT p.*, pm."Status_ri", pm."Status_jing", pm."Note", pm."JingInformation" '
        'FROM "PostOfficeInformation" p '
        'LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL '
        'WHERE p."ID" = ? AND p."DeletedAt" IS NULL',
        (office_id,),
    ).fetchone()


def save_office(conn: sqlite3.Connection, office_id: int, values: Iterable[str]) -> None:
    fields = list(values)
    conn.execute(
        'UPDATE "PostOfficeInformation" SET "Province" = ?, "City" = ?, "County" = ?, "Sitename" = ?, '
        '"SiteSuffix" = ?, "ZipCode" = ?, "Address" = ?, "Jinrong" = ?, "Phone" = ?, "Time" = ?, '
        '"Update_time" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
        fields + [date.today().isoformat(), utc_now(), office_id],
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
                  status_jing: int, jing_info: str) -> None:
    ensure_postmark(conn, office_id)
    conn.execute(
        'UPDATE "Postmark" SET "Status_ri" = ?, "Note" = ?, "Status_jing" = ?, "JingInformation" = ?, '
        '"Update_time" = ?, "UpdatedAt" = ? WHERE "PostOfficeID" = ?',
        (status_ri, note, status_jing, jing_info, date.today().isoformat(), utc_now(), office_id),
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


def set_office_geo(conn: sqlite3.Connection, office_id: int, latitude: float, longitude: float,
                   precision: str = "manual", touch: bool = True) -> None:
    if touch:
        conn.execute(
            'UPDATE "PostOfficeInformation" SET "Latitude" = ?, "Longitude" = ?, "GeoPrecision" = ?, '
            '"GeocodedAt" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
            (float(latitude), float(longitude), precision, utc_now(), utc_now(), office_id),
        )
    else:
        conn.execute(
            'UPDATE "PostOfficeInformation" SET "Latitude" = ?, "Longitude" = ?, "GeoPrecision" = ?, '
            '"GeocodedAt" = ? WHERE "ID" = ?',
            (float(latitude), float(longitude), precision, utc_now(), office_id),
        )
    conn.commit()


def clear_office_geo(conn: sqlite3.Connection, office_id: int) -> None:
    conn.execute(
        'UPDATE "PostOfficeInformation" SET "Latitude" = NULL, "Longitude" = NULL, '
        '"GeoPrecision" = NULL, "GeocodedAt" = NULL WHERE "ID" = ?',
        (office_id,),
    )
    conn.commit()


def geo_counts(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        'SELECT COUNT(*), SUM(CASE WHEN "Latitude" IS NOT NULL AND "Longitude" IS NOT NULL THEN 1 ELSE 0 END) '
        'FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL'
    ).fetchone()
    total = row[0] or 0
    ready = row[1] or 0
    return {"with_coords": ready, "missing": total - ready, "total": total}


def list_map_points(conn: sqlite3.Connection, search: str = "", province: str = "", city: str = "",
                    county: str = "", status: str = "", favorite: bool = False,
                    limit: int = 5000) -> list[sqlite3.Row]:
    where, params = _filters(search, province, city, county, status, favorite)
    where += ' AND p."Latitude" IS NOT NULL AND p."Longitude" IS NOT NULL'
    sql = f'''
        SELECT p."ID", p."UID", p."Province", p."City", p."County", p."Sitename", p."Address",
               p."Latitude", p."Longitude", p."GeoPrecision", p."Favorite",
               pm."Status_ri", pm."Status_jing"
        FROM "PostOfficeInformation" p
        LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
        {where}
        ORDER BY p."ID"
        LIMIT ?
    '''
    return conn.execute(sql, params + [limit]).fetchall()


def list_images(conn: sqlite3.Connection, office_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        'SELECT "ID", "img", "UID" FROM "Image" '
        'WHERE "PostOfficeID" = ? AND "DeletedAt" IS NULL AND "img" IS NOT NULL ORDER BY "ID"',
        (office_id,),
    ).fetchall()


def get_image(conn: sqlite3.Connection, image_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(
        'SELECT "ID", "img" FROM "Image" WHERE "ID" = ? AND "DeletedAt" IS NULL', (image_id,)
    ).fetchone()


def add_image(conn: sqlite3.Connection, office_id: int, data: bytes) -> int:
    office = conn.execute(
        'SELECT "UID" FROM "PostOfficeInformation" WHERE "ID" = ?', (office_id,)
    ).fetchone()
    cursor = conn.execute(
        'INSERT INTO "Image" ("PostOfficeID", "img", "UID", "PostOfficeUID", "SHA256", "UpdatedAt") '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (office_id, data, uuid.uuid4().hex, office["UID"] if office else None,
         sha256_bytes(data), utc_now()),
    )
    conn.commit()
    return cursor.lastrowid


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
                'OR p."Province" LIKE ? OR i."UID" LIKE ?)')
        params.extend([f"%{search.strip()}%"] * 5)
    return conn.execute(sql, params).fetchone()[0]


def gallery_page(conn: sqlite3.Connection, limit: int, offset: int, search: str = "") -> list[sqlite3.Row]:
    sql = '''SELECT i."ID", i."img", p."ID" AS post_id, p."Province", p."City", p."County", p."Sitename"
           FROM "Image" i
           JOIN "PostOfficeInformation" p ON i."PostOfficeID" = p."ID"
           WHERE p."DeletedAt" IS NULL AND i."DeletedAt" IS NULL AND i."img" IS NOT NULL'''
    params: list = []
    if search:
        sql += (' AND (p."Sitename" LIKE ? OR p."County" LIKE ? OR p."City" LIKE ? '
                'OR p."Province" LIKE ? OR i."UID" LIKE ?)')
        params.extend([f"%{search.strip()}%"] * 5)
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
    counts = postmark_counts(conn)
    total_collected = counts["ri_done"] + counts["jing_done"]
    provinces = province_progress(conn)
    cleared = sum(1 for item in provinces if item["total"] > 0 and item["completed"] == item["total"])
    lit = sum(1 for item in provinces if item["ri_done"] + item["jing_done"] > 0)
    images = gallery_count(conn)
    counties = conn.execute(
        '''SELECT COUNT(DISTINCT p."County") FROM "PostOfficeInformation" p
           JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL AND (pm."Status_ri" = 1 OR pm."Status_jing" = 1)'''
    ).fetchone()[0]

    def item(key: str, title: str, desc: str, current: int, target: int) -> dict:
        return {
            "key": key, "title": title, "desc": desc,
            "current": int(current), "target": int(target),
            "progress": min(1.0, current / target if target else 0.0),
            "unlocked": current >= target,
        }

    return [
        item("first", "第一枚邮戳", "集到第一枚日戳或景戳", total_collected, 1),
        item("ri10", "日戳新手", "收集 10 枚日戳", counts["ri_done"], 10),
        item("ri50", "跑戳达人", "收集 50 枚日戳", counts["ri_done"], 50),
        item("ri100", "百戳成册", "收集 100 枚日戳", counts["ri_done"], 100),
        item("jing10", "寻景十枚", "收集 10 枚风景戳", counts["jing_done"], 10),
        item("county5", "五县足迹", "在 5 个不同区县盖过戳", counties, 5),
        item("province3", "点亮三省", "在 3 个省份留下邮戳", lit, 3),
        item("clear1", "省域大满贯", "完整集齐任意一个省的日戳与景戳", cleared, 1),
        item("gallery10", "戳卡收藏家", "上传 10 张戳卡图片", images, 10),
    ]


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


def dashboard_stats(conn: sqlite3.Connection) -> dict:
    completion = completion_data(conn)
    counts = database_counts(conn)
    geo = geo_counts(conn)
    favorites = conn.execute(
        'SELECT COUNT(*) FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL AND COALESCE("Favorite", 0) = 1'
    ).fetchone()[0]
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
        "geo": geo,
        "achievements": achievements(conn),
        "logs": [dict(row) for row in list_logs(conn, 12)],
    }