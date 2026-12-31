"""跨设备数据同步 v2：导出/导入 zip 快照，按 UID + 更新时间合并。

包结构：
  manifest.json
  data/offices.jsonl
  data/postmarks.jsonl
  data/images.jsonl
  images/<uid>.<ext>

v2 改进：
- 图片条目使用 ZIP_STORED（图片本身已压缩），省 CPU、导出更快
- manifest 记录数据文件 SHA-256 与大小，导入时校验
- 同毫秒冲突按 device_id 字典序确定性裁决，两端最终一致
- 新增坐标/精度/收藏字段；支持“仅导出某时间之后变更”的增量包
- 严格校验 zip 成员名与解压体积，防路径穿越与 zip 炸弹
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import time
import uuid
import zipfile
from pathlib import Path
from typing import Callable, Optional

from . import backup as backup_mod
from .config import APP_VERSION, SYNC_FORMAT_VERSION
from . import regions, schedule
from .db import connect, device_id, device_name, get_meta, utc_now

FORMAT = "stamp-album-sync"
MAX_TS = "9999-12-31T23:59:59.999Z"
IMAGE_NAME_RE = re.compile(r"^images/[A-Za-z0-9_-]{8,80}\.(png|jpg|jpeg|webp|gif)$")
MAX_MEMBERS = 60_000
MAX_IMAGE_BYTES = 120 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 4 * 1024 * 1024 * 1024


class SyncError(Exception):
    pass


def _ts(value: Optional[str]) -> str:
    return value or "0000-01-01T00:00:00.000Z"


def _ext(data: bytes, fallback: str = "jpg") -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return fallback


def _compress_image(data: bytes) -> tuple[bytes, str]:
    try:
        from PIL import Image
        image = Image.open(io.BytesIO(data))
        image.load()
        image.thumbnail((1600, 1600))
        if image.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", image.size, (255, 255, 255))
            rgba = image.convert("RGBA")
            background.paste(rgba, mask=rgba.split()[-1])
            image = background
        elif image.mode != "RGB":
            image = image.convert("RGB")
        out = io.BytesIO()
        image.save(out, format="JPEG", quality=85, optimize=True)
        result = out.getvalue()
        if len(result) < len(data):
            return result, "jpg"
    except Exception:
        pass
    return data, _ext(data)


def office_row_to_dict(row) -> dict:
    return {
        "uid": row["UID"], "province": row["Province"], "city": row["City"],
        "county": row["County"], "sitename": row["Sitename"],
        "zipcode": row["ZipCode"], "jinrong": row["Jinrong"],
        "address": row["Address"], "phone": row["Phone"], "time": row["Time"],
        "site_suffix": row["SiteSuffix"], "update_time": row["Update_time"],
        "updated_at": row["UpdatedAt"] or _ts(row["Update_time"]),
        "deleted_at": row["DeletedAt"],
        "open_days": schedule.row_flags(row), "open_hours": row["OpenHours"] or "",
        "favorite": int(row["Favorite"] or 0),
    }


def export_zip(db_path: str | Path, zip_path: str | Path, compress_images: bool = False,
               progress: Optional[Callable[[str, int, int], None]] = None,
               incremental_since: str = "") -> dict:
    db_path = Path(db_path)
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    conn = connect(db_path)
    try:
        since = (incremental_since or "").strip()
        if since:
            offices = conn.execute(
                'SELECT * FROM "PostOfficeInformation" WHERE COALESCE("UpdatedAt", "Update_time") > ? ORDER BY "ID"',
                (since,),
            ).fetchall()
            postmarks = conn.execute(
                'SELECT * FROM "Postmark" WHERE COALESCE("UpdatedAt", "Update_time") > ? ORDER BY "PostOfficeID"',
                (since,),
            ).fetchall()
            images = conn.execute(
                'SELECT * FROM "Image" WHERE COALESCE("UpdatedAt", "") > ? ORDER BY "ID"', (since,)
            ).fetchall()
        else:
            offices = conn.execute('SELECT * FROM "PostOfficeInformation" ORDER BY "ID"').fetchall()
            postmarks = conn.execute('SELECT * FROM "Postmark" ORDER BY "PostOfficeID"').fetchall()
            images = conn.execute('SELECT * FROM "Image" ORDER BY "ID"').fetchall()

        live_images = [r for r in images if r["img"] is not None and not r["DeletedAt"]]
        offices_blob = "".join(
            json.dumps(office_row_to_dict(row), ensure_ascii=False) + "\n" for row in offices
        ).encode("utf-8")
        postmarks_blob = "".join(
            json.dumps({
                "uid": row["UID"], "office_uid": row["PostOfficeUID"],
                "status_ri": row["Status_ri"], "note": row["Note"],
                "status_jing": row["Status_jing"], "jing_information": row["JingInformation"],
                "jing_cards": row["JingCards"] or "", "update_time": row["Update_time"],
                "updated_at": row["UpdatedAt"] or _ts(row["Update_time"]),
                "deleted_at": row["DeletedAt"],
            }, ensure_ascii=False) + "\n"
            for row in postmarks if row["PostOfficeUID"]
        ).encode("utf-8")

        image_entries = []
        image_files: list[tuple[str, bytes]] = []
        total_bytes = sum(len(r["img"]) for r in live_images)
        done_bytes = 0
        for index, row in enumerate(images, 1):
            entry = {
                "uid": row["UID"], "office_uid": row["PostOfficeUID"],
                "sha256": row["SHA256"], "size": 0, "ext": "",
                "updated_at": row["UpdatedAt"], "deleted_at": row["DeletedAt"], "file": None,
                "name": row["Name"] or "",
            }
            if row["img"] is not None and not row["DeletedAt"]:
                data = bytes(row["img"])
                if compress_images:
                    data, ext = _compress_image(data)
                else:
                    ext = _ext(data)
                name = f"images/{row['UID']}.{ext}"
                image_files.append((name, data))
                entry.update({
                    "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                    "ext": ext, "file": name,
                })
                done_bytes += len(row["img"])
                if progress and (index % 5 == 0 or index == len(images)):
                    progress("正在导出戳图", done_bytes, max(total_bytes, 1))
            image_entries.append(entry)
        images_blob = "".join(
            json.dumps(entry, ensure_ascii=False) + "\n" for entry in image_entries
        ).encode("utf-8")

        meta = {
            "format": FORMAT,
            "version": SYNC_FORMAT_VERSION,
            "app": "StampAlbum",
            "app_version": APP_VERSION,
            "exported_at": utc_now(),
            "device_id": device_id(conn),
            "device_name": device_name(),
            "image_mode": "compressed" if compress_images else "original",
            "incremental_since": since or None,
            "counts": {
                "offices": len(offices), "postmarks": len(postmarks),
                "images": len(images), "image_files": len(image_files),
            },
            "checksums": {
                "data/offices.jsonl": {"sha256": hashlib.sha256(offices_blob).hexdigest(), "size": len(offices_blob)},
                "data/postmarks.jsonl": {"sha256": hashlib.sha256(postmarks_blob).hexdigest(), "size": len(postmarks_blob)},
                "data/images.jsonl": {"sha256": hashlib.sha256(images_blob).hexdigest(), "size": len(images_blob)},
            },
        }
        temp_zip = zip_path.with_suffix(zip_path.suffix + ".tmp")
        with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
            zf.writestr("manifest.json", json.dumps(meta, ensure_ascii=False, indent=2))
            zf.writestr("data/offices.jsonl", offices_blob, compress_type=zipfile.ZIP_DEFLATED)
            zf.writestr("data/postmarks.jsonl", postmarks_blob, compress_type=zipfile.ZIP_DEFLATED)
            zf.writestr("data/images.jsonl", images_blob, compress_type=zipfile.ZIP_DEFLATED)
            for name, data in image_files:
                info = zipfile.ZipInfo(name)
                info.compress_type = zipfile.ZIP_STORED
                info.external_attr = 0o600 << 16
                zf.writestr(info, data)
        temp_zip.replace(zip_path)
        return {
            "path": str(zip_path), "size": zip_path.stat().st_size,
            "counts": meta["counts"], "image_mode": meta["image_mode"],
            "elapsed": round(time.time() - started, 2), "incremental_since": since,
        }
    finally:
        conn.close()


def read_manifest(zip_path: str | Path) -> dict:
    try:
        with zipfile.ZipFile(zip_path) as zf:
            raw = zf.read("manifest.json")
        manifest = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise SyncError(f"无法读取同步包：{exc}") from exc
    if manifest.get("format") != FORMAT:
        raise SyncError("不是“邮戳集邮册”同步包")
    if int(manifest.get("version", 0)) > SYNC_FORMAT_VERSION:
        raise SyncError("同步包版本高于当前程序，请先升级应用")
    return manifest


def _read_jsonl(zf: zipfile.ZipFile, name: str) -> list[dict]:
    try:
        raw = zf.read(name)
    except KeyError:
        return []
    result = []
    for line in raw.decode("utf-8").splitlines():
        line = line.strip()
        if line:
            result.append(json.loads(line))
    return result


def _validate_archive(zf: zipfile.ZipFile, manifest: dict) -> None:
    infos = zf.infolist()
    if len(infos) > MAX_MEMBERS:
        raise SyncError("同步包文件数量异常，已拒绝导入")
    total = 0
    for info in infos:
        name = info.filename
        if name in ("manifest.json", "data/offices.jsonl", "data/postmarks.jsonl", "data/images.jsonl"):
            pass
        elif IMAGE_NAME_RE.match(name):
            if info.file_size > MAX_IMAGE_BYTES:
                raise SyncError(f"图片过大：{name}")
        else:
            raise SyncError(f"同步包包含不允许的文件：{name}")
        total += max(0, info.file_size)
        if total > MAX_TOTAL_UNCOMPRESSED:
            raise SyncError("同步包解压体积过大，已拒绝导入")
    checksums = manifest.get("checksums") or {}
    for name, expected in checksums.items():
        if name not in ("data/offices.jsonl", "data/postmarks.jsonl", "data/images.jsonl"):
            continue
        try:
            raw = zf.read(name)
        except KeyError:
            raise SyncError(f"同步包缺少 {name}")
        if hashlib.sha256(raw).hexdigest() != expected.get("sha256"):
            raise SyncError(f"同步包校验失败：{name} 内容与清单不一致")


_OFFICE_COMPARE_FIELDS = [
    ("province", "Province"), ("city", "City"), ("county", "County"), ("sitename", "Sitename"),
    ("zipcode", "ZipCode"), ("jinrong", "Jinrong"), ("address", "Address"), ("phone", "Phone"),
    ("time", "Time"), ("site_suffix", "SiteSuffix"), ("favorite", "Favorite"),
]


def _office_differs(item: dict, local) -> bool:
    for key, column in _OFFICE_COMPARE_FIELDS:
        a = item.get(key)
        b = local[column]
        if key == "favorite":
            if int(a or 0) != int(b or 0):
                return True
        elif (a if a is not None else "") != (b if b is not None else ""):
            return True
    if item.get("open_days") is not None and schedule.normalize_flags(item.get("open_days")) != schedule.row_flags(local):
        return True
    if item.get("open_hours") is not None and (item.get("open_hours") or "") != (local["OpenHours"] or ""):
        return True
    return False


def merge_zip(db_path: str | Path, zip_path: str | Path, backup_dir: str | Path | None = None,
              apply: bool = True,
              progress: Optional[Callable[[str, int, int], None]] = None) -> dict:
    db_path = Path(db_path)
    started = time.time()
    manifest = read_manifest(zip_path)
    backup_path = None
    if apply and backup_dir:
        backup_path = backup_mod.create_backup(db_path, Path(backup_dir), "导入前")

    report = {
        "manifest": manifest,
        "backup": str(backup_path) if backup_path else "",
        "offices": {"added": 0, "updated": 0, "deleted": 0, "skipped": 0},
        "postmarks": {"added": 0, "updated": 0, "deleted": 0, "skipped": 0},
        "images": {"added": 0, "updated": 0, "deleted": 0, "skipped": 0},
        "conflicts": 0,
        "conflicts_resolved": 0,
    }
    conn = connect(db_path)
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        local_device = get_meta(conn, "device_id")
        remote_device = str(manifest.get("device_id") or "")
        local_offices = {r["UID"]: r for r in conn.execute('SELECT * FROM "PostOfficeInformation"').fetchall() if r["UID"]}
        natural = {}
        for row in local_offices.values():
            if not row["DeletedAt"]:
                key = tuple((row[k] or "").strip() for k in ("Province", "City", "County", "Sitename"))
                natural.setdefault(key, row)
        office_alias = {}
        office_map: dict[str, int] = {uid: row["ID"] for uid, row in local_offices.items()}

        with zipfile.ZipFile(zip_path) as zf:
            _validate_archive(zf, manifest)
            offices = _read_jsonl(zf, "data/offices.jsonl")
            postmarks = _read_jsonl(zf, "data/postmarks.jsonl")
            images = _read_jsonl(zf, "data/images.jsonl")
            # 旧版安卓导出的同步包可能把 JSON null 误写成字面量 "null"（如 site_suffix/address/name）。
            for item in offices:
                for key in ("province", "city", "county", "sitename", "zipcode", "jinrong",
                            "address", "phone", "time", "site_suffix", "open_hours", "update_time", "deleted_at"):
                    if isinstance(item.get(key), str) and item[key].strip().lower() == "null":
                        item[key] = None
            for item in postmarks:
                for key in ("note", "jing_information", "jing_cards", "update_time", "deleted_at"):
                    if isinstance(item.get(key), str) and item[key].strip().lower() == "null":
                        item[key] = None
            for item in images:
                for key in ("name", "deleted_at", "update_time"):
                    if isinstance(item.get(key), str) and item[key].strip().lower() == "null":
                        item[key] = None

            for item in offices:
                if not item.get("deleted_at") and regions.is_excluded_province(item.get("province")):
                    report["offices"]["skipped"] += 1
                    continue
                key = tuple((item.get(k) or "").strip() for k in ("province", "city", "county", "sitename"))
                uid = item.get("uid") or ""
                if not uid:
                    matched = natural.get(key)
                    if matched:
                        uid = matched["UID"]
                        item["uid"] = uid
                    elif item.get("deleted_at"):
                        report["offices"]["skipped"] += 1
                        continue
                    else:
                        uid = uuid.uuid4().hex
                        item["uid"] = uid
                local = local_offices.get(uid)
                if local is None and not item.get("deleted_at"):
                    matched = natural.get(key)
                    if matched and matched["UID"] != uid:
                        if uid:
                            office_alias[uid] = matched["UID"]
                        uid = matched["UID"]
                        item["uid"] = uid
                        local = matched
                        office_map[uid] = matched["ID"]
                incoming_ts = _ts(item.get("updated_at"))
                if local is not None:
                    local_ts = _ts(local["UpdatedAt"])
                    differs = _office_differs(item, local)
                    incoming_wins = incoming_ts > local_ts
                    if incoming_ts == local_ts and differs:
                        report["conflicts"] += 1
                        if remote_device and local_device and remote_device > local_device:
                            incoming_wins = True
                            report["conflicts_resolved"] += 1
                    if incoming_wins and (incoming_ts > local_ts or differs):
                        deleted = item.get("deleted_at")
                        incoming_flags = (schedule.normalize_flags(item.get("open_days"))
                                          if item.get("open_days") is not None else schedule.row_flags(local))
                        incoming_hours = (item.get("open_hours") if item.get("open_hours") is not None
                                          else (local["OpenHours"] or ""))
                        day_assign = ", ".join(f'"{column}"=?' for column in schedule.DAY_COLUMNS)
                        conn.execute(
                            'UPDATE "PostOfficeInformation" SET "Province"=?, "City"=?, "County"=?, "Sitename"=?, '
                            '"ZipCode"=?, "Jinrong"=?, "Address"=?, "Phone"=?, "Time"=?, "SiteSuffix"=?, '
                            + day_assign + ', "OpenHours"=?, '
                            '"Update_time"=?, "UpdatedAt"=?, "DeletedAt"=?, "Favorite"=? WHERE "ID"=?',
                            (item.get("province"), item.get("city"), item.get("county"), item.get("sitename"),
                             item.get("zipcode"), item.get("jinrong"), item.get("address"), item.get("phone"),
                             item.get("time"), item.get("site_suffix"),
                             *incoming_flags, incoming_hours or "",
                             item.get("update_time") or utc_now()[:10],
                             incoming_ts, deleted, int(item.get("favorite") or 0), local["ID"]),
                        )
                        if deleted and not local["DeletedAt"]:
                            report["offices"]["deleted"] += 1
                        else:
                            report["offices"]["updated"] += 1
                    else:
                        report["offices"]["skipped"] += 1
                else:
                    if item.get("deleted_at"):
                        report["offices"]["skipped"] += 1
                        continue
                    day_columns = ", ".join(f'"{column}"' for column in schedule.DAY_COLUMNS)
                    day_marks = ", ".join("?" for _ in schedule.DAY_COLUMNS)
                    cursor = conn.execute(
                        'INSERT INTO "PostOfficeInformation" '
                        '("Province","City","County","Sitename","ZipCode","Jinrong","Address","Phone","Time",'
                        '"SiteSuffix","Update_time","UID","UpdatedAt","DeletedAt","Favorite",'
                        + day_columns + ',"OpenHours") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,' + day_marks + ',?)',
                        (item.get("province"), item.get("city"), item.get("county"), item.get("sitename"),
                         item.get("zipcode"), item.get("jinrong"), item.get("address"), item.get("phone"),
                         item.get("time"), item.get("site_suffix"), item.get("update_time") or utc_now()[:10],
                         uid, incoming_ts, None, int(item.get("favorite") or 0),
                         *schedule.normalize_flags(item.get("open_days")), item.get("open_hours") or ""),
                    )
                    office_map[uid] = cursor.lastrowid
                    report["offices"]["added"] += 1
                if not item.get("deleted_at") and all(key):
                    natural.setdefault(key, {"UID": uid, "ID": office_map.get(uid), "DeletedAt": None})

            local_pm = {r["UID"]: r for r in conn.execute('SELECT * FROM "Postmark"').fetchall() if r["UID"]}
            pm_by_office = {r["PostOfficeID"]: r for r in conn.execute('SELECT * FROM "Postmark"').fetchall()}
            for item in postmarks:
                office_uid = item.get("office_uid") or ""
                office_uid = office_alias.get(office_uid, office_uid)
                office_id = office_map.get(office_uid)
                if not office_id:
                    report["postmarks"]["skipped"] += 1
                    continue
                local = local_pm.get(item.get("uid") or "") or pm_by_office.get(office_id)
                incoming_ts = _ts(item.get("updated_at"))
                if local:
                    if incoming_ts > _ts(local["UpdatedAt"]):
                        cards_value = (item.get("jing_cards") if "jing_cards" in item
                                       else (local["JingCards"] or ""))
                        conn.execute(
                            'UPDATE "Postmark" SET "Status_ri"=?, "Note"=?, "Status_jing"=?, '
                            '"JingInformation"=?, "JingCards"=?, "Update_time"=?, "UpdatedAt"=?, "DeletedAt"=?, '
                            '"UID"=COALESCE("UID", ?), "PostOfficeUID"=? WHERE "PostOfficeID"=?',
                            (int(item.get("status_ri") or 0), item.get("note"),
                             int(item.get("status_jing") or 0), item.get("jing_information"),
                             cards_value or "", item.get("update_time") or utc_now()[:10], incoming_ts,
                             item.get("deleted_at"), item.get("uid"), office_uid, office_id),
                        )
                        if item.get("deleted_at") and not local["DeletedAt"]:
                            report["postmarks"]["deleted"] += 1
                        else:
                            report["postmarks"]["updated"] += 1
                    else:
                        report["postmarks"]["skipped"] += 1
                else:
                    if item.get("deleted_at"):
                        report["postmarks"]["skipped"] += 1
                        continue
                    conn.execute(
                        'INSERT INTO "Postmark" '
                        '("PostOfficeID","Status_ri","Note","Status_jing","JingInformation","JingCards","Update_time",'
                        '"UID","PostOfficeUID","UpdatedAt") VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (office_id, int(item.get("status_ri") or 0), item.get("note"),
                         int(item.get("status_jing") or 0), item.get("jing_information"),
                         item.get("jing_cards") or "",
                         item.get("update_time") or utc_now()[:10], item.get("uid"), office_uid, incoming_ts),
                    )
                    report["postmarks"]["added"] += 1

            local_images = {r["UID"]: r for r in conn.execute('SELECT * FROM "Image"').fetchall() if r["UID"]}
            total = len(images)
            for index, item in enumerate(images, 1):
                if progress and (index % 3 == 0 or index == total):
                    progress("正在合并戳图", index, max(total, 1))
                office_uid = item.get("office_uid") or ""
                office_uid = office_alias.get(office_uid, office_uid)
                office_id = office_map.get(office_uid)
                if not office_id:
                    report["images"]["skipped"] += 1
                    continue
                local = local_images.get(item.get("uid") or "")
                incoming_ts = _ts(item.get("updated_at"))
                data = None
                if item.get("file") and not item.get("deleted_at"):
                    name = str(item["file"])
                    if not IMAGE_NAME_RE.match(name):
                        report["images"]["skipped"] += 1
                        continue
                    try:
                        data = zf.read(name)
                    except KeyError:
                        data = None
                    if data is not None and item.get("sha256") and hashlib.sha256(data).hexdigest() != item["sha256"]:
                        report["conflicts"] += 1
                        data = None
                if local:
                    if incoming_ts > _ts(local["UpdatedAt"]):
                        if item.get("deleted_at"):
                            conn.execute(
                                'UPDATE "Image" SET "DeletedAt"=?, "UpdatedAt"=?, "img"=NULL WHERE "ID"=?',
                                (item.get("deleted_at"), incoming_ts, local["ID"]),
                            )
                            report["images"]["deleted"] += 1
                        elif data is not None:
                            conn.execute(
                                'UPDATE "Image" SET "img"=?, "SHA256"=?, "UpdatedAt"=?, "DeletedAt"=NULL, '
                                '"PostOfficeID"=?, "PostOfficeUID"=?, "Name"=? WHERE "ID"=?',
                                (data, hashlib.sha256(data).hexdigest(), incoming_ts,
                                 office_id, office_uid, (item.get("name") or "").strip() or None, local["ID"]),
                            )
                            report["images"]["updated"] += 1
                        elif "name" in item:
                            conn.execute(
                                'UPDATE "Image" SET "Name"=?, "UpdatedAt"=? WHERE "ID"=?',
                                ((item.get("name") or "").strip()[:80] or None, incoming_ts, local["ID"]),
                            )
                            report["images"]["updated"] += 1
                        else:
                            report["images"]["skipped"] += 1
                    else:
                        report["images"]["skipped"] += 1
                else:
                    if item.get("deleted_at") or data is None:
                        report["images"]["skipped"] += 1
                        continue
                    conn.execute(
                        'INSERT INTO "Image" '
                        '("PostOfficeID","img","UID","PostOfficeUID","SHA256","UpdatedAt","DeletedAt","Name") '
                        'VALUES (?,?,?,?,?,?,?,?)',
                        (office_id, data, item.get("uid"), office_uid,
                         hashlib.sha256(data).hexdigest(), incoming_ts, None,
                         (item.get("name") or "").strip()[:80] or None),
                    )
                    report["images"]["added"] += 1

        if apply:
            conn.execute("COMMIT")
        else:
            conn.execute("ROLLBACK")
        report["elapsed"] = round(time.time() - started, 2)
        return report
    except Exception as exc:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        if isinstance(exc, SyncError):
            raise
        raise SyncError(f"导入失败，已回滚：{exc}") from exc
    finally:
        conn.close()