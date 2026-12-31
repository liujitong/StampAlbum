"""主窗口：FluentWindow 导航、快捷键、主题切换、窗口状态记忆与后台更新指示。"""
from __future__ import annotations

import logging

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication
from qfluentwidgets import FluentIcon, FluentWindow, NavigationItemPosition

from ..config import APP_NAME, APP_VERSION, backups_dir
from ..context import AppContext
from . import theme, widgets
from .achievements_page import AchievementsPage
from .dashboard_page import DashboardPage
from .gallery_page import GalleryPage
from .offices_page import OfficesPage
from .settings_page import SettingsPage
from .stats_page import StatsPage
from .sync_page import SyncPage
from .update_page import UpdatePage

NAV_ITEMS = [
    ("dashboard", "工作台", FluentIcon.HOME),
    ("offices", "网点管理", FluentIcon.LIBRARY),
    ("stats", "统计中心", FluentIcon.PIE_SINGLE),
    ("achievements", "成就中心", FluentIcon.CERTIFICATE),
    ("gallery", "戳卡画廊", FluentIcon.PHOTO),
    ("sync", "数据同步", FluentIcon.SYNC),
    ("update", "官网更新", FluentIcon.CLOUD_DOWNLOAD),
]


class MainWindow(FluentWindow):
    def __init__(self, db_path: str, settings: dict):
        super().__init__()
        self.settings = settings
        self.ctx = AppContext(db_path, settings, self)
        self.ctx.main_window = self
        # 参考“互传”：电脑端程序打开即自动监听局域网，手机开热点给电脑后可直接发现并同步
        if settings.get("lan_auto_start", True):
            try:
                ok, error = self.ctx.start_lan(int(settings.get("lan_port") or 8765))
                if not ok:
                    logging.getLogger(__name__).warning("局域网服务自动启动失败：%s", error)
            except Exception as exc:  # noqa: BLE001
                logging.getLogger(__name__).warning("局域网服务自动启动异常：%s", exc)
        self.setObjectName("MainWindow")
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.resize(1300, 850)
        self.setMinimumSize(1100, 720)
        theme.enable_mica(self)

        self.pages: dict[str, object] = {}
        self.pages["dashboard"] = DashboardPage(self.ctx)
        self.pages["offices"] = OfficesPage(self.ctx)
        self.pages["stats"] = StatsPage(self.ctx)
        self.pages["achievements"] = AchievementsPage(self.ctx)
        self.pages["gallery"] = GalleryPage(self.ctx)
        self.pages["sync"] = SyncPage(self.ctx)
        self.pages["update"] = UpdatePage(self.ctx)
        self.pages["settings"] = SettingsPage(self.ctx)

        for key, text, icon in NAV_ITEMS:
            self.addSubInterface(self.pages[key], icon, text)
        self.addSubInterface(self.pages["settings"], FluentIcon.SETTING, "设置",
                             position=NavigationItemPosition.BOTTOM)
        self._key_order = ["dashboard", "offices", "stats", "achievements", "gallery", "sync", "update", "settings"]
        for index, key in enumerate(self._key_order, 1):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index}"), self)
            shortcut.activated.connect(lambda k=key: self.navigate(k))
        QShortcut(QKeySequence("Ctrl+F"), self).activated.connect(self._focus_search)
        QShortcut(QKeySequence("F5"), self).activated.connect(self._refresh_current)

        # 恢复窗口几何
        geometry = settings.get("window_geometry") or ""
        if geometry:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii")))
            except Exception:
                pass

        # 后台任务状态 & 月度计划定时检查
        self._running_flag = False
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(500)
        self._status_timer.timeout.connect(self._update_title_indicator)
        self._status_timer.start()
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setInterval(60_000)
        self._schedule_timer.timeout.connect(self._check_schedule)
        self._schedule_timer.start()
        QTimer.singleShot(3500, self._check_schedule)
        QTimer.singleShot(6500, self._check_app_update)
        self._refresh_current()

    # ------------------------------------------------------------ 导航
    def navigate(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.switchTo(page)
        try:
            if hasattr(page, "refresh"):
                page.refresh()
        except Exception:
            pass

    def _refresh_current(self) -> None:
        page = self.stackedWidget.currentWidget()
        try:
            if hasattr(page, "refresh"):
                page.refresh()
        except Exception:
            pass

    def _focus_search(self) -> None:
        page = self.pages.get("offices")
        if hasattr(page, "focus_search"):
            self.navigate("offices")
            page.focus_search()

    # ------------------------------------------------------------ 主题
    def on_theme_changed(self) -> None:
        current = self.stackedWidget.currentWidget()
        for page in self.pages.values():
            try:
                if page is current and hasattr(page, "on_theme_changed"):
                    page.on_theme_changed()
                else:
                    # 隐藏页只重绘，不重算整库统计；切换过去时 navigate 会刷新。
                    page.update()
            except Exception:
                pass
        self.update()

    # ------------------------------------------------------------ 后台状态
    def _update_title_indicator(self) -> None:
        controller = self.ctx.update_controller
        running = controller.running
        if running:
            state = controller.snapshot()
            total = int(state.get("total_jobs") or 0)
            done = int(state.get("done_jobs") or 0)
            self.setWindowTitle(f"{APP_NAME} {APP_VERSION} · 官网更新 {done}/{total}")
            self._running_flag = True
        elif self._running_flag:
            self._running_flag = False
            self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")

    def _check_app_update(self) -> None:
        """启动后后台静默检查应用更新，发现新版本时在设置页提示。"""
        try:
            settings_page = self.pages.get("settings")
            if settings_page is not None and hasattr(settings_page, "check_update_silently"):
                settings_page.check_update_silently()
        except Exception:
            pass

    def _check_schedule(self) -> None:
        controller = self.ctx.update_controller
        try:
            if controller.maybe_run_auto_fill(self.ctx.settings):
                reason = getattr(controller, "_auto_fill_reason", "")
                self.ctx.log("update", f"检测到全新数据库或省份不完整（{reason}），已自动开始补齐全国 31 省网点")
                widgets.toast(
                    self, "info", "正在后台补齐全国网点",
                    "已按「仅新增」补齐全国 31 省网点，不覆盖已有记录；可在「官网更新」查看进度",
                )
                return
        except Exception:
            logging.getLogger(__name__).exception("自动补齐全国网点触发失败")
        try:
            started = controller.maybe_run_scheduled(self.ctx.settings)
            if started:
                self.ctx.log("update", "月度计划自动触发官网数据更新")
                widgets.toast(self, "info", "月度自动更新已开始", "可在「官网更新」页面查看进度，任务在后台运行")
        except Exception:
            logging.getLogger(__name__).exception("月度计划触发失败")

    # ------------------------------------------------------------ 关闭
    def closeEvent(self, event):  # noqa: N802
        controller = self.ctx.update_controller
        if controller.running:
            if not widgets.confirm(self, "官网更新仍在后台运行",
                                   "退出程序会停止正在进行的官网更新（已完成的部分已保存）。确定退出吗？",
                                   "停止并退出", "继续等待"):
                event.ignore()
                return
            controller.stop()
            controller.wait(3000)
        try:
            sync_page = self.pages.get("sync")
            if sync_page is not None and hasattr(sync_page, "shutdown"):
                sync_page.shutdown()
        except Exception:
            pass
        try:
            self.ctx.stop_lan()
        except Exception:
            pass
        try:
            self.settings["window_geometry"] = bytes(self.saveGeometry().toBase64()).decode("ascii")
            self.ctx.save_settings()
        except Exception:
            pass
        event.accept()