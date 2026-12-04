"""Fluent 主窗口与导航。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import QApplication

from qfluentwidgets import (
    FluentIcon as FIF, FluentWindow, NavigationItemPosition, Theme, isDarkTheme, setTheme,
)

from ..config import APP_NAME, resource_path, save_settings
from .gallery_page import GalleryPage
from .lan_page import LanPage
from .offices_page import OfficesPage
from .settings_page import SettingsPage
from .theme import apply_page_background
from .stats_page import StatsPage
from .sync_page import SyncPage


class MainWindow(FluentWindow):
    def __init__(self, db_path: str, settings: dict):
        super().__init__()
        self.db_path = db_path
        self.settings = settings
        self.setWindowTitle(APP_NAME)
        self.resize(1460, 920)
        theme_key = settings.get("theme", "light")
        setTheme({"dark": Theme.DARK, "auto": Theme.AUTO}.get(theme_key, Theme.LIGHT))
        try:
            self.setMicaEffectEnabled(False)
        except Exception:
            pass
        self.setBackgroundColor(QColor("#202020") if isDarkTheme() else QColor("#F3F3F3"))
        self.setMinimumSize(1100, 720)
        icon = resource_path("邮戳.ico")
        if icon.exists():
            self.setWindowIcon(QIcon(str(icon)))
        self.navigationInterface.setExpandWidth(230)
        self.navigationInterface.setMinimumExpandWidth(900)

        self.offices_page = OfficesPage(db_path, settings, self)
        self.stats_page = StatsPage(db_path, self)
        self.gallery_page = GalleryPage(db_path, self)
        self.sync_page = SyncPage(db_path, self)
        self.lan_page = LanPage(db_path, self)
        self.settings_page = SettingsPage(db_path, settings, self)

        self.addSubInterface(self.offices_page, FIF.LIBRARY, "网点管理")
        self.addSubInterface(self.stats_page, FIF.PIE_SINGLE, "统计")
        self.addSubInterface(self.gallery_page, FIF.PHOTO, "戳卡画廊")
        self.addSubInterface(self.sync_page, FIF.SYNC, "数据同步")
        self.addSubInterface(self.lan_page, FIF.SHARE, "局域网互传")
        self.addSubInterface(self.settings_page, FIF.SETTING, "设置",
                             position=NavigationItemPosition.BOTTOM)
        for page in [self.offices_page, self.stats_page, self.gallery_page,
                     self.sync_page, self.lan_page, self.settings_page]:
            apply_page_background(page, page.objectName())
        self.apply_theme(theme_key, refresh=False)
        self.navigationInterface.expand(useAni=False)
        self.stackedWidget.currentChanged.connect(self.on_page_changed)

    def apply_theme(self, key: str, refresh: bool = True):
        theme = {"dark": Theme.DARK, "auto": Theme.AUTO}.get(key, Theme.LIGHT)
        setTheme(theme)
        self.settings["theme"] = key
        self.setBackgroundColor(QColor("#202020") if isDarkTheme() else QColor("#F3F3F3"))
        for page in [self.offices_page, self.stats_page, self.gallery_page,
                     self.sync_page, self.lan_page, self.settings_page]:
            apply_page_background(page, page.objectName())
        if refresh:
            for page in [self.offices_page, self.stats_page, self.gallery_page, self.settings_page]:
                if hasattr(page, "on_theme_changed"):
                    try:
                        page.on_theme_changed()
                    except Exception:
                        pass

    def on_page_changed(self, _index: int):
        page = self.stackedWidget.currentWidget()
        if page is self.stats_page:
            self.stats_page.refresh()
        elif page is self.gallery_page:
            self.gallery_page.load_images()
        elif page is self.sync_page:
            self.sync_page.refresh()
        elif page is self.lan_page:
            self.lan_page.poll()
        elif page is self.settings_page:
            self.settings_page.refresh()

    def refresh_stats_and_gallery(self):
        try:
            self.stats_page.refresh()
            self.gallery_page.load_images()
            self.sync_page.refresh_counts()
        except Exception:
            pass

    def refresh_all(self):
        self.offices_page.reload_filters()
        self.offices_page.load_page()
        if self.offices_page.current_post_id is not None:
            self.offices_page.load_detail(self.offices_page.current_post_id)
        self.stats_page.refresh()
        self.gallery_page.load_images()
        self.sync_page.refresh_counts()
        self.settings_page.refresh()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#202020") if isDarkTheme() else QColor("#F3F3F3"))
        painter.drawRect(self.rect())

    def showEvent(self, event):
        super().showEvent(event)
        self.setBackgroundColor(QColor("#202020") if isDarkTheme() else QColor("#F3F3F3"))
        self.update()

    def closeEvent(self, event):
        self.lan_page.shutdown()
        self.settings["page_size"] = self.offices_page.page_size
        save_settings(self.settings)
        super().closeEvent(event)