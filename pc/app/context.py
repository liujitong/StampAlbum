"""应用上下文：数据库路径、配置、后台更新控制器、局域网服务与全局事件。"""
from __future__ import annotations

import logging
import time
from collections import deque
from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from . import repo
from .config import backups_dir, save_settings as persist_settings
from .db import connect, device_id, device_name, get_meta
from .lan import LanServer
from .update_center import UpdateController


class AppContext(QObject):
    data_changed = Signal()
    theme_changed = Signal()

    def __init__(self, db_path: str, settings: dict, parent=None):
        super().__init__(parent)
        self.db_path = str(db_path)
        self.settings = settings
        self.main_window = None
        self.update_controller = UpdateController(self.db_path)
        self.lan_server: Optional[LanServer] = None
        self.lan_events: deque = deque(maxlen=100)
        self.backups_dir = backups_dir()

    def connect(self):
        return connect(self.db_path)

    def save_settings(self) -> None:
        persist_settings(self.settings)

    def device_id(self) -> str:
        conn = self.connect()
        try:
            return get_meta(conn, "device_id") or device_id(conn)
        finally:
            conn.close()

    def device_name(self) -> str:
        conn = self.connect()
        try:
            return get_meta(conn, "device_name") or device_name()
        finally:
            conn.close()

    def navigate(self, key: str) -> None:
        if self.main_window is not None:
            self.main_window.navigate(key)

    def apply_appearance(self) -> None:
        from .ui import theme
        theme.apply_theme(QApplication.instance(), self.settings)
        self.save_settings()
        self.theme_changed.emit()
        if self.main_window is not None:
            self.main_window.on_theme_changed()

    def notify_data_changed(self) -> None:
        try:
            self.data_changed.emit()
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("数据变更通知分发失败")

    def log(self, kind: str, summary: str, device: str = "") -> None:
        try:
            conn = self.connect()
            try:
                repo.log_event(conn, kind, summary, device)
            finally:
                conn.close()
        except Exception:
            pass

    # ------------------------------------------------------------ 局域网
    def start_lan(self, port: int) -> tuple[bool, str]:
        if self.lan_server and self.lan_server.running:
            return True, ""
        try:
            server = LanServer(self.db_path, port=port, on_event=self.on_lan_event)
            server.start()
            self.lan_server = server
            self.log("lan", f"局域网服务已开启，端口 {server.active_port}")
            return True, ""
        except OSError as exc:
            self.lan_server = None
            return False, str(exc)

    def stop_lan(self) -> None:
        if self.lan_server:
            port = self.lan_server.active_port
            try:
                self.lan_server.stop()
            finally:
                self.lan_server = None
            self.log("lan", f"局域网服务已停止（端口 {port}）")

    def on_lan_event(self, message: str) -> None:
        self.lan_events.append((time.strftime("%H:%M:%S"), message))