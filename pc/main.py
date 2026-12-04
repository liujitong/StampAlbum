"""邮戳集邮册 PC 端入口。"""
from __future__ import annotations

import sys
from pathlib import Path

# 允许从 pc 目录直接运行
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

from qfluentwidgets import Theme, setTheme, setThemeColor

from app.config import APP_NAME, default_db_path, load_settings, resource_path, save_settings
from app.db import migrate
from app.ui.main_window import MainWindow


def main() -> int:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("StampAlbum.PC")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    setThemeColor("#2F6BFF")
    app.setOrganizationName("StampAlbum")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    icon_path = resource_path("邮戳.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    settings = load_settings()
    configured = settings.get("db_path") or ""
    if configured and not Path(configured).exists():
        configured = ""
    db_path = Path(configured) if configured else default_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    dialog = QProgressDialog("正在检查数据库…", "", 0, 100)
    dialog.setWindowTitle(APP_NAME)
    dialog.setCancelButton(None)
    dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    dialog.setMinimumDuration(0)
    dialog.show()
    QApplication.processEvents()

    def progress(stage: str, current: int, total: int):
        dialog.setLabelText(f"{stage}… {current}/{total}")
        dialog.setValue(int(current / total * 100) if total else 0)
        QApplication.processEvents()

    try:
        migrate(db_path, progress)
    except Exception as exc:
        dialog.close()
        QMessageBox.critical(None, "数据库错误", f"无法打开或升级数据库：\n{db_path}\n\n{exc}")
        return 1
    dialog.close()

    setTheme(Theme.DARK if settings.get("theme") == "dark" else
             Theme.AUTO if settings.get("theme") == "auto" else Theme.LIGHT)
    settings["db_path"] = str(db_path)
    save_settings(settings)

    window = MainWindow(str(db_path), settings)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())