"""局域网直传服务 v2（HTTP/1.1 + gzip + 长连接 + PIN 配对 + HMAC 签名）。

相比 v1：
- 快照默认 gzip 压缩，支持 ETag/304（数据未变化时零传输）
- 保持 HTTP/1.1 长连接，减少握手开销
- 配对 PIN 失败限流（60 秒内 5 次错误锁定），令牌 12 小时过期，可随时轮换 PIN 使旧令牌失效
- 写操作必须携带 X-Auth + X-Sign（HMAC-SHA256），请求体大小限制，字段白名单
- 支持戳图按需传输（清单 + 单张二进制 + SHA-256 校验），只补缺失图片
- UDP 8766 自动发现
"""
from __future__ import annotations

import gzip
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import threading
import time
import uuid
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional
from urllib.parse import urlparse

from . import regions, repo
from .config import APP_VERSION
from . import schedule
from .db import connect, device_id, device_name, get_meta, set_meta, utc_now, stable_office_uid

PROTOCOL_VERSION = 2
DEFAULT_PORT = 8765
DISCOVERY_PORT = 8766
DISCOVERY_MAGIC = b"STAMPALBUM_DISCOVER_V2"
TOKEN_TTL_SECONDS = 12 * 3600
MAX_APPLY_BODY = 64 * 1024 * 1024  # 首次全量对齐可能携带数万条网点/跑戳更新，留足余量
MAX_IMAGE_BODY = 60 * 1024 * 1024
MAX_HANDSHAKE_BODY = 8192
PIN_MAX_FAILURES = 5
PIN_LOCK_SECONDS = 60.0
FEATURES = ["snapshot-gzip", "etag", "images", "smart-merge", "hmac", "trusted-auto"]
TRUST_META_KEY = "lan_trusted_devices"
TRUST_MAX_DEVICES = 16


def new_pin() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def sign_body(token: str, body: bytes) -> str:
    return hmac.new(token.encode("utf-8"), body, hashlib.sha256).hexdigest()


def _sanitize_text(value, max_len: int = 500):
    if value is None:
        return None
    if isinstance(value, str) and value.strip().lower() == "null":
        # 旧版安卓 org.json optString(JSON null) 会写入字面量 "null"，入口统一清洗
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return str(value)[:max_len]


def _office_dict(row) -> dict:
    return {
        "uid": row["UID"], "province": row["Province"], "city": row["City"],
        "county": row["County"], "sitename": row["Sitename"],
        "zipcode": row["ZipCode"], "jinrong": row["Jinrong"], "address": row["Address"],
        "phone": row["Phone"], "time": row["Time"], "site_suffix": row["SiteSuffix"],
        "open_days": schedule.row_flags(row), "open_hours": row["OpenHours"] or "",
        "update_time": row["Update_time"], "updated_at": row["UpdatedAt"] or "0000-01-01T00:00:00.000Z",
        "deleted_at": row["DeletedAt"], "favorite": int(row["Favorite"] or 0),
    }


def _pm_dict(row) -> dict:
    return {
        "uid": row["UID"], "office_uid": row["PostOfficeUID"],
        "status_ri": int(row["Status_ri"] or 0), "note": row["Note"],
        "status_jing": int(row["Status_jing"] or 0), "jing_information": row["JingInformation"],
        "jing_cards": row["JingCards"] or "", "update_time": row["Update_time"], "updated_at": row["UpdatedAt"] or "0000-01-01T00:00:00.000Z",
        "deleted_at": row["DeletedAt"],
    }


def data_version(conn) -> str:
    parts = []
    for table in ("PostOfficeInformation", "Postmark", "ImageMeta"):
        row = conn.execute(
            f'SELECT COUNT(*), COALESCE(MAX("UpdatedAt"), ""), COALESCE(SUM(LENGTH(COALESCE("UpdatedAt", ""))), 0), '
            f'COALESCE(SUM(COALESCE("UpdatedAt" = "" OR "UpdatedAt" IS NULL, 0)), 0) FROM "{table}"'
        ).fetchone()
        parts.append("|".join(str(x) for x in row))
    return hashlib.sha256(";".join(parts).encode("utf-8")).hexdigest()[:24]


def build_snapshot(conn, include_images: bool = True) -> dict:
    device = get_meta(conn, "device_id") or device_id(conn)
    name = get_meta(conn, "device_name") or device_name()
    offices = []
    for row in conn.execute('SELECT * FROM "PostOfficeInformation" ORDER BY "ID"').fetchall():
        if not row["DeletedAt"] and regions.is_excluded_province(row["Province"]):
            continue
        offices.append(_office_dict(row))
    postmarks = [_pm_dict(r) for r in conn.execute('SELECT * FROM "Postmark" ORDER BY "PostOfficeID"').fetchall()]
    images = []
    if include_images:
        # 只查元数据，不加载大字段 img；LENGTH(img) 在 SQLite 内计算，避免把几百 MB 图片读进内存
        rows = conn.execute(
            'SELECT "UID", "PostOfficeUID", "SHA256", "Size" AS size, "UpdatedAt", "DeletedAt", '
            '"HasBlob" AS has_blob, "Name" FROM "ImageMeta" ORDER BY "UID"'
        ).fetchall()
        for row in rows:
            if not row["UID"]:
                continue
            images.append({
                "uid": row["UID"], "office_uid": row["PostOfficeUID"], "sha256": row["SHA256"],
                "size": int(row["size"] or 0),
                "updated_at": row["UpdatedAt"] or "0000-01-01T00:00:00.000Z",
                "deleted_at": row["DeletedAt"], "has_blob": bool(row["has_blob"]),
                "name": row["Name"] or "",
            })
    return {
        "protocol": PROTOCOL_VERSION, "app": "StampAlbum", "app_version": APP_VERSION,
        "device_id": device, "device_name": name, "server_time": utc_now(),
        "version": data_version(conn),
        "offices": offices, "postmarks": postmarks, "images": images,
    }


