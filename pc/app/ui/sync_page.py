"""统一「数据同步」页：同步包导入导出 + 局域网直传，共用设备信息与传输记录。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, ComboBox, FluentIcon, IndeterminateProgressBar,
                            LineEdit, PrimaryPushButton, PushButton, SegmentedWidget, SpinBox,
                            StrongBodyLabel, SwitchButton, TransparentToolButton)

from .. import backup, lan, repo, sync
from ..context import AppContext
from ..db import get_meta, set_meta
from . import theme, widgets
from .dialogs import PairQrDialog, SyncPreviewDialog
from .widgets import PageHeader, PillLabel, SurfaceCard, card_title, format_time


class TaskThread(QThread):
    progress = Signal(str, int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            result = self._fn(lambda stage, cur, total: self.progress.emit(stage, cur, total))
            self.done.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class SyncPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("SyncPage")
        self._task: TaskThread | None = None
        self._preview_thread: TaskThread | None = None
        self._pending_zip: str = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background: transparent; border: none;}")
        outer.addWidget(scroll)
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        self.main_layout = QVBoxLayout(content)
        self.main_layout.setContentsMargins(28, 22, 28, 28)
        self.main_layout.setSpacing(14)
        scroll.setWidget(content)

        self.header = PageHeader("数据同步", "同步包与局域网直传放在一起：离线可带走，同一 Wi-Fi 下秒级合并")
        self.main_layout.addWidget(self.header)

        # 设备卡
        self.device_card = SurfaceCard(padding=18)
        device_row = QHBoxLayout()
        device_row.setSpacing(14)
        icon_label = QLabel()
        icon_label.setFixedSize(48, 48)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pal = theme.palette()
        icon_label.setStyleSheet(f"background:{pal['primary_soft']}; border-radius: 14px;")
        icon_label.setPixmap(widgets.icon_pixmap(FluentIcon.APPLICATION, theme.qcolor("primary"), 24))
        device_row.addWidget(icon_label)
        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self.device_name_label = StrongBodyLabel("本机")
        self.device_id_label = CaptionLabel("设备标识 —")
        info_col.addWidget(self.device_name_label)
        info_col.addWidget(self.device_id_label)
        device_row.addLayout(info_col, 1)
        self.counts_layout = QHBoxLayout()
        self.counts_layout.setSpacing(8)
        self.count_pills: dict[str, PillLabel] = {}
        for key, text in (("offices", "网点"), ("postmarks", "跑戳"), ("images", "戳图")):
            pill = PillLabel(f"{text} —", "primary")
            self.count_pills[key] = pill
            self.counts_layout.addWidget(pill)
        device_row.addLayout(self.counts_layout)
        self.device_card.body.addLayout(device_row)
        self.main_layout.addWidget(self.device_card)

        # 分段切换
        self.segment = SegmentedWidget()
        self.segment.addItem(routeKey="package", text="同步包")
        self.segment.addItem(routeKey="lan", text="局域网直传")
        self.segment.setCurrentItem("package")
        self.segment.currentItemChanged.connect(self._on_segment_changed)
        self.main_layout.addWidget(self.segment, alignment=Qt.AlignmentFlag.AlignLeft)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_package_tab())
        self.stack.addWidget(self._build_lan_tab())
        self.main_layout.addWidget(self.stack)
        self.main_layout.addWidget(self._build_history_section())
        self.main_layout.addStretch(1)

        self._lan_timer = QTimer(self)
        self._lan_timer.setInterval(1500)
        self._lan_timer.timeout.connect(self._refresh_lan_status)
        self._lan_timer.start()
        widgets.safe_connect(self.ctx.data_changed, self._on_data_changed, "数据同步")
        QTimer.singleShot(0, self._on_data_changed)

    def _on_data_changed(self) -> None:
        if self.isVisible():
            self.refresh()

    # ============================================================ 设备卡
    def refresh(self) -> None:
        conn = self.ctx.connect()
        try:
            counts = repo.database_counts(conn)
            logs = repo.list_logs(conn, 10)
        finally:
            conn.close()
        self.device_name_label.setText(self.ctx.device_name())
        self.device_id_label.setText(f"设备标识 {self.ctx.device_id()[:8]} · 数据库 {Path(self.ctx.db_path).name}")
        self.count_pills["offices"].set_status(f"网点 {counts['offices']:,}", "primary")
        self.count_pills["postmarks"].set_status(f"跑戳 {counts['postmarks']:,}", "blue")
        self.count_pills["images"].set_status(f"戳图 {counts['images']:,}", "amber")
        self._refresh_history(logs)
        self._refresh_lan_status()

    # ============================================================ 同步包
    def _build_package_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        export_card = SurfaceCard(padding=18)
        export_card.body.addWidget(card_title("导出同步包（.zip）"))
        desc = CaptionLabel("把当前数据打包成一个文件，拷到另一台设备后导入即可合并。图片采用原样存储（可选压缩），导出结束时生成清单校验值。")
        desc.setWordWrap(True)
        export_card.body.addWidget(desc)
        opts = QHBoxLayout()
        opts.setSpacing(16)
        self.compress_switch = SwitchButton()
        self.compress_switch.setOnText("压缩")
        self.compress_switch.setOffText("原图")
        self.compress_switch.setChecked(False)
        opts.addWidget(BodyLabel("戳图压缩（1600px · 质量85）"))
        opts.addWidget(self.compress_switch)
        self.incremental_switch = SwitchButton()
        self.incremental_switch.setOnText("增量")
        self.incremental_switch.setOffText("全部")
        self.incremental_switch.setChecked(False)
        self.incremental_switch.checkedChanged.connect(self._on_incremental_toggle)
        opts.addSpacing(12)
        opts.addWidget(BodyLabel("仅导出变更"))
        opts.addWidget(self.incremental_switch)
        self.since_edit = LineEdit()
        self.since_edit.setPlaceholderText("留空 = 上次同步时间（YYYY-MM-DD）")
        self.since_edit.setFixedWidth(230)
        self.since_edit.setEnabled(False)
        opts.addWidget(self.since_edit)
        opts.addStretch(1)
        export_card.body.addLayout(opts)
        export_row = QHBoxLayout()
        self.export_btn = PrimaryPushButton(FluentIcon.SAVE_AS, "选择保存位置并导出")
        self.export_btn.clicked.connect(self._start_export)
        self.export_status = CaptionLabel("同步包包含：网点、跑戳状态、戳图与校验清单")
        export_row.addWidget(self.export_btn)
        export_row.addWidget(self.export_status, 1)
        export_card.body.addLayout(export_row)
        self.export_progress = IndeterminateProgressBar()
        self.export_progress.setVisible(False)
        export_card.body.addWidget(self.export_progress)
        layout.addWidget(export_card)

        import_card = SurfaceCard(padding=18)
        import_card.body.addWidget(card_title("导入同步包"))
        desc2 = CaptionLabel("先预览差异，再确认合并；合并前自动备份当前数据库，校验失败或异常时整包回滚。")
        desc2.setWordWrap(True)
        import_card.body.addWidget(desc2)
        import_row = QHBoxLayout()
        self.import_btn = PrimaryPushButton(FluentIcon.FOLDER, "选择同步包并预览…")
        self.import_btn.clicked.connect(self._start_preview)
        self.import_status = CaptionLabel("支持 v1 / v2 同步包")
        import_row.addWidget(self.import_btn)
        import_row.addWidget(self.import_status, 1)
        import_card.body.addLayout(import_row)
        self.import_progress = IndeterminateProgressBar()
        self.import_progress.setVisible(False)
        import_card.body.addWidget(self.import_progress)
        layout.addWidget(import_card)
        return page

    def _on_incremental_toggle(self, checked: bool) -> None:
        self.since_edit.setEnabled(checked)
        if checked and not self.since_edit.text().strip():
            conn = self.ctx.connect()
            try:
                last = get_meta(conn, "last_sync_at") or get_meta(conn, "last_auto_update") or ""
            finally:
                conn.close()
            if last:
                self.since_edit.setText(last[:10])

    def _set_busy(self, busy: bool, which: str) -> None:
        if which == "export":
            self.export_btn.setEnabled(not busy)
            self.export_progress.setVisible(busy)
        elif which == "import":
            self.import_btn.setEnabled(not busy)
            self.import_progress.setVisible(busy)

    def _start_export(self) -> None:
        if self._task and self._task.isRunning():
            return
        default_name = f"StampAlbum_{datetime.now().strftime('%Y%m%d_%H%M')}.zip"
        path, _ = QFileDialog.getSaveFileName(self, "保存同步包", default_name, "同步包 (*.zip)")
        if not path:
            return
        compress = self.compress_switch.isChecked()
        since = ""
        if self.incremental_switch.isChecked():
            since = self.since_edit.text().strip()
            if not since:
                conn = self.ctx.connect()
                try:
                    since = (get_meta(conn, "last_sync_at") or "2000-01-01")[:10]
                finally:
                    conn.close()
            else:
                since = since.replace(" ", "T")
                if len(since) == 10:
                    since += "T00:00:00.000Z"
        self._set_busy(True, "export")
        self.export_status.setText("正在导出…")

        def job(progress):
            return sync.export_zip(self.ctx.db_path, path, compress_images=compress,
                                   progress=progress, incremental_since=since)

        self._task = TaskThread(job, self)
        self._task.progress.connect(lambda stage, cur, total: self.export_status.setText(f"{stage} {cur}/{total}"))
        self._task.done.connect(self._on_export_done)
        self._task.failed.connect(lambda msg: self._on_task_failed("export", msg))
        self._task.start()

    def _on_export_done(self, result: dict) -> None:
        self._set_busy(False, "export")
        size_mb = result["size"] / 1024 / 1024
        counts = result["counts"]
        self.export_status.setText(
            f"已导出 {Path(result['path']).name}（{size_mb:.1f} MB，用时 {result['elapsed']} 秒，"
            f"网点 {counts['offices']} / 跑戳 {counts['postmarks']} / 戳图 {counts['image_files']}）")
        conn = self.ctx.connect()
        try:
            set_meta(conn, "last_sync_at", sync.utc_now())
            conn.commit()
        finally:
            conn.close()
        self.ctx.log("sync", f"导出同步包：网点 {counts['offices']}、跑戳 {counts['postmarks']}、"
                             f"戳图 {counts['image_files']}（{size_mb:.1f} MB）→ {Path(result['path']).name}")
        widgets.toast(self, "success", "同步包导出完成", f"{size_mb:.1f} MB · 用时 {result['elapsed']} 秒")
        self.ctx.notify_data_changed()

    def _start_preview(self) -> None:
        if self._task and self._task.isRunning():
            return
        path, _ = QFileDialog.getOpenFileName(self, "选择同步包", "", "同步包 (*.zip)")
        if not path:
            return
        self._pending_zip = path
        self._set_busy(True, "import")
        self.import_status.setText("正在校验同步包并预计算差异…")

        def job(progress):
            return sync.merge_zip(self.ctx.db_path, path, backup_dir=None, apply=False, progress=progress)

        self._preview_thread = TaskThread(job, self)
        self._preview_thread.progress.connect(lambda stage, cur, total: self.import_status.setText(f"{stage} {cur}/{total}"))
        self._preview_thread.done.connect(self._on_preview_done)
        self._preview_thread.failed.connect(lambda msg: self._on_task_failed("import", msg))
        self._preview_thread.start()

    def _on_preview_done(self, report: dict) -> None:
        self._set_busy(False, "import")
        dialog = SyncPreviewDialog(report, self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            self.import_status.setText("已取消导入")
            return
        self._start_merge()

    def _start_merge(self) -> None:
        path = self._pending_zip
        self._set_busy(True, "import")
        self.import_status.setText("正在备份并合并…")

        def job(progress):
            return sync.merge_zip(self.ctx.db_path, path, backup_dir=self.ctx.backups_dir,
                                  apply=True, progress=progress)

        self._task = TaskThread(job, self)
        self._task.progress.connect(lambda stage, cur, total: self.import_status.setText(f"{stage} {cur}/{total}"))
        self._task.done.connect(self._on_merge_done)
        self._task.failed.connect(lambda msg: self._on_task_failed("import", msg))
        self._task.start()

    def _on_merge_done(self, report: dict) -> None:
        self._set_busy(False, "import")
        offices = report["offices"]
        postmarks = report["postmarks"]
        images = report["images"]
        summary = (f"网点 +{offices['added']}/~{offices['updated']}/-{offices['deleted']}，"
                   f"跑戳 +{postmarks['added']}/~{postmarks['updated']}，"
                   f"戳图 +{images['added']}/~{images['updated']}")
        self.import_status.setText(f"合并完成：{summary}（{report['elapsed']} 秒）")
        self.ctx.log("import", f"导入同步包：{summary}；冲突 {report.get('conflicts', 0)} 项")
        widgets.toast(self, "success", "同步包合并完成", summary)
        self.ctx.notify_data_changed()

    def _on_task_failed(self, which: str, message: str) -> None:
        self._set_busy(False, which)
        if which == "export":
            self.export_status.setText(f"导出失败：{message}")
        else:
            self.import_status.setText(f"导入失败：{message}")
        widgets.toast(self, "error", "操作失败", message)

    # ============================================================ 局域网直传
    def _build_lan_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        server_card = SurfaceCard(padding=18)
        head = QHBoxLayout()
        head.addWidget(card_title("局域网直传服务"))
        self.lan_pill = PillLabel("未开启", "red")
        head.addWidget(self.lan_pill)
        head.addStretch(1)
        self.lan_switch = SwitchButton()
        self.lan_switch.setOnText("已开启")
        self.lan_switch.setOffText("已关闭")
        self.lan_switch.setChecked(False)
        self.lan_switch.checkedChanged.connect(self._toggle_lan)
        head.addWidget(self.lan_switch)
        server_card.body.addLayout(head)
        desc = CaptionLabel("同一 Wi-Fi 下，手机端打开「数据同步 → 局域网直传」自动发现本机，或手动输入下方地址与配对码。"
                            "快照 gzip 压缩 + ETag 复用，只补传缺失戳图并校验 SHA-256。")
        desc.setWordWrap(True)
        server_card.body.addWidget(desc)

        addr_row = QHBoxLayout()
        addr_row.setSpacing(8)
        addr_row.addWidget(BodyLabel("服务地址"))
        self.addr_combo = ComboBox()
        self.addr_combo.setMinimumWidth(210)
        self.addr_combo.currentTextChanged.connect(lambda _: self._update_qr_payload())
        addr_row.addWidget(self.addr_combo)
        self.copy_addr_btn = PushButton(FluentIcon.COPY, "复制")
        self.copy_addr_btn.clicked.connect(self._copy_address)
        addr_row.addWidget(self.copy_addr_btn)
        addr_row.addSpacing(10)
        addr_row.addWidget(BodyLabel("端口"))
        self.port_spin = SpinBox()
        self.port_spin.setRange(1024, 65535)
        self.port_spin.setValue(int(self.ctx.settings.get("lan_port") or lan.DEFAULT_PORT))
        self.port_spin.setFixedWidth(110)
        addr_row.addWidget(self.port_spin)
        addr_row.addStretch(1)
        server_card.body.addLayout(addr_row)

        pin_row = QHBoxLayout()
        pin_row.setSpacing(10)
        pin_row.addWidget(BodyLabel("配对码"))
        self.pin_label = QLabel("— — —")
        self.pin_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.pin_label.setStyleSheet(
            f"font-size: 30px; font-weight: 700; letter-spacing: 6px; color: {theme.palette()['primary']};")
        pin_row.addWidget(self.pin_label)
        self.rotate_pin_btn = PushButton("轮换配对码")
        self.rotate_pin_btn.clicked.connect(self._rotate_pin)
        pin_row.addWidget(self.rotate_pin_btn)
        self.qr_btn = PushButton(FluentIcon.QRCODE, "扫码配对")
        self.qr_btn.clicked.connect(self._show_qr)
        pin_row.addWidget(self.qr_btn)
        self.forget_trust_btn = PushButton("清除信任设备")
        self.forget_trust_btn.clicked.connect(self._clear_trusted)
        pin_row.addWidget(self.forget_trust_btn)
        pin_row.addStretch(1)
        server_card.body.addLayout(pin_row)
        self.lan_hint = CaptionLabel(
            "安全提示：首次连接输入 6 位配对码后，本机会记住该手机（信任密钥仅存哈希），之后手机开热点/同一 Wi-Fi 可免配对码自动同步；"
            "配对码连续输错 5 次锁定 60 秒；可随时清除信任设备。")
        self.lan_hint.setWordWrap(True)
        server_card.body.addWidget(self.lan_hint)
        layout.addWidget(server_card)

        devices_card = SurfaceCard(padding=16)
        devices_card.body.addWidget(card_title("已配对设备"))
        self.devices_layout = QVBoxLayout()
        self.devices_layout.setSpacing(6)
        devices_card.body.addLayout(self.devices_layout)
        self.devices_empty = CaptionLabel("暂无设备连接。")
        devices_card.body.addWidget(self.devices_empty)
        layout.addWidget(devices_card)

        events_card = SurfaceCard(padding=16)
        events_card.body.addWidget(card_title("传输动态"))
        self.events_layout = QVBoxLayout()
        self.events_layout.setSpacing(5)
        events_card.body.addLayout(self.events_layout)
        layout.addWidget(events_card)
        self._set_lan_controls(False)
        return page

    def _on_segment_changed(self) -> None:
        key = self.segment.currentRouteKey()
        self.stack.setCurrentIndex(1 if key == "lan" else 0)

    def _set_lan_controls(self, running: bool) -> None:
        self.port_spin.setEnabled(not running)
        self.rotate_pin_btn.setEnabled(running)
        self.qr_btn.setEnabled(running)
        self.copy_addr_btn.setEnabled(running)
        server = self.ctx.lan_server
        self.forget_trust_btn.setEnabled(bool(running and server and server.trusted_count))

    def _toggle_lan(self, checked: bool) -> None:
        if checked:
            port = int(self.port_spin.value())
            ok, error = self.ctx.start_lan(port)
            if not ok:
                self.lan_switch.blockSignals(True)
                self.lan_switch.setChecked(False)
                self.lan_switch.blockSignals(False)
                widgets.toast(self, "error", "无法开启局域网服务", f"端口 {port} 可能被占用：{error}")
                return
            self.ctx.settings["lan_port"] = port
            self.ctx.save_settings()
        else:
            self.ctx.stop_lan()
        self._refresh_lan_status()
        self.refresh()

    def _rotate_pin(self) -> None:
        if self.ctx.lan_server:
            self.ctx.lan_server.rotate_pin()
            self._refresh_lan_status()
            widgets.toast(self, "success", "已轮换配对码", "临时令牌已失效；已信任设备仍可自动连接")

    def _clear_trusted(self) -> None:
        if not self.ctx.lan_server:
            return
        if not widgets.confirm(self, "清除信任设备", "清除后，所有手机下次连接都需要重新输入电脑端 6 位配对码。确定清除吗？",
                               "清除信任", "取消"):
            return
        self.ctx.lan_server.clear_trusted()
        self._refresh_lan_status()
        widgets.toast(self, "success", "已清除信任设备", "后续连接需要重新输入配对码")

    def _qr_payload(self) -> str:
        host = self.addr_combo.currentText().strip()
        port = self.ctx.lan_server.active_port if self.ctx.lan_server else int(self.port_spin.value())
        pin = self.ctx.lan_server.pin if self.ctx.lan_server else ""
        host = host.replace("http://", "").split(":")[0]
        return f"stampalbum://pair?host={host}&port={port}&pin={pin}"

    def _update_qr_payload(self) -> None:
        pass

    def _show_qr(self) -> None:
        if not self.ctx.lan_server:
            return
        PairQrDialog(self._qr_payload(), self).exec()

    def _copy_address(self) -> None:
        text = self.addr_combo.currentText()
        if text:
            QGuiApplication.clipboard().setText(text)
            widgets.toast(self, "success", "地址已复制", text)

    def _refresh_lan_status(self) -> None:
        server = self.ctx.lan_server
        running = bool(server and server.running)
        self.lan_pill.set_status("运行中" if running else "未开启", "green" if running else "red")
        if running:
            addresses = server.addresses()
            port = server.active_port
            current = self.addr_combo.currentText()
            self.addr_combo.blockSignals(True)
            self.addr_combo.clear()
            for ip in addresses:
                self.addr_combo.addItem(f"http://{ip}:{port}")
            self.addr_combo.blockSignals(False)
            if current in [self.addr_combo.itemText(i) for i in range(self.addr_combo.count())]:
                self.addr_combo.setCurrentText(current)
            self.pin_label.setText(" ".join(server.pin[i:i + 3] for i in range(0, 6, 3)))
            self.rotate_pin_btn.setEnabled(True)
            self.qr_btn.setEnabled(True)
            self.copy_addr_btn.setEnabled(True)
            self.port_spin.setEnabled(False)
        else:
            self.pin_label.setText("— — —")
            if self.addr_combo.count() == 0:
                self.addr_combo.addItem("服务未开启")
            self._set_lan_controls(False)
        if self.lan_switch.isChecked() != running:
            self.lan_switch.blockSignals(True)
            self.lan_switch.setChecked(running)
            self.lan_switch.blockSignals(False)

        # 已配对设备
        while self.devices_layout.count():
            item = self.devices_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        devices = server.paired_devices() if running else []
        self.devices_empty.setVisible(not devices)
        self.forget_trust_btn.setEnabled(bool(running and server and server.trusted_count))
        for device in devices:
            if device.get("trusted"):
                tail = "长期信任 · 免配对码自动连接"
                if device.get("expires_in") is not None:
                    tail += f" · 本次令牌剩余 {int(device['expires_in']) // 60} 分钟"
                row_text = f"📱 {device['name']} · {device.get('ip', '')} · {tail}"
            else:
                minutes = int(device.get("expires_in") or 0) // 60
                row_text = f"📱 {device['name']} · {device.get('ip', '')} · 令牌剩余 {minutes} 分钟"
            row = QLabel(row_text)
            row.setWordWrap(True)
            self.devices_layout.addWidget(row)

        # 传输动态
        events = list(self.ctx.lan_events)[-10:][::-1]
        while self.events_layout.count():
            item = self.events_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not events:
            self.events_layout.addWidget(CaptionLabel("暂无传输记录。"))
        for ts, message in events:
            label = QLabel(f"{ts}  {message}")
            label.setWordWrap(True)
            self.events_layout.addWidget(label)

    # ============================================================ 历史
    def _build_history_section(self):
        card = SurfaceCard(padding=16)
        self.history_title = card_title("同步与传输记录")
        card.body.addWidget(self.history_title)
        self.history_layout = QVBoxLayout()
        self.history_layout.setSpacing(5)
        card.body.addLayout(self.history_layout)
        return card

    def _refresh_history(self, logs) -> None:
        while self.history_layout.count():
            item = self.history_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not logs:
            self.history_layout.addWidget(CaptionLabel("暂无记录。"))
            return
        for entry in logs[:8]:
            kind = entry["Kind"]
            kind_name = {"update": "官网更新", "sync": "同步包", "lan": "局域网", "import": "导入",
                         "edit": "编辑", "backup": "备份"}.get(kind, kind)
            row = QLabel(f"{format_time(entry['Ts'])} · [{kind_name}] {entry['Summary']}")
            row.setWordWrap(True)
            self.history_layout.addWidget(row)

    def shutdown(self) -> None:
        """窗口关闭时调用：停止后台线程等待，局域网由上下文处理。"""
        for thread in (self._task, self._preview_thread):
            if thread and thread.isRunning():
                thread.wait(3000)

    def on_theme_changed(self) -> None:
        self.refresh()