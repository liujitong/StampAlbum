"""设置页：数据库位置、主题、备份目录与关于信息。"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from qfluentwidgets import (
    BodyLabel, CaptionLabel, CardWidget, ComboBox, PrimaryPushButton, PushButton,
    StrongBodyLabel,
)

from .. import repo
from ..config import APP_NAME, APP_VERSION, SYNC_FORMAT_VERSION, app_root, save_settings
from ..db import connect
from .dialogs import ask, toast
from .widgets import PageHeader


class SettingsPage(QWidget):
    def __init__(self, db_path: str, settings: dict, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.settings = settings
        self.setObjectName("settingsPage")
        self.build_ui()
        self.refresh()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)
        root.addWidget(PageHeader("设置", "外观、数据位置与版本信息", self))

        db_card = CardWidget(self)
        db_layout = QVBoxLayout(db_card)
        db_layout.setContentsMargins(18, 14, 18, 16)
        db_layout.setSpacing(8)
        db_layout.addWidget(StrongBodyLabel("数据库位置", self))
        self.db_label = BodyLabel("", self)
        self.db_label.setWordWrap(True)
        db_layout.addWidget(self.db_label)
        db_layout.addWidget(CaptionLabel(
            "数据库是私有数据，不进入 Git。切换数据库后需要重启应用；导入/导出请使用“数据同步”页。", self))
        bar = QHBoxLayout()
        choose_btn = PushButton("选择 Post.db…", self)
        open_btn = PushButton("打开所在文件夹", self)
        choose_btn.clicked.connect(self.choose_db)
        open_btn.clicked.connect(lambda: self.open_folder(Path(self.db_path).parent))
        bar.addWidget(choose_btn)
        bar.addWidget(open_btn)
        bar.addStretch(1)
        db_layout.addLayout(bar)
        root.addWidget(db_card)

        theme_card = CardWidget(self)
        theme_layout = QVBoxLayout(theme_card)
        theme_layout.setContentsMargins(18, 14, 18, 16)
        theme_layout.setSpacing(8)
        theme_layout.addWidget(StrongBodyLabel("外观", self))
        theme_layout.addWidget(BodyLabel("Fluent Design 主题；表格颜色会随主题自动调整。", self))
        theme_bar = QHBoxLayout()
        theme_bar.addWidget(BodyLabel("主题", self))
        self.theme_combo = ComboBox(self)
        self.theme_combo.addItems(["浅色", "深色", "跟随系统"])
        self.theme_combo.setFixedWidth(160)
        theme_bar.addWidget(self.theme_combo)
        theme_bar.addStretch(1)
        theme_layout.addLayout(theme_bar)
        root.addWidget(theme_card)

        data_card = CardWidget(self)
        data_layout = QVBoxLayout(data_card)
        data_layout.setContentsMargins(18, 14, 18, 16)
        data_layout.setSpacing(8)
        data_layout.addWidget(StrongBodyLabel("数据与备份", self))
        self.data_label = CaptionLabel("", self)
        data_layout.addWidget(self.data_label)
        backup_bar = QHBoxLayout()
        backup_btn = PushButton("打开备份文件夹", self)
        backup_btn.clicked.connect(lambda: self.open_folder(app_root() / "backups"))
        backup_bar.addWidget(backup_btn)
        backup_bar.addStretch(1)
        data_layout.addLayout(backup_bar)
        root.addWidget(data_card)

        about_card = CardWidget(self)
        about_layout = QVBoxLayout(about_card)
        about_layout.setContentsMargins(18, 14, 18, 16)
        about_layout.setSpacing(6)
        about_layout.addWidget(StrongBodyLabel("关于", self))
        about_layout.addWidget(BodyLabel(f"{APP_NAME}  v{APP_VERSION}", self))
        about_layout.addWidget(CaptionLabel(
            f"PC 端 PySide6 + QFluentWidgets · 安卓端 Jetpack Compose Material 3\n"
            f"同步格式 v{SYNC_FORMAT_VERSION} · 旧版程序与 Post.db 原文件保留在上一级目录\n"
            "功能对齐旧版：网点检索/筛选/分页、官网导入与对比更新、跑戳记录、戳图、"
            "画廊、跑戳统计、完成度统计。", self))
        about_layout.addWidget(CaptionLabel(
            "对旧实现的修正：启用外键约束、保存后保持选中、集邮状态列正常显示、"
            "官网查询移入后台线程、统计排除孤儿记录。", self))
        root.addWidget(about_card)
        root.addStretch(1)

        theme_map = {"light": 0, "dark": 1, "auto": 2}
        self.theme_combo.setCurrentIndex(theme_map.get(self.settings.get("theme", "light"), 0))
        self.theme_combo.currentIndexChanged.connect(self.on_theme_changed)

    def refresh(self):
        self.db_label.setText(str(self.db_path))
        size = os.path.getsize(self.db_path) / (1024 * 1024) if os.path.exists(self.db_path) else 0
        conn = connect(self.db_path)
        try:
            counts = repo.database_counts(conn)
        finally:
            conn.close()
        self.data_label.setText(
            f"网点 {counts['offices']} · 跑戳 {counts['postmarks']} · 戳图 {counts['images']} · "
            f"数据库 {size:.0f} MB · 备份目录 {app_root() / 'backups'}"
        )

    def choose_db(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 Post.db", str(Path(self.db_path).parent),
                                              "SQLite 数据库 (*.db *.sqlite *.sqlite3);;所有文件 (*)")
        if not path:
            return
        if not ask(self, "切换数据库", "切换数据库需要重启应用，确定保存新的数据库路径吗？",
                   "保存", "取消"):
            return
        self.settings["db_path"] = path
        save_settings(self.settings)
        toast(self, "success", "已保存", "请关闭并重新打开应用以使用新数据库")

    def on_theme_changed(self, index: int):
        key = {0: "light", 1: "dark", 2: "auto"}.get(index, "light")
        self.settings["theme"] = key
        save_settings(self.settings)
        window = self.window()
        if hasattr(window, "apply_theme"):
            window.apply_theme(key)

    def open_folder(self, path: Path):
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def on_theme_changed_external(self):
        theme_map = {"light": 0, "dark": 1, "auto": 2}
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentIndex(theme_map.get(self.settings.get("theme", "light"), 0))
        self.theme_combo.blockSignals(False)
