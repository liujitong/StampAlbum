"""对话框与后台任务。"""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QPlainTextEdit, QScrollArea, QVBoxLayout, QWidget,
)

from qfluentwidgets import (
    BodyLabel, CaptionLabel, CheckBox, ComboBox, InfoBar, InfoBarPosition, LineEdit,
    MessageBox, PrimaryPushButton, PushButton, StrongBodyLabel, SubtitleLabel, TextEdit,
    isDarkTheme,
)

from .. import official
from ..official import FIELD_NAMES


def apply_dialog_style(dialog: QDialog) -> None:
    color = "#202020" if isDarkTheme() else "#F7F7F7"
    dialog.setStyleSheet(f"QDialog {{ background-color: {color}; }}")


def toast(parent: QWidget, kind: str, title: str, content: str = "") -> None:
    method = getattr(InfoBar, kind, InfoBar.info)
    method(title, content, parent=parent, position=InfoBarPosition.TOP_RIGHT, duration=2600)


def ask(parent: QWidget, title: str, content: str, yes: str = "确定", no: str = "取消") -> bool:
    box = MessageBox(title, content, parent)
    box.yesButton.setText(yes)
    box.cancelButton.setText(no)
    return box.exec() == QDialog.DialogCode.Accepted


class FetchSingleWorker(QThread):
    success = Signal(object)
    failed = Signal(str)
    log = Signal(str)

    def __init__(self, province: str, city: str, county: str, sitename: str, parent=None):
        super().__init__(parent)
        self.province = province
        self.city = city
        self.county = county
        self.sitename = sitename

    def run(self):
        try:
            item = official.fetch_single(
                self.province, self.city, self.county, self.sitename, log=self.log.emit
            )
            self.success.emit(item)
        except Exception as exc:
            self.failed.emit(str(exc))


class ImportWorker(QThread):
    log = Signal(str)
    progress = Signal(int, int)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, db_path: str, regions: list[tuple[str, str, str]], parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.regions = regions
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            stats = official.import_regions(
                self.db_path, self.regions, self.log.emit,
                progress=lambda i, n: self.progress.emit(i, n),
                should_stop=lambda: self._stop,
            )
            self.done.emit(stats)
        except Exception as exc:
            self.failed.emit(str(exc))


