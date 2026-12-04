"""跨设备数据同步：导出/导入 zip 快照，按 UID + 更新时间合并。

包结构：
  manifest.json
  data/offices.jsonl
  data/postmarks.jsonl
  data/images.jsonl
  images/<uid>.<ext>
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .config import APP_VERSION, SYNC_FORMAT_VERSION
from .db import connect, device_id, device_name, sha256_bytes, utc_now

FORMAT = "stamp-album-sync"
MAX_TS = "9999-12-31T23:59:59.999Z"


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


def _backup(db_path: Path, backup_dir: Optional[Path]) -> Optional[Path]:
    if not backup_dir:
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"Post_导入前_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target


def export_zip(db_path: str | Path, zip_path: str | Path, compress_images: bool = False,
               progress: Optional[Callable[[str, int, int], None]] = None) -> dict:
    db_path = Path(db_path)
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        offices = conn.execute('SELECT * FROM "PostOfficeInformation" ORDER BY "ID"').fetchall()
        postmarks = conn.execute('SELECT * FROM "Postmark" ORDER BY "PostOfficeID"').fetchall()
        images = conn.execute('SELECT * FROM "Image" ORDER BY "ID"').fetchall()
        live_images = [r for r in images if r["img"] is not None and not r["DeletedAt"]]
        meta = {
            "format": FORMAT,
            "version": SYNC_FORMAT_VERSION,
            "app": "StampAlbum",
            "app_version": APP_VERSION,
            "exported_at": utc_now(),
            "device_id": device_id(conn),
            "device_name": device_name(),
            "image_mode": "compressed" if compress_images else "original",
            "counts": {
                "offices": len(offices), "postmarks": len(postmarks),
                "images": len(images), "image_files": len(live_images),
            },
        }
        total_bytes = sum(len(r["img"]) for r in live_images)
        done_bytes = 0
        temp_zip = zip_path.with_suffix(zip_path.suffix + ".tmp")
        with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.writestr("manifest.json", json.dumps(meta, ensure_ascii=False, indent=2))
            with zf.open("data/offices.jsonl", "w") as fh:
                for row in offices:
                    fh.write((json.dumps({
                        "uid": row["UID"], "province": row["Province"], "city": row["City"],
                        "county": row["County"], "sitename": row["Sitename"],
                        "zipcode": row["ZipCode"], "jinrong": row["Jinrong"],
                        "address": row["Address"], "phone": row["Phone"], "time": row["Time"],
                        "site_suffix": row["SiteSuffix"], "update_time": row["Update_time"],
                        "updated_at": row["UpdatedAt"] or _ts(row["Update_time"]),
                        "deleted_at": row["DeletedAt"],
                    }, ensure_ascii=False) + "\n").encode("utf-8"))
            with zf.open("data/postmarks.jsonl", "w") as fh:
                for row in postmarks:
                    if not row["PostOfficeUID"]:
                        continue
                    fh.write((json.dumps({
                        "uid": row["UID"], "office_uid": row["PostOfficeUID"],
                        "status_ri": row["Status_ri"], "note": row["Note"],
                        "status_jing": row["Status_jing"], "jing_information": row["JingInformation"],
                        "update_time": row["Update_time"],
                        "updated_at": row["UpdatedAt"] or _ts(row["Update_time"]),
                        "deleted_at": row["DeletedAt"],
                    }, ensure_ascii=False) + "\n").encode("utf-8"))
            image_entries = []
            for index, row in enumerate(images, 1):
                entry = {
                    "uid": row["UID"], "office_uid": row["PostOfficeUID"],
                    "sha256": row["SHA256"], "size": 0, "ext": "",
                    "updated_at": row["UpdatedAt"], "deleted_at": row["DeletedAt"], "file": None,
                }
                if row["img"] is not None and not row["DeletedAt"]:
                    data = bytes(row["img"])
                    if compress_images:
                        data, ext = _compress_image(data)
                    else:
                        ext = _ext(data)
                    name = f"images/{row['UID']}.{ext}"
                    zf.writestr(name, data)
                    entry.update({
                        "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                        "ext": ext, "file": name,
                    })
                    done_bytes += len(row["img"])
                    if progress and (index % 5 == 0 or index == len(images)):
                        progress("正在导出戳图", done_bytes, max(total_bytes, 1))
                image_entries.append(entry)
            zf.writestr(
                "data/images.jsonl",
                "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in image_entries).encode("utf-8"),
            )
        temp_zip.replace(zip_path)
        return {
            "path": str(zip_path), "size": zip_path.stat().st_size,
            "counts": meta["counts"], "image_mode": meta["image_mode"],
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


def merge_zip(db_path: str | Path, zip_path: str | Path, backup_dir: str | Path | None = None,
              apply: bool = True,
              progress: Optional[Callable[[str, int, int], None]] = None) -> dict:
    db_path = Path(db_path)
    manifest = read_manifest(zip_path)
    backup_path = None
    if apply:
        backup_path = _backup(db_path, Path(backup_dir) if backup_dir else None)

    report = {
        "manifest": manifest,
        "backup": str(backup_path) if backup_path else "",
        "offices": {"added": 0, "updated": 0, "deleted": 0, "skipped": 0},
        "postmarks": {"added": 0, "updated": 0, "deleted": 0, "skipped": 0},
        "images": {"added": 0, "updated": 0, "deleted": 0, "skipped": 0},
        "conflicts": 0,
    }
    conn = connect(db_path)
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        local_offices = {r["UID"]: r for r in conn.execute('SELECT * FROM "PostOfficeInformation"').fetchall() if r["UID"]}
        natural = {}
        for row in local_offices.values():
            if not row["DeletedAt"]:
                natural[(row["Province"], row["City"], row["County"], row["Sitename"])] = row
        office_map: dict[str, int] = {uid: row["ID"] for uid, row in local_offices.items()}

        with zipfile.ZipFile(zip_path) as zf:
            offices = _read_jsonl(zf, "data/offices.jsonl")
            postmarks = _read_jsonl(zf, "data/postmarks.jsonl")
            images = _read_jsonl(zf, "data/images.jsonl")

            for item in offices:
                uid = item.get("uid") or ""
                if not uid:
                    key = (item.get("province"), item.get("city"), item.get("county"), item.get("sitename"))
                    matched = natural.get(key)
                    if matched:
                        uid = matched["UID"]
                        item["uid"] = uid
                    elif item.get("deleted_at"):
                        report["offices"]["skipped"] += 1
                        continue
                    else:
                        uid = __import__("uuid").uuid4().hex
                        item["uid"] = uid
                local = local_offices.get(uid)
                incoming_ts = _ts(item.get("updated_at"))
                if local is not None:
                    local_ts = _ts(local["UpdatedAt"])
                    if incoming_ts > local_ts:
                        deleted = item.get("deleted_at")
                        conn.execute(
                            'UPDATE "PostOfficeInformation" SET "Province"=?, "City"=?, "County"=?, "Sitename"=?, '
                            '"ZipCode"=?, "Jinrong"=?, "Address"=?, "Phone"=?, "Time"=?, "SiteSuffix"=?, '
                            '"Update_time"=?, "UpdatedAt"=?, "DeletedAt"=? WHERE "ID"=?',
                            (item.get("province"), item.get("city"), item.get("county"), item.get("sitename"),
                             item.get("zipcode"), item.get("jinrong"), item.get("address"), item.get("phone"),
                             item.get("time"), item.get("site_suffix"), item.get("update_time") or utc_now()[:10],
                             incoming_ts, deleted, local["ID"]),
                        )
                        if deleted and not local["DeletedAt"]:
                            report["offices"]["deleted"] += 1
                        else:
                            report["offices"]["updated"] += 1
                    elif incoming_ts == local_ts and any(
                            (item.get(k) or "") != (local[v] or "") for k, v in (
                                ("province", "Province"), ("city", "City"), ("county", "County"),
                                ("sitename", "Sitename"), ("zipcode", "ZipCode"), ("address", "Address"),
                                ("phone", "Phone"), ("time", "Time"))
                    ):
                        report["conflicts"] += 1
                        report["offices"]["skipped"] += 1
                    else:
                        report["offices"]["skipped"] += 1
                else:
                    if item.get("deleted_at"):
                        report["offices"]["skipped"] += 1
                        continue
                    cursor = conn.execute(
                        'INSERT INTO "PostOfficeInformation" '
                        '("Province","City","County","Sitename","ZipCode","Jinrong","Address","Phone","Time",'
                        '"SiteSuffix","Update_time","UID","UpdatedAt","DeletedAt") '
                        'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (item.get("province"), item.get("city"), item.get("county"), item.get("sitename"),
                         item.get("zipcode"), item.get("jinrong"), item.get("address"), item.get("phone"),
                         item.get("time"), item.get("site_suffix"), item.get("update_time") or utc_now()[:10],
                         uid, incoming_ts, None),
                    )
                    office_map[uid] = cursor.lastrowid
                    report["offices"]["added"] += 1

            local_pm = {r["UID"]: r for r in conn.execute('SELECT * FROM "Postmark"').fetchall() if r["UID"]}
            pm_by_office = {r["PostOfficeID"]: r for r in conn.execute('SELECT * FROM "Postmark"').fetchall()}
            for item in postmarks:
                office_uid = item.get("office_uid") or ""
                office_id = office_map.get(office_uid)
                if not office_id:
                    report["postmarks"]["skipped"] += 1
                    continue
                local = local_pm.get(item.get("uid") or "") or pm_by_office.get(office_id)
                incoming_ts = _ts(item.get("updated_at"))
                if local:
                    if incoming_ts > _ts(local["UpdatedAt"]):
                        conn.execute(
                            'UPDATE "Postmark" SET "Status_ri"=?, "Note"=?, "Status_jing"=?, '
                            '"JingInformation"=?, "Update_time"=?, "UpdatedAt"=?, "DeletedAt"=?, '
                            '"UID"=COALESCE("UID", ?), "PostOfficeUID"=? WHERE "PostOfficeID"=?',
                            (int(item.get("status_ri") or 0), item.get("note"),
                             int(item.get("status_jing") or 0), item.get("jing_information"),
                             item.get("update_time") or utc_now()[:10], incoming_ts,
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
                        '("PostOfficeID","Status_ri","Note","Status_jing","JingInformation","Update_time",'
                        '"UID","PostOfficeUID","UpdatedAt") VALUES (?,?,?,?,?,?,?,?,?)',
                        (office_id, int(item.get("status_ri") or 0), item.get("note"),
                         int(item.get("status_jing") or 0), item.get("jing_information"),
                         item.get("update_time") or utc_now()[:10], item.get("uid"), office_uid, incoming_ts),
                    )
                    report["postmarks"]["added"] += 1

            local_images = {r["UID"]: r for r in conn.execute('SELECT * FROM "Image"').fetchall() if r["UID"]}
            total = len(images)
            for index, item in enumerate(images, 1):
                if progress:
                    progress("正在合并戳图", index, max(total, 1))
                office_uid = item.get("office_uid") or ""
                office_id = office_map.get(office_uid)
                if not office_id:
                    report["images"]["skipped"] += 1
                    continue
                local = local_images.get(item.get("uid") or "")
                incoming_ts = _ts(item.get("updated_at"))
                data = None
                if item.get("file") and not item.get("deleted_at"):
                    try:
                        data = zf.read(item["file"])
                    except KeyError:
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
                                '"PostOfficeID"=?, "PostOfficeUID"=? WHERE "ID"=?',
                                (data, hashlib.sha256(data).hexdigest(), incoming_ts,
                                 office_id, office_uid, local["ID"]),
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
                        '("PostOfficeID","img","UID","PostOfficeUID","SHA256","UpdatedAt") VALUES (?,?,?,?,?,?)',
                        (office_id, data, item.get("uid"), office_uid,
                         hashlib.sha256(data).hexdigest(), incoming_ts),
                    )
                    report["images"]["added"] += 1

        if apply:
            conn.execute("COMMIT")
        else:
            conn.execute("ROLLBACK")
        return report
    except Exception as exc:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise SyncError(f"导入失败，已回滚：{exc}") from exc
    finally:
        conn.close()