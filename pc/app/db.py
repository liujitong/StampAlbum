"""SQLite 连接、建表与版本迁移。

在保留旧版三张表与自增 ID 的前提下，追加：
- UID：跨设备稳定标识，用于双端合并
- UpdatedAt：UTC ISO 时间，最后修改优先
- DeletedAt：软删除标记，保证删除操作可以同步
- 图片 SHA256：用于同步去重
"""
from __future__ import annotations

import hashlib
import socket
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

SCHEMA_VERSION = 2

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS "PostOfficeInformation" (
    "ID" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
    "Province" TEXT,
    "City" TEXT,
    "County" TEXT,
    "Sitename" TEXT,
    "ZipCode" TEXT,
    "Jinrong" TEXT,
    "Address" TEXT,
    "Phone" TEXT,
    "Time" text,
    "SiteSuffix" TEXT,
    "Update_time" DATE NOT NULL
);
CREATE TABLE IF NOT EXISTS "Postmark" (
    "PostOfficeID" INTEGER NOT NULL,
    "Status_ri" integer NOT NULL DEFAULT 0,
    "Note" TEXT,
    "Status_jing" integer NOT NULL DEFAULT 0,
    "JingInformation" TEXT,
    "Update_time" DATE NOT NULL,
    PRIMARY KEY ("PostOfficeID"),
    FOREIGN KEY ("PostOfficeID") REFERENCES "PostOfficeInformation" ("ID") ON DELETE CASCADE ON UPDATE CASCADE
);
CREATE TABLE IF NOT EXISTS "Image" (
    "ID" INTEGER PRIMARY KEY AUTOINCREMENT,
    "PostOfficeID" INTEGER,
    "img" blob,
    FOREIGN KEY ("PostOfficeID") REFERENCES "PostOfficeInformation" ("ID") ON DELETE SET NULL ON UPDATE CASCADE
);
CREATE TABLE IF NOT EXISTS "AppMeta" (
    "Key" TEXT NOT NULL PRIMARY KEY,
    "Value" TEXT
);
"""

INDEX_SQL = [
    'CREATE INDEX IF NOT EXISTS "idx_poi_province" ON "PostOfficeInformation" ("Province")',
    'CREATE INDEX IF NOT EXISTS "idx_poi_city" ON "PostOfficeInformation" ("City")',
    'CREATE INDEX IF NOT EXISTS "idx_poi_county" ON "PostOfficeInformation" ("County")',
    'CREATE INDEX IF NOT EXISTS "idx_poi_sitename" ON "PostOfficeInformation" ("Sitename")',
    'CREATE INDEX IF NOT EXISTS "idx_pm_office" ON "Postmark" ("PostOfficeID")',
    'CREATE INDEX IF NOT EXISTS "idx_img_office" ON "Image" ("PostOfficeID")',
    'CREATE INDEX IF NOT EXISTS "idx_img_office_sha" ON "Image" ("PostOfficeUID", "SHA256")',
    'CREATE UNIQUE INDEX IF NOT EXISTS "idx_poi_uid" ON "PostOfficeInformation" ("UID")',
    'CREATE UNIQUE INDEX IF NOT EXISTS "idx_pm_uid" ON "Postmark" ("UID")',
    'CREATE UNIQUE INDEX IF NOT EXISTS "idx_img_uid" ON "Image" ("UID")',
]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def date_to_timestamp(value: Optional[str], fallback: str) -> str:
    """把旧版 DATE（YYYY-MM-DD）转成可比较的 UTC 时间戳。"""
    if not value:
        return fallback
    text = str(value).strip()
    if not text:
        return fallback
    if "T" in text:
        return text if text.endswith("Z") else text + "Z"
    return text[:10] + "T00:00:00.000Z"


def connect(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()}


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    if column not in table_columns(conn, table):
        conn.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {ddl}')


def get_meta(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute('SELECT "Value" FROM "AppMeta" WHERE "Key" = ?', (key,)).fetchone()
    return row[0] if row and row[0] is not None else default


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        'INSERT INTO "AppMeta" ("Key", "Value") VALUES (?, ?) '
        'ON CONFLICT("Key") DO UPDATE SET "Value" = excluded."Value"',
        (key, value),
    )


def device_id(conn: sqlite3.Connection) -> str:
    value = get_meta(conn, "device_id")
    if not value:
        value = uuid.uuid4().hex
        set_meta(conn, "device_id", value)
        conn.commit()
    return value


def device_name() -> str:
    try:
        return socket.gethostname() or "PC"
    except Exception:
        return "PC"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def migrate(db_path: str | Path, progress: Optional[Callable[[str, int, int], None]] = None) -> dict:
    """执行幂等迁移，返回统计信息。旧数据库会原地升级，不删除任何原有记录。"""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    report = {"offices": 0, "postmarks": 0, "images": 0, "hashed": 0, "orphan_postmarks": 0, "orphan_images": 0}
    try:
        conn.executescript(SCHEMA_SQL)

        _ensure_column(conn, "PostOfficeInformation", "UID", "TEXT")
        _ensure_column(conn, "PostOfficeInformation", "UpdatedAt", "TEXT")
        _ensure_column(conn, "PostOfficeInformation", "DeletedAt", "TEXT")
        _ensure_column(conn, "Postmark", "UID", "TEXT")
        _ensure_column(conn, "Postmark", "PostOfficeUID", "TEXT")
        _ensure_column(conn, "Postmark", "UpdatedAt", "TEXT")
        _ensure_column(conn, "Postmark", "DeletedAt", "TEXT")
        _ensure_column(conn, "Image", "UID", "TEXT")
        _ensure_column(conn, "Image", "PostOfficeUID", "TEXT")
        _ensure_column(conn, "Image", "SHA256", "TEXT")
        _ensure_column(conn, "Image", "UpdatedAt", "TEXT")
        _ensure_column(conn, "Image", "DeletedAt", "TEXT")

        now = utc_now()

        # 1) 网点：补齐 UID / UpdatedAt
        rows = conn.execute(
            'SELECT "ID", "Update_time", "UID", "UpdatedAt" FROM "PostOfficeInformation"'
        ).fetchall()
        for row in rows:
            uid = row["UID"] or uuid.uuid4().hex
            updated = row["UpdatedAt"] or date_to_timestamp(row["Update_time"], now)
            if uid != row["UID"] or updated != row["UpdatedAt"]:
                conn.execute(
                    'UPDATE "PostOfficeInformation" SET "UID" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
                    (uid, updated, row["ID"]),
                )
                report["offices"] += 1
        conn.commit()

        # 2) 跑戳记录：补齐 UID / PostOfficeUID / UpdatedAt
        rows = conn.execute(
            'SELECT pm."PostOfficeID", pm."Update_time", pm."UID", pm."PostOfficeUID", pm."UpdatedAt", '
            'p."UID" AS office_uid '
            'FROM "Postmark" pm LEFT JOIN "PostOfficeInformation" p ON p."ID" = pm."PostOfficeID"'
        ).fetchall()
        for row in rows:
            uid = row["UID"] or uuid.uuid4().hex
            office_uid = row["office_uid"] or row["PostOfficeUID"]
            updated = row["UpdatedAt"] or date_to_timestamp(row["Update_time"], now)
            if uid != row["UID"] or office_uid != row["PostOfficeUID"] or updated != row["UpdatedAt"]:
                conn.execute(
                    'UPDATE "Postmark" SET "UID" = ?, "PostOfficeUID" = ?, "UpdatedAt" = ? WHERE "PostOfficeID" = ?',
                    (uid, office_uid, updated, row["PostOfficeID"]),
                )
                report["postmarks"] += 1
        conn.commit()

        # 3) 图片：补齐 UID / PostOfficeUID / SHA256 / UpdatedAt
        rows = conn.execute(
            'SELECT i."ID", i."img", i."UID", i."PostOfficeUID", i."SHA256", i."UpdatedAt", '
            'p."UID" AS office_uid, p."UpdatedAt" AS office_updated '
            'FROM "Image" i LEFT JOIN "PostOfficeInformation" p ON p."ID" = i."PostOfficeID"'
        ).fetchall()
        total = len(rows)
        for index, row in enumerate(rows, 1):
            uid = row["UID"] or uuid.uuid4().hex
            office_uid = row["office_uid"] or row["PostOfficeUID"]
            digest = row["SHA256"]
            blob = row["img"]
            if blob is not None and not digest:
                digest = sha256_bytes(blob)
                report["hashed"] += 1
            updated = row["UpdatedAt"] or row["office_updated"] or now
            if (uid != row["UID"] or office_uid != row["PostOfficeUID"] or
                    digest != row["SHA256"] or updated != row["UpdatedAt"]):
                conn.execute(
                    'UPDATE "Image" SET "UID" = ?, "PostOfficeUID" = ?, "SHA256" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
                    (uid, office_uid, digest, updated, row["ID"]),
                )
                report["images"] += 1
            if progress and (index % 10 == 0 or index == total):
                progress("正在为戳图建立校验值", index, total)
        conn.commit()

        # 4) 索引（唯一索引若因历史重复失败，则保留普通索引，避免阻断启动）
        for statement in INDEX_SQL:
            try:
                conn.execute(statement)
            except sqlite3.IntegrityError:
                conn.execute(statement.replace("UNIQUE INDEX", "INDEX"))
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

        if not get_meta(conn, "device_id"):
            set_meta(conn, "device_id", uuid.uuid4().hex)
        if not get_meta(conn, "device_name"):
            set_meta(conn, "device_name", device_name())
        set_meta(conn, "schema_version", str(SCHEMA_VERSION))
        conn.commit()

        report["orphan_postmarks"] = conn.execute(
            'SELECT COUNT(*) FROM "Postmark" pm LEFT JOIN "PostOfficeInformation" p ON p."ID" = pm."PostOfficeID" '
            'WHERE p."ID" IS NULL'
        ).fetchone()[0]
        report["orphan_images"] = conn.execute(
            'SELECT COUNT(*) FROM "Image" i LEFT JOIN "PostOfficeInformation" p ON p."ID" = i."PostOfficeID" '
            'WHERE p."ID" IS NULL'
        ).fetchone()[0]
        return report
    finally:
        conn.close()