_OFFICE_FIELDS = [
    "province", "city", "county", "sitename", "zipcode", "jinrong", "address", "phone",
    "time", "site_suffix", "open_days", "open_hours", "update_time", "updated_at", "deleted_at", "favorite",
]


def _differs(item: dict, local) -> bool:
    pairs = [
        ("province", "Province"), ("city", "City"), ("county", "County"), ("sitename", "Sitename"),
        ("zipcode", "ZipCode"), ("jinrong", "Jinrong"), ("address", "Address"), ("phone", "Phone"),
        ("time", "Time"), ("site_suffix", "SiteSuffix"),
    ]
    for key, column in pairs:
        a = item.get(key)
        b = local[column]
        if (a if a is not None else "") != (b if b is not None else ""):
            return True
    if item.get("open_days") is not None and schedule.normalize_flags(item.get("open_days")) != schedule.row_flags(local):
        return True
    if item.get("open_hours") is not None and (item.get("open_hours") or "") != (local["OpenHours"] or ""):
        return True
    return int(item.get("favorite") or 0) != int(local["Favorite"] or 0)


def apply_payload(db_path, payload: dict, server_device: Optional[str] = None) -> dict:
    """应用客户端提交的变更列表（仅接受字段白名单；时间新者胜，同毫秒按设备 ID 确定性裁决）。"""
    if not isinstance(payload, dict):
        raise ValueError("payload 必须是 JSON 对象")
    remote_device = str(payload.get("device_id") or "")
    offices = payload.get("offices") or []
    postmarks = payload.get("postmarks") or []
    images = payload.get("images") or []
    if not isinstance(offices, list) or not isinstance(postmarks, list) or not isinstance(images, list):
        raise ValueError("offices/postmarks/images 必须是数组")
    if len(offices) + len(postmarks) + len(images) > 60000:
        raise ValueError("单次同步条目过多")
    stats = {"offices": {"added": 0, "updated": 0, "skipped": 0},
             "postmarks": {"added": 0, "updated": 0, "skipped": 0},
             "images": {"added": 0, "updated": 0, "skipped": 0}}
    conn = connect(db_path)
    conn.isolation_level = None
    try:
        if server_device is None:
            server_device = get_meta(conn, "device_id")
        conn.execute("BEGIN IMMEDIATE")
        office_by_uid = {}
        for row in conn.execute('SELECT * FROM "PostOfficeInformation"').fetchall():
            if row["UID"]:
                office_by_uid[row["UID"]] = row
        natural = {}
        for row in office_by_uid.values():
            if not row["DeletedAt"]:
                key = tuple((row[k] or "").strip() for k in ("Province", "City", "County", "Sitename"))
                natural.setdefault(key, row["UID"])
        # 旧版两端独立补齐全国时 UID 为随机值，同一网点 UID 不同；按自然键把来件 UID 归并到本地 UID
        office_uid_alias = {}
        now = utc_now()
        today = date.today().isoformat()

        for raw in offices:
            if not isinstance(raw, dict):
                continue
            item = {key: raw.get(key) for key in _OFFICE_FIELDS}
            if not item.get("deleted_at") and regions.is_excluded_province(item.get("province")):
                stats["offices"]["skipped"] += 1
                continue
            for key in ("province", "city", "county", "sitename", "zipcode", "jinrong", "address",
                        "phone", "time", "site_suffix", "open_hours", "deleted_at"):
                item[key] = _sanitize_text(item.get(key), 300)
            item["update_time"] = _sanitize_text(item.get("update_time"), 40)
            uid = str(raw.get("uid") or "")
            nkey = (item["province"], item["city"], item["county"], item["sitename"])
            local = office_by_uid.get(uid) if uid else None
            if local is None and not item.get("deleted_at") and all(nkey):
                canonical = natural.get(nkey)
                if canonical and canonical != uid:
                    if uid:
                        office_uid_alias[uid] = canonical
                    uid = canonical
                    local = office_by_uid.get(uid)
            if not uid:
                uid = natural.get(nkey) or ""
                if not uid and not item.get("deleted_at"):
                    uid = uuid.uuid4().hex
            if not uid:
                stats["offices"]["skipped"] += 1
                continue
            item["uid"] = uid
            incoming_ts = str(item.get("updated_at") or "0000-01-01T00:00:00.000Z")[:40]
            local = office_by_uid.get(uid)
            if local is not None:
                local_ts = local["UpdatedAt"] or "0000-01-01T00:00:00.000Z"
                wins = incoming_ts > local_ts
                if incoming_ts == local_ts and _differs(item, local) and remote_device > (server_device or ""):
                    wins = True
                if wins:
                    try:
                        fav = 1 if int(item.get("favorite") or 0) else 0
                    except (TypeError, ValueError):
                        fav = 0
                    incoming_flags = (schedule.normalize_flags(raw.get("open_days"))
                                      if raw.get("open_days") is not None else schedule.row_flags(local))
                    incoming_hours = (item["open_hours"] if raw.get("open_hours") is not None
                                      else (local["OpenHours"] or ""))
                    day_assign = ", ".join(f'"{column}"=?' for column in schedule.DAY_COLUMNS)
                    conn.execute(
                        'UPDATE "PostOfficeInformation" SET "Province"=?, "City"=?, "County"=?, "Sitename"=?, '
                        '"ZipCode"=?, "Jinrong"=?, "Address"=?, "Phone"=?, "Time"=?, "SiteSuffix"=?, '
                        f'{day_assign}, "OpenHours"=?, '
                        '"Update_time"=?, "UpdatedAt"=?, "DeletedAt"=?, "Favorite"=? WHERE "ID"=?',
                        (item["province"], item["city"], item["county"], item["sitename"], item["zipcode"],
                         item["jinrong"], item["address"], item["phone"], item["time"], item["site_suffix"],
                         *incoming_flags, incoming_hours or "",
                         item["update_time"] or today, incoming_ts, item["deleted_at"], fav, local["ID"]),
                    )
                    stats["offices"]["updated"] += 1
                else:
                    stats["offices"]["skipped"] += 1
            else:
                if item.get("deleted_at"):
                    stats["offices"]["skipped"] += 1
                    continue
                try:
                    fav = 1 if int(item.get("favorite") or 0) else 0
                except (TypeError, ValueError):
                    fav = 0
                day_columns = ", ".join(f'"{column}"' for column in schedule.DAY_COLUMNS)
                day_marks = ", ".join("?" for _ in schedule.DAY_COLUMNS)
                cursor = conn.execute(
                    'INSERT INTO "PostOfficeInformation" '
                    '("Province","City","County","Sitename","ZipCode","Jinrong","Address","Phone","Time",'
                    '"SiteSuffix","Update_time","UID","UpdatedAt","Favorite",' + day_columns + ',"OpenHours") '
                    'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,' + day_marks + ',?)',
                    (item["province"], item["city"], item["county"], item["sitename"], item["zipcode"],
                     item["jinrong"], item["address"], item["phone"], item["time"], item["site_suffix"],
                     item["update_time"] or today, uid, incoming_ts, fav,
                     *schedule.normalize_flags(item.get("open_days")), item.get("open_hours") or ""),
                )
                office_by_uid[uid] = conn.execute(
                    'SELECT * FROM "PostOfficeInformation" WHERE "ID" = ?', (cursor.lastrowid,)
                ).fetchone()
                stats["offices"]["added"] += 1
            if not item.get("deleted_at") and all(nkey):
                natural.setdefault(nkey, uid)

        pm_by_uid = {}
        pm_by_office = {}
        for row in conn.execute('SELECT * FROM "Postmark"').fetchall():
            if row["UID"]:
                pm_by_uid[row["UID"]] = row
            pm_by_office[row["PostOfficeID"]] = row

        for raw in postmarks:
            if not isinstance(raw, dict):
                continue
            office_uid = str(raw.get("office_uid") or "")
            office_uid = office_uid_alias.get(office_uid, office_uid)
            office = office_by_uid.get(office_uid)
            if not office:
                stats["postmarks"]["skipped"] += 1
                continue
            office_id = office["ID"]
            uid = str(raw.get("uid") or "")
            incoming_ts = str(raw.get("updated_at") or "0000-01-01T00:00:00.000Z")[:40]
            local = pm_by_uid.get(uid) or pm_by_office.get(office_id)
            try:
                status_ri = 1 if int(raw.get("status_ri") or 0) == 1 else 0
                status_jing = int(raw.get("status_jing") or 0)
                if status_jing not in (0, 1, 2):
                    status_jing = 0
            except (TypeError, ValueError):
                status_ri, status_jing = 0, 0
            note = _sanitize_text(raw.get("note"), 5000)
            jing_info = _sanitize_text(raw.get("jing_information"), 5000)
            incoming_cards = (_sanitize_text(raw.get("jing_cards"), 20000)
                              if "jing_cards" in raw else None)
            pm_deleted_at = _sanitize_text(raw.get("deleted_at"), 40)
            if local is not None:
                local_ts = local["UpdatedAt"] or "0000-01-01T00:00:00.000Z"
                wins = incoming_ts > local_ts
                if incoming_ts == local_ts and remote_device > (server_device or ""):
                    wins = True
                if wins:
                    cards_value = incoming_cards if incoming_cards is not None else (local["JingCards"] or "")
                    conn.execute(
                        'UPDATE "Postmark" SET "Status_ri"=?, "Note"=?, "Status_jing"=?, "JingInformation"=?, '
                        '"JingCards"=?, "Update_time"=?, "UpdatedAt"=?, "DeletedAt"=?, "PostOfficeUID"=? '
                        'WHERE "PostOfficeID"=?',
                        (status_ri, note, status_jing, jing_info, cards_value,
                         raw.get("update_time") or today, incoming_ts, pm_deleted_at, office_uid, office_id),
                    )
                    stats["postmarks"]["updated"] += 1
                else:
                    stats["postmarks"]["skipped"] += 1
            else:
                conn.execute(
                    'INSERT OR REPLACE INTO "Postmark" '
                    '("PostOfficeID","Status_ri","Note","Status_jing","JingInformation","JingCards","Update_time",'
                    '"UID","PostOfficeUID","UpdatedAt","DeletedAt") VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                    (office_id, status_ri, note, status_jing, jing_info, incoming_cards or "",
                     raw.get("update_time") or today, uid or uuid.uuid4().hex, office_uid, incoming_ts,
                     pm_deleted_at),
                )
                stats["postmarks"]["added"] += 1

        image_by_uid = {r["UID"]: r for r in conn.execute('SELECT * FROM "Image"').fetchall() if r["UID"]}
        for raw in images:
            if not isinstance(raw, dict):
                continue
            uid = str(raw.get("uid") or "")
            if not uid:
                continue
            incoming_ts = str(raw.get("updated_at") or "0000-01-01T00:00:00.000Z")[:40]
            image_deleted_at = _sanitize_text(raw.get("deleted_at"), 40)
            image_name = _sanitize_text(raw.get("name"), 80)
            local = image_by_uid.get(uid)
            if local is not None:
                if incoming_ts > (local["UpdatedAt"] or "0000-01-01T00:00:00.000Z"):
                    if image_deleted_at:
                        conn.execute(
                            'UPDATE "Image" SET "DeletedAt"=?, "UpdatedAt"=?, "img"=NULL WHERE "ID"=?',
                            (image_deleted_at, incoming_ts, local["ID"]),
                        )
                        stats["images"]["updated"] += 1
                    elif "name" in raw and (image_name or "") != (local["Name"] or ""):
                        conn.execute(
                            'UPDATE "Image" SET "Name"=?, "UpdatedAt"=? WHERE "ID"=?',
                            (image_name or None, incoming_ts, local["ID"]),
                        )
                        stats["images"]["updated"] += 1
                    else:
                        stats["images"]["skipped"] += 1
                else:
                    stats["images"]["skipped"] += 1
            elif image_deleted_at:
                stats["images"]["skipped"] += 1
            else:
                # 仅元数据，图片二进制由 /api/image 单独上传
                stats["images"]["skipped"] += 1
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


