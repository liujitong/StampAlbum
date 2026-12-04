"""数据访问层。所有查询均排除软删除记录；旧表结构与列名保持不变。"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import date
from typing import Iterable, Optional

from .db import sha256_bytes, utc_now


def _filters(search: str = "", province: str = "", city: str = "", county: str = "") -> tuple[str, list]:
    conditions = ['p."DeletedAt" IS NULL']
    params: list = []
    if search:
        conditions.append('p."Sitename" LIKE ?')
        params.append(f"%{search}%")
    if province:
        conditions.append('p."Province" = ?')
        params.append(province)
    if city:
        conditions.append('p."City" = ?')
        params.append(city)
    if county:
        conditions.append('p."County" = ?')
        params.append(county)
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


def count_offices(conn: sqlite3.Connection, search: str = "", province: str = "", city: str = "", county: str = "") -> int:
    where, params = _filters(search, province, city, county)
    return conn.execute(f'SELECT COUNT(*) FROM "PostOfficeInformation" p{where}', params).fetchone()[0]


def list_offices(conn: sqlite3.Connection, search: str = "", province: str = "", city: str = "",
                 county: str = "", limit: int = 20, offset: int = 0) -> list[sqlite3.Row]:
    where, params = _filters(search, province, city, county)
    sql = f'''
        SELECT p.*, pm."Status_ri", pm."Status_jing"
        FROM "PostOfficeInformation" p
        LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
        {where}
        ORDER BY p."ID"
        LIMIT ? OFFSET ?
    '''
    return conn.execute(sql, params + [limit, offset]).fetchall()


def get_office(conn: sqlite3.Connection, office_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(
        'SELECT p.*, pm."Status_ri", pm."Status_jing" '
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
        '("Province", "City", "County", "Sitename", "Update_time", "UID", "UpdatedAt") '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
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


def gallery_count(conn: sqlite3.Connection) -> int:
    return conn.execute(
        'SELECT COUNT(*) FROM "Image" i JOIN "PostOfficeInformation" p ON i."PostOfficeID" = p."ID" '
        'WHERE p."DeletedAt" IS NULL AND i."DeletedAt" IS NULL AND i."img" IS NOT NULL'
    ).fetchone()[0]


def gallery_page(conn: sqlite3.Connection, limit: int, offset: int) -> list[sqlite3.Row]:
    return conn.execute(
        '''SELECT i."ID", i."img", p."ID" AS post_id, p."Province", p."City", p."County", p."Sitename"
           FROM "Image" i
           JOIN "PostOfficeInformation" p ON i."PostOfficeID" = p."ID"
           WHERE p."DeletedAt" IS NULL AND i."DeletedAt" IS NULL AND i."img" IS NOT NULL
           ORDER BY i."ID" DESC LIMIT ? OFFSET ?''',
        (limit, offset),
    ).fetchall()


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
