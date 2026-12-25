"""弹窗集合：新增网点、图片查看器（缩放/旋转/翻页）、二维码配对、同步预览。"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QVBoxLayout)
from qfluentwidgets import (BodyLabel, CaptionLabel, ComboBox, FluentIcon, PrimaryPushButton,
                            PushButton, StrongBodyLabel, SubtitleLabel, TransparentToolButton)

from .. import captions, regions
from ..captions import StampCaption
from . import theme, widgets

DIALOG_MARGIN_H = 26
DIALOG_MARGIN_V = 22
DIALOG_SPACING = 14
FIELD_LABEL_WIDTH = 86
BUTTON_WIDTH = 96


def _form_layout() -> QFormLayout:
    form = QFormLayout()
    form.setContentsMargins(0, 4, 0, 0)
    form.setHorizontalSpacing(14)
    form.setVerticalSpacing(12)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form


def _dialog_footer(layout: QVBoxLayout, cancel_text: str | None, ok_text: str,
                   cancel_handler=None, ok_handler=None):
    buttons = QHBoxLayout()
    buttons.setSpacing(10)
    buttons.addStretch(1)
    cancel = None
    if cancel_text:
        cancel = PushButton(cancel_text)
        cancel.setFixedWidth(BUTTON_WIDTH)
        if cancel_handler is not None:
            cancel.clicked.connect(cancel_handler)
        buttons.addWidget(cancel)
    ok = PrimaryPushButton(ok_text)
    ok.setMinimumWidth(BUTTON_WIDTH + 14)
    if ok_handler is not None:
        ok.clicked.connect(ok_handler)
    buttons.addWidget(ok)
    layout.addSpacing(2)
    layout.addLayout(buttons)
    return cancel, ok


class AddOfficeDialog(QDialog):
    def __init__(self, parent=None, province: str = "", city: str = "", county: str = ""):
        super().__init__(parent)
        self.setWindowTitle("新增网点")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(DIALOG_MARGIN_H, DIALOG_MARGIN_V, DIALOG_MARGIN_H, DIALOG_MARGIN_V - 4)
        layout.setSpacing(DIALOG_SPACING)
        layout.addWidget(SubtitleLabel("新增网点"))
        intro = CaptionLabel("手动补充官网暂未收录的网点，保存后会生成跨设备唯一标识。")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = _form_layout()
        self.province_combo = ComboBox()
        provinces = regions.province_names() or []
        self.province_combo.addItems(provinces)
        if province and province in provinces:
            self.province_combo.setCurrentText(province)
        elif province:
            self.province_combo.addItem(province)
            self.province_combo.setCurrentText(province)
        self.city_edit = QLineEdit(city)
        self.city_edit.setPlaceholderText("如：南昌市")
        self.county_edit = QLineEdit(county)
        self.county_edit.setPlaceholderText("如：东湖区")
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("如：公园邮政所")
        for edit in (self.city_edit, self.county_edit, self.name_edit):
            edit.setMinimumHeight(34)
        self.province_combo.setMinimumHeight(34)
        form.addRow("省份", self.province_combo)
        form.addRow("城市", self.city_edit)
        form.addRow("区县", self.county_edit)
        form.addRow("网点名称", self.name_edit)
        layout.addLayout(form)
        self.error_label = CaptionLabel(" ")
        self.error_label.setStyleSheet(f"color: {theme.palette()['red']};")
        self.error_label.setMinimumHeight(18)
        layout.addWidget(self.error_label)
        _dialog_footer(layout, "取消", "保存", self.reject, self._validate)

    def _validate(self) -> None:
        if not self.name_edit.text().strip():
            self.error_label.setText("请填写网点名称")
            self.name_edit.setFocus()
            return
        if not self.province_combo.currentText().strip():
            self.error_label.setText("请选择省份")
            self.province_combo.setFocus()
            return
        self.accept()

    def data(self) -> tuple[str, str, str, str]:
        return (self.province_combo.currentText().strip(), self.city_edit.text().strip(),
                self.county_edit.text().strip(), self.name_edit.text().strip())


class ImageViewerDialog(QDialog):
    def __init__(self, images: list[tuple[bytes, object]], start_index: int = 0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("戳卡查看")
        self.resize(920, 720)
        self._images = images
        self._index = max(0, min(start_index, len(images) - 1)) if images else 0
        self._zoom = 1.0
        self._rotation = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.caption_box = QVBoxLayout()
        self.caption_box.setSpacing(1)
        self.caption = StrongBodyLabel("")
        self.office_caption = BodyLabel("")
        self.region_caption = CaptionLabel("")
        for label in (self.caption, self.office_caption, self.region_caption):
            label.setWordWrap(True)
            self.caption_box.addWidget(label)
        top.addLayout(self.caption_box, 1)
        for icon, tip, handler in [
            (FluentIcon.ZOOM_OUT, "缩小", lambda: self._change_zoom(0.85)),
            (FluentIcon.ZOOM_IN, "放大", lambda: self._change_zoom(1.18)),
            (FluentIcon.ROTATE, "旋转", self._rotate),
            (FluentIcon.SAVE_AS, "另存为", self._save_as),
        ]:
            btn = TransparentToolButton(icon)
            btn.setFixedSize(36, 36)
            btn.setToolTip(tip)
            btn.clicked.connect(handler)
            top.addWidget(btn)
        layout.addLayout(top)
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumSize(400, 360)
        self.image_label.setStyleSheet(f"background: {theme.palette()['surface_alt']}; border-radius: 12px;")
        layout.addWidget(self.image_label, 1)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.prev_btn = PushButton("上一张")
        self.next_btn = PushButton("下一张")
        self.prev_btn.setFixedWidth(BUTTON_WIDTH)
        self.next_btn.setFixedWidth(BUTTON_WIDTH)
        self.prev_btn.clicked.connect(lambda: self._step(-1))
        self.next_btn.clicked.connect(lambda: self._step(1))
        self.counter = CaptionLabel("")
        self.counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.counter.setMinimumWidth(64)
        bottom.addWidget(self.prev_btn)
        bottom.addWidget(self.next_btn)
        bottom.addStretch(1)
        bottom.addWidget(self.counter)
        bottom.addStretch(1)
        close_btn = PrimaryPushButton("关闭")
        close_btn.setFixedWidth(BUTTON_WIDTH)
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        layout.addLayout(bottom)
        self._render()

    def _current_pixmap(self) -> QPixmap:
        if not self._images:
            return QPixmap()
        data, _ = self._images[self._index]
        pixmap = QPixmap()
        pixmap.loadFromData(data)
        if self._rotation:
            pixmap = pixmap.transformed(
                __import__("PySide6.QtGui", fromlist=["QTransform"]).QTransform().rotate(self._rotation),
                Qt.TransformationMode.SmoothTransformation)
        return pixmap

    @staticmethod
    def _caption_lines(value: object) -> tuple[str, str, str]:
        """兼容旧版单行标题，同时支持新版三行 StampCaption。"""
        if isinstance(value, StampCaption):
            return value.lines
        if isinstance(value, (tuple, list)):
            parts = [str(part or "").strip() for part in value]
            parts += [""] * max(0, 3 - len(parts))
            return parts[0] or captions.UNNAMED_CARD, parts[1], parts[2]
        text = str(value or "").strip()
        return (text or captions.UNNAMED_CARD), "", ""

    def _render(self) -> None:
        if not self._images:
            self.caption.setText("暂无图片")
            self.office_caption.setVisible(False)
            self.region_caption.setVisible(False)
            self.counter.setText("0 / 0")
            return
        _, raw_caption = self._images[self._index]
        line1, line2, line3 = self._caption_lines(raw_caption)
        self.caption.setText(line1)
        self.office_caption.setText(line2)
        self.office_caption.setVisible(bool(line2))
        self.region_caption.setText(line3)
        self.region_caption.setVisible(bool(line3))
        for label, text in ((self.caption, line1), (self.office_caption, line2), (self.region_caption, line3)):
            label.setToolTip(text)
        self.counter.setText(f"{self._index + 1} / {len(self._images)}")
        self.prev_btn.setEnabled(self._index > 0)
        self.next_btn.setEnabled(self._index < len(self._images) - 1)
        base = self._current_pixmap()
        if base.isNull():
            self.image_label.setText("无法解码该图片")
            return
        target = self.image_label.size()
        scaled = base.scaled(max(100, int(target.width() * self._zoom)),
                             max(100, int(target.height() * self._zoom)),
                             Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.image_label.setPixmap(scaled)

    def _change_zoom(self, factor: float) -> None:
        self._zoom = max(0.2, min(6.0, self._zoom * factor))
        self._render()

    def _rotate(self) -> None:
        self._rotation = (self._rotation + 90) % 360
        self._render()

    def _step(self, delta: int) -> None:
        new_index = self._index + delta
        if 0 <= new_index < len(self._images):
            self._index = new_index
            self._zoom = 1.0
            self._rotation = 0
            self._render()

    def _save_as(self) -> None:
        if not self._images:
            return
        data, raw_caption = self._images[self._index]
        safe = captions.caption_filename(raw_caption)
        path, _ = QFileDialog.getSaveFileName(self, "保存图片", f"{safe}.png", "图片 (*.jpg *.png)")
        if path:
            Path(path).write_bytes(data)

    def wheelEvent(self, event):  # noqa: N802
        if event.angleDelta().y() > 0:
            self._change_zoom(1.12)
        elif event.angleDelta().y() < 0:
            self._change_zoom(1 / 1.12)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Left:
            self._step(-1)
        elif event.key() == Qt.Key.Key_Right:
            self._step(1)
        elif event.key() == Qt.Key.Key_Escape:
            self.accept()
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._render()


def make_qr_pixmap(text: str, size: int = 220) -> QPixmap | None:
    try:
        import qrcode
        qr = qrcode.QRCode(border=2, box_size=6)
        qr.add_data(text)
        qr.make(fit=True)
        image = qr.make_image(fill_color="#0F2E26", back_color="white")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        pixmap = QPixmap()
        pixmap.loadFromData(buffer.getvalue())
        return pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.FastTransformation)
    except Exception:
        return None


class PairQrDialog(QDialog):
    def __init__(self, payload: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("扫码配对")
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(DIALOG_MARGIN_H, DIALOG_MARGIN_V, DIALOG_MARGIN_H, DIALOG_MARGIN_V - 4)
        layout.setSpacing(DIALOG_SPACING)
        layout.addWidget(SubtitleLabel("手机扫码配对"))
        hint = CaptionLabel("在手机端「数据同步 → 局域网直传」中输入下方地址与配对码；\n二维码包含相同的连接信息，可复制保存。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        qr_label = QLabel()
        qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_label.setMinimumHeight(248)
        pixmap = make_qr_pixmap(payload, 240)
        if pixmap is not None:
            qr_label.setPixmap(pixmap)
        else:
            qr_label.setText("（当前环境未安装二维码库，请手动输入地址与配对码）")
            qr_label.setWordWrap(True)
        layout.addWidget(qr_label)
        self.payload_label = CaptionLabel(payload)
        self.payload_label.setWordWrap(True)
        self.payload_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.payload_label)
        _dialog_footer(layout, None, "完成", None, self.accept)


class SyncPreviewDialog(QDialog):
    def __init__(self, report: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("导入预览")
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(DIALOG_MARGIN_H, DIALOG_MARGIN_V, DIALOG_MARGIN_H, DIALOG_MARGIN_V - 4)
        layout.setSpacing(DIALOG_SPACING)
        manifest = report.get("manifest") or {}
        layout.addWidget(SubtitleLabel("同步包预览"))
        source = CaptionLabel(
            f"来自 {manifest.get('device_name') or '未知设备'} · 导出于 {widgets.format_time(manifest.get('exported_at', ''))}"
            f" · 格式 v{manifest.get('version', '?')}"
            + (" · 增量包" if manifest.get("incremental_since") else "")
        )
        source.setWordWrap(True)
        layout.addWidget(source)
        grid = QFormLayout()
        grid.setContentsMargins(0, 4, 0, 4)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for title, block in (("网点", report.get("offices", {})), ("跑戳记录", report.get("postmarks", {})),
                             ("戳图", report.get("images", {}))):
            grid.addRow(f"{title}：", BodyLabel(
                f"新增 {block.get('added', 0)} · 更新 {block.get('updated', 0)} · "
                f"删除 {block.get('deleted', 0)} · 跳过 {block.get('skipped', 0)}"
            ))
        conflicts = report.get("conflicts", 0)
        resolved = report.get("conflicts_resolved", 0)
        grid.addRow("同时刻冲突：", BodyLabel(f"{conflicts} 项（按设备号确定性裁决 {resolved} 项）"))
        layout.addLayout(grid)
        note = CaptionLabel("确认后将先自动备份当前数据库，再在一个事务内完成合并；失败会自动回滚。")
        note.setWordWrap(True)
        layout.addWidget(note)
        _dialog_footer(layout, "取消", "确认合并", self.reject, self.accept)