def store_image(db_path, uid: str, office_uid: str, data: bytes, updated_at: str = "",
                name: Optional[str] = None) -> str:
    """保存客户端上传的图片，返回 added/updated/skipped。校验 SHA-256 由调用方先做。"""
    digest = hashlib.sha256(data).hexdigest()
    now = updated_at or utc_now()
    clean_name = (_sanitize_text(name, 80) or None) if name is not None else None
    conn = connect(db_path)
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        office = conn.execute(
            'SELECT "ID" FROM "PostOfficeInformation" WHERE "UID" = ? AND "DeletedAt" IS NULL', (office_uid,)
        ).fetchone()
        if not office:
            conn.execute("ROLLBACK")
            raise LookupError("网点不存在")
        local = conn.execute('SELECT * FROM "Image" WHERE "UID" = ?', (uid,)).fetchone()
        if local:
            if now > (local["UpdatedAt"] or "") and local["SHA256"] != digest:
                conn.execute(
                    'UPDATE "Image" SET "img"=?, "SHA256"=?, "UpdatedAt"=?, "DeletedAt"=NULL, '
                    '"PostOfficeID"=?, "PostOfficeUID"=?, "Name"=COALESCE(?, "Name") WHERE "ID"=?',
                    (data, digest, now, office["ID"], office_uid, clean_name, local["ID"]),
                )
                result = "updated"
            elif clean_name is not None and clean_name != (local["Name"] or ""):
                conn.execute(
                    'UPDATE "Image" SET "Name"=?, "UpdatedAt"=? WHERE "ID"=?',
                    (clean_name, now, local["ID"]),
                )
                result = "updated"
            else:
                result = "skipped"
        else:
            conn.execute(
                'INSERT INTO "Image" ("PostOfficeID","img","UID","PostOfficeUID","SHA256","UpdatedAt","Name") '
                'VALUES (?,?,?,?,?,?,?)',
                (office["ID"], data, uid, office_uid, digest, now, clean_name),
            )
            result = "added"
        conn.execute("COMMIT")
        return result
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def fetch_image(db_path, uid: str) -> Optional[dict]:
    conn = connect(db_path)
    try:
        row = conn.execute(
            'SELECT i."img", i."SHA256", i."PostOfficeUID", i."UpdatedAt" FROM "Image" i '
            'WHERE i."UID" = ? AND i."DeletedAt" IS NULL AND i."img" IS NOT NULL', (uid,)
        ).fetchone()
        if not row:
            return None
        return {"data": bytes(row["img"]), "sha256": row["SHA256"], "office_uid": row["PostOfficeUID"],
                "updated_at": row["UpdatedAt"] or ""}
    finally:
        conn.close()


