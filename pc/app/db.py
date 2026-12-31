"""SQLite 连接、建表与版本迁移。

在保留旧版三张表与自增 ID 的前提下，追加：
- UID：跨设备稳定标识，用于双端合并
- UpdatedAt：UTC ISO 时间，最后修改优先
- DeletedAt：软删除标记，保证删除操作可以同步
- 图片 SHA256：用于同步去重
- v3：收藏标记 Favorite、本地同步/更新日志表 SyncLog
- v4：周一至周日营业标记（OpenMon..OpenSun）、官网营业时间 OpenHours、
      景图戳卡命名 JingCards、图片自定义名称 Image.Name（不再新增地图坐标列）
- v5：剔除港澳台旧库残留（软删除保留同步墓碑，并清理关联景戳/戳图大字段）
- v6：无损清理旧版手机同步误写入的字面量 "null"（网点后缀、地址、备注、图片名等）
"""
from __future__ import annotations

import hashlib
import socket
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from . import regions, schedule

SCHEMA_VERSION = 6


def stable_uid(kind: str, *parts: str) -> str:
    """跨设备确定性 UID：同一官网页在 PC / 安卓独立补齐后得到相同 UID，避免同步重复。"""
    raw = "stampalbum:" + kind + ":v1|" + "|".join((p or "").strip() for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def stable_office_uid(province: str, city: str, county: str, sitename: str) -> str:
    return stable_uid("office", province, city, county, sitename)


def stable_postmark_uid(office_uid: str) -> str:
    return stable_uid("postmark", office_uid)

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
CREATE TABLE IF NOT EXISTS "SyncLog" (
    "ID" INTEGER PRIMARY KEY AUTOINCREMENT,
    "Ts" TEXT NOT NULL,
    "Kind" TEXT NOT NULL,
    "Summary" TEXT,
    "Device" TEXT
);
CREATE TABLE IF NOT EXISTS "ImageMeta" (
    "UID" TEXT NOT NULL PRIMARY KEY,
    "PostOfficeUID" TEXT,
    "SHA256" TEXT,
    "Size" INTEGER NOT NULL DEFAULT 0,
    "UpdatedAt" TEXT,
    "DeletedAt" TEXT,
    "HasBlob" INTEGER NOT NULL DEFAULT 0,
    "Name" TEXT
);
"""

TRIGGER_SQL = """
CREATE TRIGGER IF NOT EXISTS "trg_img_meta_ai" AFTER INSERT ON "Image" BEGIN
    INSERT OR REPLACE INTO "ImageMeta" ("UID","PostOfficeUID","SHA256","Size","UpdatedAt","DeletedAt","HasBlob","Name")
    SELECT NEW."UID", NEW."PostOfficeUID", NEW."SHA256", COALESCE(LENGTH(NEW."img"), 0), NEW."UpdatedAt",
           NEW."DeletedAt", CASE WHEN NEW."img" IS NOT NULL THEN 1 ELSE 0 END, NEW."Name"
    WHERE NEW."UID" IS NOT NULL;
END;
CREATE TRIGGER IF NOT EXISTS "trg_img_meta_au" AFTER UPDATE ON "Image" BEGIN
    DELETE FROM "ImageMeta" WHERE "UID" = OLD."UID";
    INSERT OR REPLACE INTO "ImageMeta" ("UID","PostOfficeUID","SHA256","Size","UpdatedAt","DeletedAt","HasBlob","Name")
    SELECT NEW."UID", NEW."PostOfficeUID", NEW."SHA256", COALESCE(LENGTH(NEW."img"), 0), NEW."UpdatedAt",
           NEW."DeletedAt", CASE WHEN NEW."img" IS NOT NULL THEN 1 ELSE 0 END, NEW."Name"
    WHERE NEW."UID" IS NOT NULL;
END;
CREATE TRIGGER IF NOT EXISTS "trg_img_meta_ad" AFTER DELETE ON "Image" BEGIN
    DELETE FROM "ImageMeta" WHERE "UID" = OLD."UID";
END;
"""

INDEX_SQL = [
    'CREATE INDEX IF NOT EXISTS "idx_poi_province" ON "PostOfficeInformation" ("Province")',
    'CREATE INDEX IF NOT EXISTS "idx_poi_city" ON "PostOfficeInformation" ("City")',
    'CREATE INDEX IF NOT EXISTS "idx_poi_county" ON "PostOfficeInformation" ("County")',
    'CREATE INDEX IF NOT EXISTS "idx_poi_sitename" ON "PostOfficeInformation" ("Sitename")',
    'CREATE INDEX IF NOT EXISTS "idx_pm_office" ON "Postmark" ("PostOfficeID")',
    'CREATE INDEX IF NOT EXISTS "idx_img_office" ON "Image" ("PostOfficeID")',
    'CREATE INDEX IF NOT EXISTS "idx_img_office_sha" ON "Image" ("PostOfficeUID", "SHA256")',
    'CREATE INDEX IF NOT EXISTS "idx_synclog_ts" ON "SyncLog" ("Ts")',
    'CREATE INDEX IF NOT EXISTS "idx_imgmeta_updated" ON "ImageMeta" ("UpdatedAt")',
    'CREATE INDEX IF NOT EXISTS "idx_poi_uid" ON "PostOfficeInformation" ("UID")',
    'CREATE INDEX IF NOT EXISTS "idx_pm_uid" ON "Postmark" ("UID")',
    'CREATE INDEX IF NOT EXISTS "idx_img_uid" ON "Image" ("UID")',
    'CREATE INDEX IF NOT EXISTS "idx_poi_favorite" ON "PostOfficeInformation" ("Favorite")',
]

# 仅保留业务新增列；v3 旧库里的 Latitude/Longitude 等地图列原样保留但不读取、不写入。
OFFICE_EXTRA_COLUMNS = [
    ("Favorite", "INTEGER NOT NULL DEFAULT 0"),
    ("OpenMon", "INTEGER"),
    ("OpenTue", "INTEGER"),
    ("OpenWed", "INTEGER"),
    ("OpenThu", "INTEGER"),
    ("OpenFri", "INTEGER"),
    ("OpenSat", "INTEGER"),
    ("OpenSun", "INTEGER"),
    ("OpenHours", "TEXT"),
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
    try:
        conn.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.Error:
        pass
    return conn


def table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()}


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> bool:
    if column not in table_columns(conn, table):
        conn.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {ddl}')
        return True
    return False


def get_meta(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    try:
        row = conn.execute('SELECT "Value" FROM "AppMeta" WHERE "Key" = ?', (key,)).fetchone()
    except sqlite3.Error:
        return default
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


def purge_excluded_provinces(conn: sqlite3.Connection, now: Optional[str] = None) -> int:
    """软删除港澳台网点（保留同步墓碑），并清理关联景戳/戳图大字段。返回移除的网点数。"""
    stamp = now or utc_now()
    rows = conn.execute(
        'SELECT "ID", "Province" FROM "PostOfficeInformation" '
        'WHERE ("DeletedAt" IS NULL OR "DeletedAt" = "")'
    ).fetchall()
    ids = [int(row["ID"]) for row in rows if regions.is_excluded_province(row["Province"])]
    if not ids:
        return 0
    for office_id in ids:
        conn.execute(
            'UPDATE "PostOfficeInformation" SET "DeletedAt" = ?, "UpdatedAt" = ? '
            'WHERE "ID" = ? AND ("DeletedAt" IS NULL OR "DeletedAt" = "")',
            (stamp, stamp, office_id),
        )
        conn.execute(
            'UPDATE "Postmark" SET "DeletedAt" = ?, "UpdatedAt" = ? '
            'WHERE "PostOfficeID" = ? AND ("DeletedAt" IS NULL OR "DeletedAt" = "")',
            (stamp, stamp, office_id),
        )
        conn.execute(
            'UPDATE "Image" SET "DeletedAt" = ?, "UpdatedAt" = ?, "img" = NULL '
            'WHERE "PostOfficeID" = ? AND ("DeletedAt" IS NULL OR "DeletedAt" = "")',
            (stamp, stamp, office_id),
        )
    return len(ids)


NULL_LITERAL_COLUMNS = {
    "PostOfficeInformation": ["ZipCode", "Jinrong", "Address", "Phone", "Time", "SiteSuffix", "OpenHours", "DeletedAt"],
    "Postmark": ["Note", "JingInformation", "JingCards", "DeletedAt"],
    "Image": ["Name", "DeletedAt"],
    "ImageMeta": ["Name", "DeletedAt"],
}


def cleanup_null_literals(conn: sqlite3.Connection) -> int:
    """无损清理历史版本安卓端 org.json optString(null) 误写入的字面量 "null"。

    只匹配整格恰为 null（忽略大小写和首尾空白）的文本，不修改真实内容和 UpdatedAt。
    """
    cleaned = 0
    for table, columns in NULL_LITERAL_COLUMNS.items():
        for column in columns:
            try:
                cur = conn.execute(
                    f'UPDATE "{table}" SET "{column}" = NULL WHERE lower(trim("{column}")) = \'null\''
                )
                cleaned += max(0, cur.rowcount or 0)
            except sqlite3.Error:
                continue
    return cleaned


def quick_check(conn: sqlite3.Connection) -> tuple[bool, str]:
    try:
        row = conn.execute("PRAGMA quick_check").fetchone()
        message = row[0] if row else "unknown"
        return message == "ok", str(message)
    except sqlite3.Error as exc:
        return False, str(exc)


def migrate(db_path: str | Path, progress: Optional[Callable[[str, int, int], None]] = None) -> dict:
    """执行幂等迁移，返回统计信息。旧数据库会原地升级，不删除任何原有记录。"""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    report = {"offices": 0, "postmarks": 0, "images": 0, "hashed": 0,
              "schedules": 0, "schema_before": 0, "excluded_removed": 0,
              "null_literals_cleaned": 0,
              "orphan_postmarks": 0, "orphan_images": 0, "wal": False}
    try:
        try:
            row = conn.execute("PRAGMA user_version").fetchone()
            report["schema_before"] = int(row[0] if row else 0)
        except Exception:
            report["schema_before"] = 0
        try:
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()
            report["wal"] = bool(mode and str(mode[0]).lower() == "wal")
        except sqlite3.Error:
            pass
        conn.executescript(SCHEMA_SQL)

        _ensure_column(conn, "PostOfficeInformation", "UID", "TEXT")
        _ensure_column(conn, "PostOfficeInformation", "UpdatedAt", "TEXT")
        _ensure_column(conn, "PostOfficeInformation", "DeletedAt", "TEXT")
        for column, ddl in OFFICE_EXTRA_COLUMNS:
            _ensure_column(conn, "PostOfficeInformation", column, ddl)
        _ensure_column(conn, "Postmark", "UID", "TEXT")
        _ensure_column(conn, "Postmark", "PostOfficeUID", "TEXT")
        _ensure_column(conn, "Postmark", "UpdatedAt", "TEXT")
        _ensure_column(conn, "Postmark", "DeletedAt", "TEXT")
        _ensure_column(conn, "Postmark", "JingCards", "TEXT")
        _ensure_column(conn, "Image", "UID", "TEXT")
        _ensure_column(conn, "Image", "PostOfficeUID", "TEXT")
        _ensure_column(conn, "Image", "SHA256", "TEXT")
        _ensure_column(conn, "Image", "UpdatedAt", "TEXT")
        _ensure_column(conn, "Image", "DeletedAt", "TEXT")
        _ensure_column(conn, "Image", "Name", "TEXT")
        _ensure_column(conn, "ImageMeta", "Name", "TEXT")
        # 触发器定义升级（旧库同名触发器需重建，才能把 Name 同步进轻量索引）
        for trigger in ("trg_img_meta_ai", "trg_img_meta_au", "trg_img_meta_ad"):
            conn.execute(f'DROP TRIGGER IF EXISTS "{trigger}"')
        conn.executescript(TRIGGER_SQL)

        now = utc_now()
        report["null_literals_cleaned"] = cleanup_null_literals(conn)
        conn.commit()

        # 1) 网点：补齐 UID / UpdatedAt / Favorite，并从旧版 Time 文本无损回填 7 天营业标记
        rows = conn.execute(
            'SELECT "ID", "Update_time", "UID", "UpdatedAt", "Favorite", "Time", '
            + ", ".join(f'"{column}"' for column in schedule.DAY_COLUMNS)
            + ', "OpenHours" FROM "PostOfficeInformation"'
        ).fetchall()
        for row in rows:
            uid = row["UID"] or uuid.uuid4().hex
            updated = row["UpdatedAt"] or date_to_timestamp(row["Update_time"], now)
            favorite = row["Favorite"]
            changed = False
            if uid != row["UID"] or updated != row["UpdatedAt"] or favorite is None:
                conn.execute(
                    'UPDATE "PostOfficeInformation" SET "UID" = ?, "UpdatedAt" = ?, "Favorite" = ? WHERE "ID" = ?',
                    (uid, updated, int(favorite or 0), row["ID"]),
                )
                report["offices"] += 1
            flags = schedule.row_flags(row)
            hours = schedule.normalize_hours(row["OpenHours"])
            if not schedule.flags_known(flags):
                parsed = schedule.parse_day_flags_from_text(row["Time"])
                legacy = schedule.normalize_hours(row["Time"])
                if schedule.flags_known(parsed):
                    assignments = ", ".join(f'"{column}" = ?' for column in schedule.DAY_COLUMNS)
                    conn.execute(
                        f'UPDATE "PostOfficeInformation" SET {assignments}, "OpenHours" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
                        [*parsed, hours or "", now, row["ID"]],
                    )
                    changed = True
                elif not hours and legacy and legacy != "未知":
                    # 只有自由文本营业时间、没有星期标记：原文保留到 OpenHours，Time 字段不动
                    conn.execute(
                        'UPDATE "PostOfficeInformation" SET "OpenHours" = ?, "UpdatedAt" = ? WHERE "ID" = ?',
                        (legacy, now, row["ID"]),
                    )
                    changed = True
            if changed:
                report["schedules"] += 1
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
        # 注意：不在这里读取 img 大字段；仅当缺少 SHA256 时才按 ID 单独读取并计算哈希
        rows = conn.execute(
            'SELECT i."ID", i."UID", i."PostOfficeUID", i."SHA256", i."UpdatedAt", '
            'p."UID" AS office_uid, p."UpdatedAt" AS office_updated '
            'FROM "Image" i LEFT JOIN "PostOfficeInformation" p ON p."ID" = i."PostOfficeID"'
        ).fetchall()
        total = len(rows)
        for index, row in enumerate(rows, 1):
            uid = row["UID"] or uuid.uuid4().hex
            office_uid = row["office_uid"] or row["PostOfficeUID"]
            digest = row["SHA256"]
            if not digest:
                blob_row = conn.execute('SELECT "img" FROM "Image" WHERE "ID" = ?', (row["ID"],)).fetchone()
                if blob_row is not None and blob_row["img"] is not None:
                    digest = sha256_bytes(blob_row["img"])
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

        # 3.5) 图片元数据索引表：快照/版本号查询只读轻量索引，不触碰大字段 img
        try:
            img_count = conn.execute('SELECT COUNT(*) FROM "Image" WHERE "UID" IS NOT NULL').fetchone()[0]
            meta_count = conn.execute('SELECT COUNT(*) FROM "ImageMeta"').fetchone()[0]
            if img_count != meta_count or report["schema_before"] < 4:
                conn.execute('DELETE FROM "ImageMeta"')
                conn.execute(
                    'INSERT OR REPLACE INTO "ImageMeta" '
                    '("UID","PostOfficeUID","SHA256","Size","UpdatedAt","DeletedAt","HasBlob","Name") '
                    'SELECT "UID", "PostOfficeUID", "SHA256", COALESCE(LENGTH("img"), 0), "UpdatedAt", '
                    '"DeletedAt", CASE WHEN "img" IS NOT NULL THEN 1 ELSE 0 END, "Name" '
                    'FROM "Image" WHERE "UID" IS NOT NULL'
                )
                conn.commit()
        except sqlite3.Error:
            pass

        # 3.6) 港澳台不属于中国邮政网点范围：软删除旧库残留并保留同步墓碑
        report["excluded_removed"] = purge_excluded_provinces(conn, now)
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