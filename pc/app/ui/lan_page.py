"""局域网互传页：电脑作为服务端，手机在同一 Wi-Fi 下对比并选择覆盖字段。"""
from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from qfluentwidgets import (
    BodyLabel, CaptionLabel, CardWidget, ComboBox, PrimaryPushButton, PushButton,
    StrongBodyLabel,
)

from ..lan import LanServer, lan_addresses
from .dialogs import toast
from .widgets import PageHeader


class LanPage(QWidget):
    def __init__(self, db_path: str, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.server: LanServer | None = None
        self.setObjectName("lanPage")
        self.build_ui()
        self.refresh_adapters()
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)
        self.header = PageHeader("局域网互传", "同一 Wi-Fi 下对比电脑与手机的差异字段，逐项选择覆盖方向", self)
        root.addWidget(self.header)

        status = CardWidget(self)
        status_layout = QVBoxLayout(status)
        status_layout.setContentsMargins(18, 14, 18, 16)
        status_layout.setSpacing(10)
        title_row = QHBoxLayout()
        title_row.addWidget(StrongBodyLabel("电脑服务", self))
        title_row.addStretch(1)
        self.state_label = CaptionLabel("未启动", self)
        title_row.addWidget(self.state_label)
        status_layout.addLayout(title_row)

        adapter_row = QHBoxLayout()
        adapter_row.addWidget(BodyLabel("网卡", self))
        self.adapter_combo = ComboBox(self)
        self.adapter_combo.setMinimumWidth(300)
        adapter_row.addWidget(self.adapter_combo, 1)
        self.adapter_btn = PushButton("刷新网卡", self)
        self.adapter_btn.clicked.connect(self.refresh_adapters)
        adapter_row.addWidget(self.adapter_btn)
        status_layout.addLayout(adapter_row)
        status_layout.addWidget(CaptionLabel(
            "电脑有多个网卡时，请选择与手机同一 Wi-Fi/同一网段的网卡；服务会绑定该网卡地址。", self))

        info_row = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(2)
        self.address_label = BodyLabel("地址：—", self)
        self.address_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        left.addWidget(self.address_label)
        self.pin_label = QLabel("—— —— ——", self)
        self.pin_label.setStyleSheet("font-size: 34px; font-weight: 700; letter-spacing: 6px;")
        left.addWidget(CaptionLabel("手机端配对码", self))
        left.addWidget(self.pin_label)
        info_row.addLayout(left, 1)

        buttons = QVBoxLayout()
        buttons.setSpacing(8)
        self.start_btn = PrimaryPushButton("启动互传服务", self)
        self.stop_btn = PushButton("停止服务", self)
        self.pin_btn = PushButton("重置配对码", self)
        self.copy_btn = PushButton("复制地址", self)
        for button in [self.start_btn, self.stop_btn, self.pin_btn, self.copy_btn]:
            buttons.addWidget(button)
        buttons.addStretch(1)
        info_row.addLayout(buttons)
        status_layout.addLayout(info_row)

        self.hint_label = CaptionLabel(
            "步骤：1. 电脑启动服务；2. 手机与电脑连接同一个 Wi-Fi；3. 手机打开“数据同步 → 局域网互传”，"
            "输入上方配对码；4. 在手机上逐字段选择“电脑→手机”或“手机→电脑”；5. 应用后双方立即写入。",
            self)
        self.hint_label.setWordWrap(True)
        status_layout.addWidget(self.hint_label)
        status_layout.addWidget(CaptionLabel(
            "提示：首次启动如被 Windows 防火墙拦截，请允许“专用网络”访问；若自动发现失败，可手动输入上方 IP。"
            "局域网互传只同步文字字段，戳图请使用同步包。", self))
        root.addWidget(status)

        log_card = CardWidget(self)
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(18, 14, 18, 16)
        log_layout.setSpacing(8)
        log_layout.addWidget(StrongBodyLabel("连接与操作日志", self))
        self.log_view = QPlainTextEdit(self)
        self.log_view.setReadOnly(True)
        self.log_view.setPlaceholderText("启动服务后，这里会显示手机连接与字段覆盖记录。")
        self.log_view.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; font-size: 12px;")
        log_layout.addWidget(self.log_view, 1)
        root.addWidget(log_card, 1)

        self.start_btn.clicked.connect(self.start_server)
        self.stop_btn.clicked.connect(self.stop_server)
        self.pin_btn.clicked.connect(self.rotate_pin)
        self.copy_btn.clicked.connect(self.copy_address)
        self.stop_btn.setEnabled(False)
        self.pin_btn.setEnabled(False)
        self.copy_btn.setEnabled(False)

    def refresh_adapters(self):
        current = self.adapter_combo.currentData() if self.adapter_combo.count() else None
        addresses = lan_addresses()
        self.adapter_combo.blockSignals(True)
        self.adapter_combo.clear()
        for name, ip in addresses:
            self.adapter_combo.addItem(f"{name} · {ip}", userData=ip)
        if current:
            index = self.adapter_combo.findData(current)
            if index >= 0:
                self.adapter_combo.setCurrentIndex(index)
        self.adapter_combo.blockSignals(False)
        self.start_btn.setEnabled(self.adapter_combo.count() > 0)

    def start_server(self):
        if self.server and self.server.running:
            return
        bind_ip = self.adapter_combo.currentData() or ""
        if not bind_ip:
            toast(self, "warning", "请选择网卡", "没有找到可用的 IPv4 网卡，请连接 Wi-Fi 后刷新")
            return
        try:
            self.server = LanServer(self.db_path, bind_ip=bind_ip)
            self.server.start()
        except Exception as exc:
            self.server = None
            toast(self, "error", "启动失败", str(exc))
            return
        self.state_label.setText("运行中")
        self.address_label.setText(f"地址：{self.server.ip}:{self.server.port}")
        self.pin_label.setText(" ".join(self.server.pin[i:i+3] for i in range(0, 6, 3)))
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.pin_btn.setEnabled(True)
        self.copy_btn.setEnabled(True)
        self.adapter_combo.setEnabled(False)
        self.adapter_btn.setEnabled(False)
        self.log_view.clear()
        self.poll()
        toast(self, "success", "互传服务已启动",
              f"手机连接同一 Wi-Fi，输入配对码 {self.server.pin}")

    def stop_server(self):
        if self.server:
            self.server.stop()
            self.poll()
            self.server = None
        self.state_label.setText("未启动")
        self.address_label.setText("地址：—")
        self.pin_label.setText("—— —— ——")
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.pin_btn.setEnabled(False)
        self.copy_btn.setEnabled(False)
        self.adapter_combo.setEnabled(True)
        self.adapter_btn.setEnabled(True)

    def rotate_pin(self):
        if self.server and self.server.running:
            pin = self.server.rotate_pin()
            self.pin_label.setText(" ".join(pin[i:i+3] for i in range(0, 6, 3)))
            toast(self, "success", "配对码已重置", f"新配对码 {pin}，旧连接已失效")

    def copy_address(self):
        if self.server and self.server.running:
            QGuiApplication.clipboard().setText(f"{self.server.ip}:{self.server.port}")
            toast(self, "success", "已复制", f"{self.server.ip}:{self.server.port}")

    def poll(self):
        if not self.server:
            return
        for event in self.server.pop_events():
            self.log_view.appendPlainText(event)
            bar = self.log_view.verticalScrollBar()
            bar.setValue(bar.maximum())

    def shutdown(self):
        if self.server:
            self.server.stop()
            self.server = None

    def on_theme_changed(self):
        pass