class LanServer:
    """局域网直传 HTTP 服务。所有耗时/阻塞逻辑都在独立线程中运行。"""

    def __init__(self, db_path: str, host: str = "0.0.0.0", port: int = DEFAULT_PORT,
                 on_event: Optional[Callable[[str], None]] = None, discovery: bool = True):
        self.db_path = str(db_path)
        self.host = host
        self.port = int(port)
        self.on_event = on_event
        self.pin = new_pin()
        self._lock = threading.Lock()
        self._tokens: dict[str, dict] = {}
        self._trusted: dict[str, dict] = {}
        self._failures: dict[str, list[float]] = {}
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._discovery_socket: Optional[socket.socket] = None
        self._discovery_thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._discovery_enabled = discovery
        self._active_port: Optional[int] = None
        self._load_trusted()

    # ------------------------------------------------------------ 生命周期
    def start(self) -> int:
        handler = _make_handler(self)
        httpd = ThreadingHTTPServer((self.host, self.port), handler)
        httpd.daemon_threads = True
        self._httpd = httpd
        self._active_port = httpd.server_address[1]
        self._thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.2},
                                        daemon=True, name="lan-http")
        self._thread.start()
        if self._discovery_enabled:
            self._start_discovery()
        self._emit(f"局域网服务已启动：端口 {self._active_port}")
        return self._active_port

    def stop(self) -> None:
        self._stop.set()
        if self._httpd:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
        if self._discovery_socket:
            try:
                self._discovery_socket.close()
            except Exception:
                pass
            self._discovery_socket = None
        self._emit("局域网服务已停止")

    @property
    def running(self) -> bool:
        return self._httpd is not None

    @property
    def active_port(self) -> int:
        return self._active_port or self.port

    def _emit(self, message: str) -> None:
        if self.on_event:
            try:
                self.on_event(message)
            except Exception:
                pass

    # ------------------------------------------------------------ 长期信任
    def _load_trusted(self) -> None:
        try:
            conn = connect(self.db_path)
            try:
                raw = get_meta(conn, TRUST_META_KEY) or ""
            finally:
                conn.close()
            items = json.loads(raw) if raw else []
            if isinstance(items, list):
                loaded = {}
                for item in items[:TRUST_MAX_DEVICES]:
                    if not isinstance(item, dict):
                        continue
                    did = str(item.get("device_id") or "").strip()[:80]
                    secret_hash = str(item.get("secret_hash") or "").strip().lower()
                    if did and len(secret_hash) == 64:
                        loaded[did] = {
                            "device_id": did, "name": str(item.get("name") or "")[:80],
                            "secret_hash": secret_hash, "last_ip": str(item.get("last_ip") or "")[:80],
                            "created": float(item.get("created") or time.time()),
                            "last_seen": float(item.get("last_seen") or time.time()),
                        }
                with self._lock:
                    self._trusted = loaded
        except Exception:  # noqa: BLE001
            with self._lock:
                self._trusted = {}

    def _persist_trusted(self) -> None:
        with self._lock:
            items = sorted(self._trusted.values(), key=lambda v: v.get("last_seen", 0), reverse=True)
        try:
            conn = connect(self.db_path)
            try:
                set_meta(conn, TRUST_META_KEY, json.dumps(items, ensure_ascii=False, separators=(",", ":")))
                conn.commit()
            finally:
                conn.close()
        except Exception:  # noqa: BLE001
            pass

    @property
    def trusted_count(self) -> int:
        with self._lock:
            return len(self._trusted)

    def clear_trusted(self) -> None:
        with self._lock:
            self._trusted.clear()
        self._persist_trusted()
        self._emit("已清除全部信任设备，下次连接需重新输入配对码")

    def forget_trusted(self, device_id_value: str) -> bool:
        did = str(device_id_value or "").strip()
        with self._lock:
            removed = self._trusted.pop(did, None) is not None
        if removed:
            self._persist_trusted()
            self._emit("已解除一台信任设备，下次连接需重新输入配对码")
        return removed

    # ------------------------------------------------------------ 配对与令牌
    def rotate_pin(self) -> str:
        with self._lock:
            self.pin = new_pin()
            self._tokens.clear()
            self._failures.clear()
        self._emit("已轮换配对码，临时令牌全部失效（已信任设备仍可自动连接）")
        return self.pin

    def _locked(self, ip: str) -> int:
        now = time.time()
        with self._lock:
            recent = [t for t in self._failures.get(ip, []) if now - t < PIN_LOCK_SECONDS]
            self._failures[ip] = recent
            if len(recent) >= PIN_MAX_FAILURES:
                return int(PIN_LOCK_SECONDS - (now - recent[0])) + 1
        return 0

    def _issue_token(self, device: str, name: str, ip: str) -> tuple[str, int]:
        token = secrets.token_urlsafe(24)
        now = time.time()
        expires = now + TOKEN_TTL_SECONDS
        with self._lock:
            self._failures.pop(ip, None)
            self._tokens = {t: v for t, v in self._tokens.items() if v["expires"] > now}
            if len(self._tokens) >= 32:
                oldest = min(self._tokens, key=lambda t: self._tokens[t]["issued"])
                self._tokens.pop(oldest, None)
            self._tokens[token] = {"issued": now, "expires": expires, "device_id": device,
                                   "device": device[:80], "name": name[:80], "ip": ip,
                                   "trusted": device in self._trusted}
        return token, TOKEN_TTL_SECONDS

    def handshake(self, pin: str, device: str, name: str, ip: str,
                  trust_secret: str = "") -> tuple[int, dict]:
        """PIN 首次配对，或信任密钥免配对码恢复连接；成功返回 12 小时临时令牌。"""
        device = str(device or "").strip()[:80]
        name = str(name or "").strip()[:80]
        trust_secret = str(trust_secret or "")
        trusted_entry = None
        if trust_secret:
            with self._lock:
                entry = self._trusted.get(device)
                expected = entry.get("secret_hash", "") if entry else ""
                trusted_entry = dict(entry) if entry else None
            actual = hashlib.sha256(trust_secret.encode("utf-8")).hexdigest()
            if not trusted_entry or not expected or not hmac.compare_digest(expected, actual):
                return 401, {"ok": False, "trust_failed": True,
                             "error": "信任已失效，请重新输入电脑端 6 位配对码"}
        else:
            retry = self._locked(ip)
            if retry > 0:
                return 429, {"ok": False, "error": "尝试次数过多，请稍后再试", "retry_after": retry}
            ok = hmac.compare_digest(str(pin or ""), self.pin)
            if not ok:
                with self._lock:
                    self._failures.setdefault(ip, []).append(time.time())
                self._emit(f"配对失败：{ip} ({name or device or '未知设备'})")
                return 401, {"ok": False, "error": "配对码错误"}

        token, expires_in = self._issue_token(device, name, ip)
        device_secret = ""
        now = time.time()
        if device:
            if trusted_entry is None:
                device_secret = secrets.token_urlsafe(32)
                with self._lock:
                    if len(self._trusted) >= TRUST_MAX_DEVICES:
                        oldest = min(self._trusted, key=lambda k: self._trusted[k].get("last_seen", 0))
                        self._trusted.pop(oldest, None)
                    self._trusted[device] = {
                        "device_id": device, "name": name, "last_ip": ip,
                        "secret_hash": hashlib.sha256(device_secret.encode("utf-8")).hexdigest(),
                        "created": now, "last_seen": now,
                    }
                self._persist_trusted()
                self._emit(f"新设备配对成功并设为信任设备：{name or device or ip}")
            else:
                with self._lock:
                    entry = self._trusted.get(device)
                    if entry is not None:
                        entry["name"] = name or entry.get("name", "")
                        entry["last_ip"] = ip
                        entry["last_seen"] = now
                self._persist_trusted()
                self._emit(f"信任设备自动连接：{name or device or ip}")
        reply = {
            "ok": True, "token": token, "expires_in": expires_in,
            "protocol": PROTOCOL_VERSION, "features": FEATURES,
            "trusted": bool(device_secret or trusted_entry is not None),
            "server": self.info(),
        }
        if device_secret:
            reply["device_secret"] = device_secret
        return 200, reply

    def check_token(self, token: str) -> bool:
        if not token:
            return False
        now = time.time()
        with self._lock:
            entry = self._tokens.get(token)
            if not entry:
                return False
            if entry["expires"] <= now:
                self._tokens.pop(token, None)
                return False
            return True

    def verify_signature(self, token: str, body: bytes, signature: str) -> bool:
        if not signature:
            return False
        return hmac.compare_digest(sign_body(token, body), signature.lower())

    def paired_devices(self) -> list[dict]:
        now = time.time()
        with self._lock:
            tokens = [dict(v) for v in self._tokens.values() if v["expires"] > now]
            trusted = {k: dict(v) for k, v in self._trusted.items()}
        devices: list[dict] = []
        seen_trusted: set[str] = set()
        for token_entry in tokens:
            did = str(token_entry.get("device_id") or "")
            is_trusted = did in trusted
            if is_trusted:
                seen_trusted.add(did)
            devices.append({
                "name": token_entry.get("name") or token_entry.get("device") or "设备",
                "ip": token_entry.get("ip", ""), "expires_in": int(max(0, token_entry["expires"] - now)),
                "trusted": is_trusted, "device_id": did,
            })
        for did, entry in trusted.items():
            if did in seen_trusted:
                continue
            devices.append({
                "name": entry.get("name") or did, "ip": entry.get("last_ip", ""),
                "expires_in": None, "trusted": True, "device_id": did,
            })
        return devices

    # ------------------------------------------------------------ 数据
    def info(self) -> dict:
        conn = connect(self.db_path)
        try:
            return {
                "app": "StampAlbum", "app_version": APP_VERSION, "protocol": PROTOCOL_VERSION,
                "device_id": get_meta(conn, "device_id") or device_id(conn),
                "device_name": get_meta(conn, "device_name") or device_name(),
                "port": self.active_port, "features": FEATURES,
                "counts": repo.database_counts(conn),
            }
        finally:
            conn.close()

    def addresses(self) -> list[str]:
        return local_ipv4_addresses()

    def snapshot(self, include_images: bool = True):
        conn = connect(self.db_path)
        try:
            version = data_version(conn)
            payload = build_snapshot(conn, include_images=include_images)
            return payload, version
        finally:
            conn.close()

    # ------------------------------------------------------------ 发现
    def _start_discovery(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            except OSError:
                pass
            sock.bind(("0.0.0.0", DISCOVERY_PORT))
            sock.settimeout(0.5)
            self._discovery_socket = sock

            def loop() -> None:
                while not self._stop.is_set() and self._discovery_socket is sock:
                    try:
                        data, addr = sock.recvfrom(1024)
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                    if not data.startswith(DISCOVERY_MAGIC):
                        continue
                    info = self.info()
                    reply = json.dumps({
                        "app": "StampAlbum", "port": self.active_port,
                        "device_id": info["device_id"], "name": info["device_name"],
                        "protocol": PROTOCOL_VERSION,
                    }, ensure_ascii=False).encode("utf-8")
                    try:
                        sock.sendto(reply, addr)
                    except OSError:
                        pass

            self._discovery_thread = threading.Thread(target=loop, daemon=True, name="lan-discovery")
            self._discovery_thread.start()
        except OSError:
            self._discovery_socket = None


def _make_handler(server_obj: LanServer):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "StampAlbumLAN/2"
        sys_version = ""

        def log_message(self, format, *args):  # noqa: A002
            return

        # ---------------------------------------------------- 工具
        def _send(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8",
                  extra: Optional[dict] = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if body and self.command != "HEAD":
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def _json(self, status: int, payload: dict, gzip_ok: bool = False, extra: Optional[dict] = None) -> None:
            raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            headers = dict(extra or {})
            if gzip_ok and "gzip" in (self.headers.get("Accept-Encoding") or "").lower():
                raw = gzip.compress(raw, compresslevel=5)
                headers["Content-Encoding"] = "gzip"
                headers["Vary"] = "Accept-Encoding"
            self._send(status, raw, extra=headers)

        def _error(self, status: int, message: str, extra: Optional[dict] = None) -> None:
            self._json(status, {"ok": False, "error": message}, extra=extra)

        def _read_body(self, limit: int) -> Optional[bytes]:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > limit:
                self._error(413 if length > limit else 400, "请求体过大或长度无效")
                return None
            data = self.rfile.read(length) if length else b""
            return data

        def _token(self) -> str:
            token = self.headers.get("X-Auth") or ""
            if not token:
                parsed = urlparse(self.path)
                if "token=" in parsed.query:
                    token = parsed.query.split("token=", 1)[1].split("&", 1)[0]
            return token

        def _require_auth(self) -> Optional[str]:
            token = self._token()
            if not server_obj.check_token(token):
                self._error(401, "未配对或令牌已过期，请重新输入配对码")
                return None
            return token

        def _client_ip(self) -> str:
            return self.client_address[0] if self.client_address else ""

        # ---------------------------------------------------- GET
        def do_GET(self):  # noqa: N802
            try:
                path = urlparse(self.path).path
                if path == "/api/ping":
                    self._json(200, {"ok": True, "app": "StampAlbum", "protocol": PROTOCOL_VERSION,
                                     "version": APP_VERSION})
                    return
                if path == "/api/info":
                    self._json(200, server_obj.info())
                    return
                if path == "/api/snapshot":
                    if not self._require_auth():
                        return
                    client = self._client_ip()
                    server_obj._emit(f"手机 {client} 请求快照，正在打包…")
                    conn = connect(server_obj.db_path)
                    try:
                        version = data_version(conn)
                        etag = f'"{version}"'
                        if (self.headers.get("If-None-Match") or "").strip() == etag:
                            self.send_response(304)
                            self.send_header("ETag", etag)
                            self.send_header("Content-Length", "0")
                            self.end_headers()
                            server_obj._emit(f"快照无变化，已通知 {client} 直接增量同步")
                            return
                        payload = build_snapshot(conn, include_images=True)
                    finally:
                        conn.close()
                    self._json(200, payload, gzip_ok=True, extra={"ETag": etag})
                    server_obj._emit(
                        f"快照已发送给 {client}：网点 {len(payload.get('offices') or [])} / "
                        f"跑戳 {len(payload.get('postmarks') or [])} / 戳图 {len(payload.get('images') or [])}")
                    return
                if path.startswith("/api/image/"):
                    if not self._require_auth():
                        return
                    uid = path[len("/api/image/"):]
                    if not uid or len(uid) > 80 or not all(c.isalnum() or c in "-_" for c in uid):
                        self._error(400, "图片 ID 无效")
                        return
                    image = fetch_image(server_obj.db_path, uid)
                    if not image:
                        self._error(404, "图片不存在")
                        return
                    self._send(200, image["data"], content_type="application/octet-stream", extra={
                        "X-Sha256": image["sha256"] or "",
                        "X-Office-Uid": image["office_uid"] or "",
                        "X-Updated-At": image["updated_at"] or "",
                    })
                    return
                self._error(404, "未知接口")
            except Exception as exc:  # noqa: BLE001
                self._error(500, f"服务器错误：{exc}")

        # ---------------------------------------------------- POST
        def do_POST(self):  # noqa: N802
            try:
                path = urlparse(self.path).path
                if path == "/api/handshake":
                    raw = self._read_body(MAX_HANDSHAKE_BODY)
                    if raw is None:
                        return
                    try:
                        payload = json.loads(raw.decode("utf-8") or "{}")
                    except Exception:
                        self._error(400, "JSON 格式错误")
                        return
                    status, reply = server_obj.handshake(
                        str(payload.get("pin") or ""), str(payload.get("device_id") or ""),
                        str(payload.get("device_name") or ""), self._client_ip(),
                        trust_secret=str(payload.get("trust_secret") or ""),
                    )
                    extra = {}
                    if status == 429:
                        extra["Retry-After"] = str(reply.get("retry_after", 60))
                    self._json(status, reply, extra=extra)
                    return
                if path == "/api/apply":
                    token = self._require_auth()
                    if not token:
                        return
                    raw = self._read_body(MAX_APPLY_BODY)
                    if raw is None:
                        return
                    if not server_obj.verify_signature(token, raw, self.headers.get("X-Sign") or ""):
                        self._error(401, "请求签名校验失败")
                        return
                    try:
                        payload = json.loads(raw.decode("utf-8"))
                    except Exception:
                        self._error(400, "JSON 格式错误")
                        return
                    try:
                        stats = apply_payload(server_obj.db_path, payload)
                    except ValueError as exc:
                        self._error(400, str(exc))
                        return
                    images_stats = stats.get("images") or {}
                    server_obj._emit(f"收到 {self._client_ip()} 的同步数据："
                                     f"网点 +{stats['offices']['added']}/~{stats['offices']['updated']}，"
                                     f"跑戳 +{stats['postmarks']['added']}/~{stats['postmarks']['updated']}，"
                                     f"戳图 +{images_stats.get('added', 0)}")
                    self._json(200, {"ok": True, "stats": stats})
                    return
                if path == "/api/image":
                    token = self._require_auth()
                    if not token:
                        return
                    raw = self._read_body(MAX_IMAGE_BODY)
                    if raw is None:
                        return
                    if not server_obj.verify_signature(token, raw, self.headers.get("X-Sign") or ""):
                        self._error(401, "请求签名校验失败")
                        return
                    uid = self.headers.get("X-Image-Uid") or ""
                    office_uid = self.headers.get("X-Office-Uid") or ""
                    expected = (self.headers.get("X-Sha256") or "").lower()
                    if not uid or len(uid) > 80 or not all(c.isalnum() or c in "-_" for c in uid):
                        self._error(400, "图片 ID 无效")
                        return
                    actual = hashlib.sha256(raw).hexdigest()
                    if expected and not hmac.compare_digest(expected, actual):
                        self._error(400, "图片校验失败")
                        return
                    try:
                        from urllib.parse import unquote
                        image_name = unquote(self.headers.get("X-Image-Name") or "")
                        result = store_image(server_obj.db_path, uid, office_uid, raw,
                                             self.headers.get("X-Updated-At") or "", image_name)
                    except LookupError:
                        self._error(404, "关联网点不存在")
                        return
                    server_obj._emit(f"收到图片 {uid[:8]}…（{result}）")
                    self._json(200, {"ok": True, "result": result})
                    return
                self._error(404, "未知接口")
            except Exception as exc:  # noqa: BLE001
                self._error(500, f"服务器错误：{exc}")

        def do_HEAD(self):  # noqa: N802
            self.do_GET()

    return Handler


def local_ipv4_addresses() -> list[str]:
    addresses: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip not in addresses:
                addresses.append(ip)
    except Exception:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("223.5.5.5", 80))
            ip = probe.getsockname()[0]
            if ip not in addresses:
                addresses.insert(0, ip)
        finally:
            probe.close()
    except Exception:
        pass
    result = []
    for ip in addresses:
        try:
            addr = ipaddress.ip_address(ip)
            if addr.is_loopback or addr.is_link_local:
                continue
            result.append(ip)
        except ValueError:
            continue
    return result or ["127.0.0.1"]


def discover(timeout: float = 1.5, port: int = DISCOVERY_PORT) -> list[dict]:
    """UDP 广播发现局域网内的集邮册服务（给客户端/测试用）。"""
    found: dict[str, dict] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.3)
        targets = ["255.255.255.255"]
        try:
            ip = socket.gethostbyname(socket.gethostname())
            parts = ip.split(".")
            if len(parts) == 4:
                targets.append(".".join(parts[:3] + ["255"]))
        except Exception:
            pass
        for target in targets:
            try:
                sock.sendto(DISCOVERY_MAGIC, (target, port))
            except OSError:
                pass
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            try:
                info = json.loads(data.decode("utf-8"))
            except Exception:
                continue
            if info.get("app") != "StampAlbum":
                continue
            info["host"] = addr[0]
            found[f"{addr[0]}:{info.get('port')}"] = info
    finally:
        sock.close()
    return list(found.values())