class ImportWebDialog(QDialog):
    def __init__(self, db_path: str, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.worker: Optional[ImportWorker] = None
        self.setWindowTitle("从官网导入新网点")
        self.resize(760, 640)
        apply_dialog_style(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)
        layout.addWidget(SubtitleLabel("从官网导入新网点", self))
        hint = CaptionLabel(
            "每行格式：省 市 县（空格分隔，可只写省或省市）。输入 # 结束。\n"
            "注意：如果系统中已存在该县，则跳过该县，不重复导入。", self)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.text_edit = TextEdit(self)
        self.text_edit.setPlaceholderText("江西省\n江西省 南昌市\n江西省 南昌市 东湖区\n#")
        self.text_edit.setFixedHeight(150)
        layout.addWidget(self.text_edit)

        self.progress_label = CaptionLabel("等待开始", self)
        layout.addWidget(self.progress_label)

        self.log_view = QPlainTextEdit(self)
        self.log_view.setReadOnly(True)
        self.log_view.setPlaceholderText("导入日志")
        self.log_view.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; font-size: 12px;")
        layout.addWidget(self.log_view, 1)

        buttons = QHBoxLayout()
        self.start_btn = PrimaryPushButton("开始导入", self)
        self.stop_btn = PushButton("停止", self)
        self.close_btn = PushButton("关闭", self)
        self.stop_btn.setEnabled(False)
        buttons.addWidget(self.start_btn)
        buttons.addWidget(self.stop_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.close_btn)
        layout.addLayout(buttons)

        self.start_btn.clicked.connect(self.start_import)
        self.stop_btn.clicked.connect(self.stop_import)
        self.close_btn.clicked.connect(self.close)

    def log(self, message: str) -> None:
        self.log_view.appendPlainText(message)
        bar = self.log_view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def start_import(self):
        if self.worker and self.worker.isRunning():
            return
        text = self.text_edit.toPlainText().strip()
        if not text:
            toast(self, "warning", "请输入要导入的地区")
            return
        regions = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line == "#":
                continue
            parts = line.split()
            if parts:
                regions.append((
                    parts[0],
                    parts[1] if len(parts) >= 2 else "",
                    parts[2] if len(parts) >= 3 else "",
                ))
        if not regions:
            toast(self, "warning", "请输入有效的地区格式")
            return

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.close_btn.setEnabled(False)
        self.log_view.clear()
        self.worker = ImportWorker(self.db_path, regions, self)
        self.worker.log.connect(self.log)
        self.worker.progress.connect(lambda i, n: self.progress_label.setText(f"正在处理 {i} / {n}"))
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def stop_import(self):
        if self.worker:
            self.worker.stop()
            self.stop_btn.setEnabled(False)
            self.progress_label.setText("正在停止…")

    def on_done(self, stats: dict):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.close_btn.setEnabled(True)
        self.progress_label.setText(f"完成：新增 {stats.get('imported', 0)} 条，跳过 {stats.get('skipped', 0)} 条")
        parent = self.parent()
        if parent and hasattr(parent, "refresh_table"):
            parent.refresh_table()
        toast(self, "success", "导入完成", f"新增 {stats.get('imported', 0)} 条网点数据")

    def on_failed(self, message: str):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.close_btn.setEnabled(True)
        self.progress_label.setText("导入失败")
        toast(self, "error", "导入失败", message)

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            toast(self, "warning", "导入正在进行", "请先点击“停止”，等待当前请求结束")
            event.ignore()
            return
        super().closeEvent(event)


class AddOfficeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新增邮局")
        self.resize(420, 300)
        apply_dialog_style(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(SubtitleLabel("新增邮局", self))
        form = QFormLayout()
        form.setSpacing(10)
        self.province = LineEdit(self)
        self.city = LineEdit(self)
        self.county = LineEdit(self)
        self.sitename = LineEdit(self)
        form.addRow(BodyLabel("省", self), self.province)
        form.addRow(BodyLabel("市", self), self.city)
        form.addRow(BodyLabel("县", self), self.county)
        form.addRow(BodyLabel("网点名称", self), self.sitename)
        layout.addLayout(form)
        layout.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.button(QDialogButtonBox.Ok).setText("新增")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, str, str, str]:
        return (
            self.province.text().strip(), self.city.text().strip(),
            self.county.text().strip(), self.sitename.text().strip(),
        )


class SelectFieldsDialog(QDialog):
    def __init__(self, differences: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择要更新的字段")
        self.resize(520, 360)
        apply_dialog_style(self)
        self.checkboxes: list[tuple[str, CheckBox]] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(SubtitleLabel("选择要更新的字段", self))
        for diff in differences:
            box = CheckBox(f"{diff['field']}: {diff['current']} → {diff['official']}", self)
            box.setChecked(True)
            layout.addWidget(box)
            self.checkboxes.append((diff["key"], box))
        layout.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.button(QDialogButtonBox.Ok).setText("更新选中项")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected(self) -> list[str]:
        return [key for key, box in self.checkboxes if box.isChecked()]


class CompareDialog(QDialog):
    def __init__(self, differences: list[dict], official_data: dict, current_data: dict,
                 apply_callback: Callable[[list[str]], None], parent=None):
        super().__init__(parent)
        self.differences = differences
        self.official_data = official_data
        self.current_data = current_data
        self.apply_callback = apply_callback
        self.setWindowTitle("与官网数据对比")
        self.resize(760, 460)
        apply_dialog_style(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)
        layout.addWidget(SubtitleLabel("字段对比", self))
        layout.addWidget(CaptionLabel("以下字段与官网不一致，请选择更新方式。", self))

        from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView
        table = QTableWidget(len(differences), 3, self)
        table.setHorizontalHeaderLabels(["字段", "当前值", "官网值"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for row, diff in enumerate(differences):
            table.setItem(row, 0, QTableWidgetItem(diff["field"]))
            table.setItem(row, 1, QTableWidgetItem(diff["current"]))
            table.setItem(row, 2, QTableWidgetItem(diff["official"]))
        layout.addWidget(table, 1)

        buttons = QHBoxLayout()
        all_btn = PrimaryPushButton("全部更新", self)
        some_btn = PushButton("选择更新", self)
        cancel_btn = PushButton("取消", self)
        buttons.addWidget(all_btn)
        buttons.addWidget(some_btn)
        buttons.addStretch(1)
        buttons.addWidget(cancel_btn)
        layout.addLayout(buttons)

        all_btn.clicked.connect(lambda: self._apply(list(FIELD_NAMES.keys())))
        some_btn.clicked.connect(self._choose)
        cancel_btn.clicked.connect(self.reject)

    def _apply(self, keys: list[str]):
        keys = [key for key in keys if key in self.official_data]
        if keys:
            self.apply_callback(keys)
        self.accept()

    def _choose(self):
        dialog = SelectFieldsDialog(self.differences, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._apply(dialog.selected())


class ImageViewer(QDialog):
    def __init__(self, pixmap: QPixmap, info: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{info.get('sitename', '戳记图片')} - 戳记图片")
        self.resize(1000, 820)
        apply_dialog_style(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)

        form = QFormLayout()
        form.addRow(BodyLabel("省", self), BodyLabel(info.get("province") or "-", self))
        form.addRow(BodyLabel("市", self), BodyLabel(info.get("city") or "-", self))
        form.addRow(BodyLabel("县", self), BodyLabel(info.get("county") or "-", self))
        form.addRow(BodyLabel("网点名称", self), BodyLabel(info.get("sitename") or "-", self))
        layout.addLayout(form)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if not pixmap.isNull():
            screen = self.screen()
            if screen:
                size = screen.availableGeometry().size()
                pixmap = pixmap.scaled(size.width() - 160, size.height() - 260,
                                       Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
            self.image_label.setPixmap(pixmap)
        else:
            self.image_label.setText("图片加载失败")
        self.scroll.setWidget(self.image_label)
        layout.addWidget(self.scroll, 1)

        buttons = QHBoxLayout()
        self.full_btn = PushButton("全屏查看", self)
        close_btn = PrimaryPushButton("关闭", self)
        buttons.addWidget(self.full_btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)
        self.full_btn.clicked.connect(self.toggle_fullscreen)
        close_btn.clicked.connect(self.close)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.resize(1000, 820)
            self.full_btn.setText("全屏查看")
        else:
            self.showFullScreen()
            self.full_btn.setText("退出全屏")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self.toggle_fullscreen()
        elif event.key() == Qt.Key.Key_F11:
            self.toggle_fullscreen()
        elif event.key() == Qt.Key.Key_Q:
            self.close()
        super().keyPressEvent(event)
