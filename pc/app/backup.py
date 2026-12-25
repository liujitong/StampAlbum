"""数据库备份、恢复、完整性检查与 CSV 导出。"""
from __future__ import annotations

import csv
import sqlite3
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from .db import connect, utc_now

PREFIX = "Post_"


def create_backup(db_path: str | Path, backup_dir: str | Path, label: str = "备份") -> Path:
    db_path = Path(db_path)
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    safe_label = "".join(ch for ch in label if ch not in '\\/:*?"<>|').strip()[:20] or "备份"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backup_dir / f"{PREFIX}{stamp}_{safe_label}.db"
    if target.exists():
        target = backup_dir / f"{PREFIX}{stamp}_{safe_label}_{uuid.uuid4().hex[:4]}.db"
    source = sqlite3.connect(str(db_path), timeout=30)
    try:
        dest = sqlite3.connect(str(target))
        try:
            source.backup(dest)
        finally:
            dest.close()
    finally:
        source.close()
    return target


def list_backups(backup_dir: str | Path) -> list[Path]:
    folder = Path(backup_dir)
    if not folder.exists():
        return []
    files = [p for p in folder.glob(f"{PREFIX}*.db") if p.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


def prune_backups(backup_dir: str | Path, keep: int = 12) -> list[Path]:
    removed = []
    for path in list_backups(backup_dir)[keep:]:
        try:
            path.unlink()
            removed.append(path)
        except OSError:
            pass
    return removed


def verify_backup(backup_path: str | Path) -> tuple[bool, str]:
    path = Path(backup_path)
    if not path.exists() or path.stat().st_size < 100:
        return False, "备份文件不存在或为空"
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
            ok = bool(row and row[0] == "ok")
            if not ok:
                return False, str(row[0] if row else "校验失败")
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "PostOfficeInformation" not in tables:
                return False, "备份中缺少网点数据表"
            return True, "ok"
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, str(exc)


def restore_backup(db_path: str | Path, backup_path: str | Path,
                   backup_dir: Optional[str | Path] = None) -> Path:
    """先校验备份完整，再将备份内容写回当前数据库（先自动备份当前库）。"""
    ok, message = verify_backup(backup_path)
    if not ok:
        raise ValueError(f"备份不可用：{message}")
    db_path = Path(db_path)
    safety = None
    if backup_dir is not None:
        safety = create_backup(db_path, backup_dir, "恢复前")
    source = sqlite3.connect(str(backup_path), timeout=30)
    try:
        target = sqlite3.connect(str(db_path), timeout=30)
        try:
            source.backup(target)
            target.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            target.close()
    finally:
        source.close()
    return safety or db_path


def auto_backup_if_needed(db_path: str | Path, backup_dir: str | Path, keep: int = 12) -> Optional[Path]:
    today = date.today().isoformat()
    for path in list_backups(backup_dir):
        if datetime.fromtimestamp(path.stat().st_mtime).date().isoformat() == today:
            return None
    created = create_backup(db_path, backup_dir, "自动")
    prune_backups(backup_dir, keep)
    return created


def integrity_check(db_path: str | Path) -> tuple[bool, str]:
    conn = connect(db_path)
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        return (row and row[0] == "ok"), str(row[0] if row else "unknown")
    finally:
        conn.close()


def orphan_counts(conn: sqlite3.Connection) -> dict:
    postmarks = conn.execute(
        'SELECT COUNT(*) FROM "Postmark" WHERE "PostOfficeID" NOT IN (SELECT "ID" FROM "PostOfficeInformation")'
    ).fetchone()[0]
    images = conn.execute(
        'SELECT COUNT(*) FROM "Image" WHERE "DeletedAt" IS NULL AND ('
        '"PostOfficeID" IS NULL OR "PostOfficeID" NOT IN (SELECT "ID" FROM "PostOfficeInformation"))'
    ).fetchone()[0]
    return {"postmarks": postmarks, "images": images}


def cleanup_orphans(db_path: str | Path, backup_dir: str | Path | None = None) -> dict:
    """清理因历史删除遗留的孤儿跑戳/图片记录（执行前自动备份）。"""
    db_path = Path(db_path)
    if backup_dir is not None:
        create_backup(db_path, backup_dir, "清理前")
    conn = sqlite3.connect(str(db_path), timeout=30)
    try:
        before = orphan_counts(conn)
        conn.execute(
            'DELETE FROM "Postmark" WHERE "PostOfficeID" NOT IN (SELECT "ID" FROM "PostOfficeInformation")'
        )
        conn.execute(
            'DELETE FROM "Image" WHERE "PostOfficeID" IS NULL OR "PostOfficeID" NOT IN '
            '(SELECT "ID" FROM "PostOfficeInformation")'
        )
        conn.commit()
        return before
    finally:
        conn.close()


def export_csv(conn: sqlite3.Connection, csv_path: str | Path) -> int:
    """导出网点与跑戳状态表（UTF-8 BOM，可直接用 Excel 打开）。"""
    rows = conn.execute(
        '''SELECT p."ID", p."Province", p."City", p."County", p."Sitename", p."SiteSuffix",
                  p."ZipCode", p."Address", p."Jinrong", p."Phone", p."Time",
                  COALESCE(pm."Status_ri", 0), COALESCE(pm."Status_jing", 0), pm."Note", pm."JingInformation",
                  p."Favorite", p."OpenMon", p."OpenTue", p."OpenWed", p."OpenThu", p."OpenFri",
                  p."OpenSat", p."OpenSun", p."OpenHours", pm."JingCards", p."UpdatedAt"
           FROM "PostOfficeInformation" p
           LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL
           ORDER BY p."Province", p."City", p."County", p."Sitename"'''
    ).fetchall()
    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "ID", "省", "市", "区县", "网点名称", "名称后缀", "邮编", "地址", "金融业务", "电话", "营业时间",
            "日戳状态", "景戳状态(0未集/1已集/2无景戳)", "备注", "景戳信息", "收藏",
            "周一", "周二", "周三", "周四", "周五", "周六", "周日", "营业时间明细", "景图戳卡", "更新时间",
        ])
        day_text = {1: "营业", 0: "休息"}
        for row in rows:
            writer.writerow([
                row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[10],
                "已集" if row[11] == 1 else "未集",
                {0: "未集", 1: "已集", 2: "无景戳"}.get(row[12], "未集"),
                row[13] or "", row[14] or "", "是" if row[15] else "否",
                *[day_text.get(row[i], "") if row[i] is not None else "" for i in range(16, 23)],
                row[23] or "", row[24] or "", row[25] or "",
            ])
    return len(rows)