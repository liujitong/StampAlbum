"""邮戳集邮册 PC 端入口（v3.2）。"""
from __future__ import annotations

import logging
import sqlite3
import sys
from pathlib import Path

# 允许从 pc 目录直接运行
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

from app import backup
from app.config import (APP_NAME, APP_VERSION, backups_dir, default_db_path, load_settings,
                        resource_path, save_settings, settings_path)
from app.db import SCHEMA_VERSION, migrate
from app.ui import theme
from app.ui.main_window import MainWindow


def _setup_logging() -> None:
    try:
        log_path = settings_path().parent / "error.log"
        logging.basicConfig(
            filename=str(log_path), level=logging.WARNING,
            format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8",
        )
    except Exception:
        pass


def main() -> int:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("StampAlbum.PC")
        except Exception:
            pass

    _setup_logging()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("StampAlbum")
    icon_path = resource_path("邮戳.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    settings = load_settings()
    configured = settings.get("db_path") or ""
    if configured and not Path(configured).exists():
        configured = ""
    db_path = Path(configured) if configured else default_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    progress_dialog = QProgressDialog("正在检查数据库…", "", 0, 100)
    progress_dialog.setWindowTitle(APP_NAME)
    progress_dialog.setCancelButton(None)
    progress_dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    progress_dialog.setMinimumDuration(0)
    progress_dialog.show()
    QApplication.processEvents()

    def progress(stage: str, current: int, total: int):
        progress_dialog.setLabelText(f"{stage}… {current}/{total}")
        progress_dialog.setValue(int(current / total * 100) if total else 0)
        QApplication.processEvents()

    # 旧库升级前强制做一份完整备份，保证任何迁移问题都可一键回退
    pre_version = 0
    if db_path.exists() and db_path.stat().st_size > 0:
        try:
            ro = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            try:
                pre_version = int(ro.execute("PRAGMA user_version").fetchone()[0])
            finally:
                ro.close()
        except Exception:
            pre_version = 0
    if db_path.exists() and db_path.stat().st_size > 0 and pre_version < SCHEMA_VERSION:
        try:
            progress_dialog.setLabelText(f"升级数据库前自动备份（v{pre_version} → v{SCHEMA_VERSION}）…")
            QApplication.processEvents()
            pre_backup = backup.create_backup(db_path, backups_dir(), f"升级前v{pre_version}")
            backup.prune_backups(backups_dir(), 16)
            logging.warning("数据库升级前备份：%s", pre_backup)
        except Exception as exc:  # noqa: BLE001
            progress_dialog.close()
            QMessageBox.critical(None, "升级前备份失败", f"为了保护原有数据，升级前需要先备份数据库，但备份失败：\n{exc}")
            return 1

    try:
        report = migrate(db_path, progress)
    except Exception as exc:  # noqa: BLE001
        progress_dialog.close()
        QMessageBox.critical(None, "数据库错误", f"无法打开或升级数据库：\n{db_path}\n\n{exc}")
        return 1
    progress_dialog.close()

    # 每次启动自动清理过期 WAL、每日首次启动自动备份
    try:
        if report["orphan_postmarks"] or report["orphan_images"]:
            logging.warning("发现孤儿记录：postmarks=%s images=%s", report["orphan_postmarks"], report["orphan_images"])
        backup.auto_backup_if_needed(db_path, backups_dir(), keep=12)
    except Exception as exc:  # noqa: BLE001
        logging.warning("自动备份失败：%s", exc)

    theme.apply_theme(app, settings)
    settings["db_path"] = str(db_path)
    save_settings(settings)

    window = MainWindow(str(db_path), settings)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())