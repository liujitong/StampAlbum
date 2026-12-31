"""网点管理：搜索/筛选/排序、详情侧栏、周营业日程、跑戳与景图戳卡命名、戳图命名。"""
from __future__ import annotations

import hashlib
import io
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QFormLayout, QFrame,
                               QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy,
                               QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, FluentIcon, LineEdit,
                            PrimaryPushButton, PushButton, SearchLineEdit, StrongBodyLabel,
                            SwitchButton, TransparentToolButton)

from .. import backup, captions, repo, schedule, scenes
from ..context import AppContext
from . import theme, widgets
from .dialogs import AddOfficeDialog, ImageViewerDialog
from .widgets import EmptyState, PageHeader, PillLabel, SurfaceCard, card_title


_THUMB_CACHE: "OrderedDict[tuple, QPixmap]" = OrderedDict()
_THUMB_CACHE_LIMIT = 512


def _thumb_pixmap(image: dict, size: int) -> QPixmap:
    """带 LRU 缓存的缩略图：避免每次保存/刷新重复解码大图并卡住界面。"""
    data = image.get("data") or b""
    if not data:
        return QPixmap()
    # 改名不改变图片内容，因此缓存键只与图片身份和内容指纹有关。
    probe = data[:2048] + data[-2048:]
    digest = hashlib.blake2b(probe, digest_size=12).hexdigest()
    key = (image.get("uid") or "", image.get("id") or 0, size, len(data), digest)
    cached = _THUMB_CACHE.get(key)
    if cached is not None:
        _THUMB_CACHE.move_to_end(key)
        return cached
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    buffer.setData(data)
    reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    source = reader.size()
    if source.isValid() and source.width() > 0 and source.height() > 0:
        target = source.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio)
        if target.width() < source.width() or target.height() < source.height():
            # JPEG 等格式可在解码阶段直接降采样，比整张大图解码后再缩放快很多。
            reader.setScaledSize(target)
    qimage = reader.read()
    if qimage.isNull():
        fallback = QPixmap()
        fallback.loadFromData(data)
        if fallback.isNull():
            return QPixmap()
        qimage = fallback.toImage()
    if qimage.width() > size or qimage.height() > size:
        qimage = qimage.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
    pixmap = QPixmap.fromImage(qimage)
    _THUMB_CACHE[key] = pixmap
    while len(_THUMB_CACHE) > _THUMB_CACHE_LIMIT:
        _THUMB_CACHE.popitem(last=False)
    return pixmap


class ClickableLabel(QLabel):
    clicked = Signal()
    rightClicked = Signal()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        elif event.button() == Qt.MouseButton.RightButton:
            self.rightClicked.emit()
        super().mousePressEvent(event)


class WeekScheduleBar(QWidget):
    """周一到周日 7 个醒目色块：绿色营业，红色休息，灰色未知。"""

    def __init__(self, flags: list[int | None], hours: str = "", parent=None):
        super().__init__(parent)
        pal = theme.palette()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(5)
        for label, flag in zip(schedule.DAY_LABELS, flags):
            box = QFrame()
            box.setObjectName("DayScheduleBox")
            box.setMinimumHeight(48)
            if flag == 1:
                fg, bg, border, status = pal["green"], pal["green_soft"], pal["green"], "营业"
            elif flag == 0:
                fg, bg, border, status = pal["red"], pal["red_soft"], pal["red"], "休息"
            else:
                fg, bg, border, status = pal["muted"], pal["surface_alt"], pal["border"], "未知"
            box.setStyleSheet(
                f"QFrame#DayScheduleBox{{background:{bg}; border:1px solid {border}; border-radius:10px;}}"
            )
            box_layout = QVBoxLayout(box)
            box_layout.setContentsMargins(2, 5, 2, 5)
            box_layout.setSpacing(1)
            day_label = QLabel(label)
            day_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            day_label.setStyleSheet(f"color:{fg}; font-size:11px; font-weight:600; background:transparent; border:none;")
            state_label = QLabel(status)
            state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            state_label.setStyleSheet(f"color:{fg}; font-size:12px; font-weight:700; background:transparent; border:none;")
            box_layout.addWidget(day_label)
            box_layout.addWidget(state_label)
            box.setToolTip(f"{label}：{status}" + (f" · {hours}" if hours and flag == 1 else ""))
            row.addWidget(box, 1)
        root.addLayout(row)
        hours_label = CaptionLabel(f"营业时间：{schedule.format_hours_note(hours)}")
        hours_label.setWordWrap(True)
        root.addWidget(hours_label)


class DayToggle(QPushButton):
    """编辑用星期开关：未知(灰) → 营业(绿) → 休息(红) 循环。"""

    def __init__(self, label: str, flag: int | None, parent=None):
        super().__init__(parent)
        self.day_label = label
        self.flag = flag
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(48)
        self.clicked.connect(self._cycle)
        self._render()

    def _cycle(self) -> None:
        self.flag = 1 if self.flag is None else (0 if self.flag == 1 else 1)
        self._render()

    def _render(self) -> None:
        pal = theme.palette()
        if self.flag == 1:
            fg, bg, border, status = pal["green"], pal["green_soft"], pal["green"], "营业"
        elif self.flag == 0:
            fg, bg, border, status = pal["red"], pal["red_soft"], pal["red"], "休息"
        else:
            fg, bg, border, status = pal["muted"], pal["surface_alt"], pal["border"], "未知"
        self.setText(f"{self.day_label}\n{status}")
        self.setStyleSheet(
            f"QPushButton{{background:{bg}; color:{fg}; border:1px solid {border}; border-radius:10px; "
            f"font-size:12px; font-weight:700; padding:4px 2px;}}"
            f"QPushButton:hover{{border:2px solid {fg};}}"
        )


class OfficeEditDialog(QDialog):
    def __init__(self, office, parent=None):
        super().__init__(parent)
        self.office = office
        self.setWindowTitle("编辑网点资料")
        self.setMinimumWidth(600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(16)
        layout.addWidget(widgets.SubtitleLabel("编辑网点资料"))
        layout.addWidget(CaptionLabel("营业日程可点击色块切换：灰=未知 / 绿=营业 / 红=休息；营业时间可随官网更新。"))
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.fields: dict[str, QLineEdit] = {}
        for key, label, value in (
            ("Province", "省份", office["Province"]), ("City", "城市", office["City"]),
            ("County", "区县", office["County"]), ("Sitename", "网点名称", office["Sitename"]),
            ("SiteSuffix", "名称后缀", office["SiteSuffix"]), ("ZipCode", "邮编", office["ZipCode"]),
            ("Address", "地址", office["Address"]), ("Phone", "电话", office["Phone"]),
        ):
            edit = LineEdit()
            edit.setText(str(value or ""))
            edit.setMinimumHeight(34)
            self.fields[key] = edit
            form.addRow(label, edit)
        self.jinrong_combo = ComboBox()
        self.jinrong_combo.addItems(["是", "否"])
        current_jr = (office["Jinrong"] or "").strip()
        self.jinrong_combo.setCurrentText("是" if current_jr in ("是", "1", "true", "True") else "否")
        if current_jr and current_jr not in ("是", "否"):
            self.jinrong_combo.addItem(current_jr)
            self.jinrong_combo.setCurrentText(current_jr)
        form.addRow("金融业务", self.jinrong_combo)
        self.hours_edit = LineEdit()
        self.hours_edit.setPlaceholderText("如 09:00-17:00，可多段：09:00-12:00 13:30-17:30")
        self.hours_edit.setText(str(office["OpenHours"] or ""))
        self.hours_edit.setMinimumHeight(34)
        form.addRow("营业时间", self.hours_edit)
        layout.addLayout(form)
        self.day_toggles: list[DayToggle] = []
        days_row = QHBoxLayout()
        days_row.setSpacing(6)
        initial_flags = schedule.row_flags(office)
        for label, flag in zip(schedule.DAY_LABELS, initial_flags):
            toggle = DayToggle(label, flag)
            self.day_toggles.append(toggle)
            days_row.addWidget(toggle, 1)
        layout.addLayout(days_row)
        layout.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        cancel = PushButton("取消")
        cancel.setMinimumWidth(92)
        cancel.clicked.connect(self.reject)
        ok = PrimaryPushButton("保存")
        ok.setMinimumWidth(108)
        ok.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        layout.addLayout(buttons)

    def open_days(self) -> list[int | None]:
        return [toggle.flag for toggle in self.day_toggles]

    def open_hours(self) -> str:
        return schedule.normalize_hours(self.hours_edit.text())

    def values(self) -> list[str]:
        summary = schedule.summarize(self.open_days(), self.open_hours())
        return [
            self.fields["Province"].text().strip(), self.fields["City"].text().strip(),
            self.fields["County"].text().strip(), self.fields["Sitename"].text().strip(),
            self.fields["SiteSuffix"].text().strip(), self.fields["ZipCode"].text().strip(),
            self.fields["Address"].text().strip(), self.jinrong_combo.currentText().strip(),
            self.fields["Phone"].text().strip(), summary,
        ]


class ImagePickerDialog(QDialog):
    """选择对应戳卡图片：列出本局已上传图片的缩略图与名称，点击即选中。"""

    def __init__(self, images: list[dict], selected_uid: str = "", entry_name: str = "", parent=None):
        super().__init__(parent)
        self.selected_uid: str | None = None
        self.setWindowTitle("选择对应的戳卡图片")
        self.resize(480, 560)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)
        root.addWidget(StrongBodyLabel("选择对应的戳卡图片"))
        subtitle = CaptionLabel(
            f"为「{entry_name.strip()}」选择对应的戳卡图片" if entry_name and entry_name.strip()
            else "选择这一项对应的戳卡图片"
        )
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)
        if not images:
            empty = BodyLabel("还没有戳卡图片。请先关闭本窗口，在页面下方「戳卡图片」中上传或拍照后，再回来选择。")
            empty.setWordWrap(True)
            root.addWidget(empty)
            root.addStretch(1)
            close_btn = PrimaryPushButton("知道了")
            close_btn.clicked.connect(self.reject)
            root.addWidget(close_btn)
            return
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for idx, image in enumerate(images, 1):
            uid = str(image.get("uid") or "")
            name = image.get("name") or captions.UNNAMED_CARD
            current = bool(uid and uid == selected_uid)
            btn = PushButton(f"#{idx}  {name}" + ("  ✓ 当前已选" if current else ""))
            btn.setMinimumHeight(72)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            pixmap = _thumb_pixmap(image, 56)
            if not pixmap.isNull():
                btn.setIcon(QIcon(pixmap))
                btn.setIconSize(QSize(56, 56))
            btn.clicked.connect(lambda _=False, value=uid: self._choose(value))
            layout.addWidget(btn)
        layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)
        footer = QHBoxLayout()
        if selected_uid:
            clear_btn = PushButton("不关联图片（清除选择）")
            clear_btn.clicked.connect(lambda: self._choose(""))
            footer.addWidget(clear_btn)
        footer.addStretch(1)
        cancel_btn = PushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)
        root.addLayout(footer)

    def _choose(self, uid: str) -> None:
        self.selected_uid = uid or ""
        self.accept()


class SceneEditor(QWidget):
    """风景戳/文化日戳手动条目：添加/删除，并为每项选择对应的戳卡图片。

    本局无景戳（Status_jing=2）时整体置灰禁用；旧版自动拆分或手填戳卡名
    在读取时转换为条目，旧文字名保留在 legacy 字段，不丢失。
    """

    changed = Signal()

    def __init__(self, entries: list[dict] | None, images: list[dict] | None = None,
                 disabled: bool = False, resolve_legacy: bool = False, parent=None):
        super().__init__(parent)
        self.images = list(images or [])
        if resolve_legacy:
            self._entries = scenes.resolve_legacy_images(entries or [], self.images)
        else:
            self._entries = scenes.normalize_entries(entries or [])
        self._row_widgets: list[dict] = []
        self._disabled = False
        pal = theme.palette()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 4, 0, 0)
        root.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(StrongBodyLabel("风景戳/文化日戳"))
        self.count_label = CaptionLabel("")
        header.addWidget(self.count_label)
        header.addStretch(1)
        self.add_button = PushButton(FluentIcon.ADD, "添加")
        self.add_button.setToolTip("添加一项风景戳/文化日戳")
        self.add_button.clicked.connect(self.add_entry)
        header.addWidget(self.add_button)
        root.addLayout(header)
        self.hint_label = CaptionLabel("逐项填写风景戳/文化日戳名称，并选择对应的戳卡图片。")
        self.hint_label.setWordWrap(True)
        root.addWidget(self.hint_label)
        self.disabled_label = CaptionLabel("本局无景戳：风景戳/文化日戳已置灰，不可编辑。")
        self.disabled_label.setWordWrap(True)
        self.disabled_label.setStyleSheet(f"color:{pal['muted']};")
        self.disabled_label.setVisible(False)
        root.addWidget(self.disabled_label)
        self.empty_label = CaptionLabel("还没有添加风景戳/文化日戳，点击「添加」逐项填写。")
        self.empty_label.setWordWrap(True)
        root.addWidget(self.empty_label)
        self.rows_container = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_container)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(8)
        root.addWidget(self.rows_container)
        self._rebuild_rows()
        self.set_disabled(disabled)

    def set_disabled(self, disabled: bool) -> None:
        """本局无景戳时置灰并禁止编辑；切回其他状态后恢复。"""
        self._disabled = bool(disabled)
        if self._disabled:
            effect = QGraphicsOpacityEffect(self)
            effect.setOpacity(0.48)
            self.setGraphicsEffect(effect)
            self.setEnabled(False)
        else:
            self.setEnabled(True)
            self.setGraphicsEffect(None)
        self._update_state()

    def is_disabled(self) -> bool:
        return self._disabled

    def _linked_image(self, uid: str):
        if not uid:
            return None
        for idx, image in enumerate(self.images, 1):
            if str(image.get("uid") or "") == uid:
                return idx, image
        return None

    def _clear_rows(self) -> None:
        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self._row_widgets = []

    def _rebuild_rows(self) -> None:
        self._clear_rows()
        pal = theme.palette()
        for index, entry in enumerate(self._entries):
            frame = QFrame()
            frame.setObjectName("SceneEntryRow")
            frame.setStyleSheet(
                f"QFrame#SceneEntryRow{{background:{pal['surface_alt']}; "
                f"border:1px solid {pal['border']}; border-radius:10px;}}"
            )
            body = QVBoxLayout(frame)
            body.setContentsMargins(10, 8, 10, 8)
            body.setSpacing(6)
            top = QHBoxLayout()
            top.setSpacing(6)
            num_label = StrongBodyLabel(f"{index + 1}、")
            num_label.setMinimumWidth(26)
            top.addWidget(num_label)
            name_edit = LineEdit()
            name_edit.setPlaceholderText("景戳名称（如：朱德旧居）")
            name_edit.setText(entry.get("name") or "")
            name_edit.setMinimumHeight(32)
            name_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            name_edit.textChanged.connect(lambda text, i=index: self._on_name_changed(i, text))
            top.addWidget(name_edit, 1)
            delete_btn = TransparentToolButton(FluentIcon.DELETE)
            delete_btn.setToolTip("删除这一项")
            delete_btn.clicked.connect(lambda _=False, i=index: self.remove_entry(i))
            top.addWidget(delete_btn)
            body.addLayout(top)
            picker_btn = PushButton(FluentIcon.PHOTO, "选择对应的戳卡图片")
            picker_btn.setMinimumHeight(34)
            picker_btn.setMinimumWidth(0)
            # 允许按钮随侧栏宽度收缩，避免长戳卡名把整张详情卡撑出横向滚动区
            picker_btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            picker_btn.setToolTip("从本局已上传的戳卡图片中选择对应图片")
            picker_btn.clicked.connect(lambda _=False, i=index: self._open_picker(i))
            body.addWidget(picker_btn)
            legacy_label = CaptionLabel("")
            legacy_label.setWordWrap(True)
            legacy_label.setStyleSheet(f"color:{pal['muted']};")
            legacy_label.setVisible(False)
            body.addWidget(legacy_label)
            self.rows_layout.addWidget(frame)
            self._row_widgets.append({
                "frame": frame, "num_label": num_label, "name_edit": name_edit,
                "delete_btn": delete_btn, "picker_btn": picker_btn, "legacy_label": legacy_label,
            })
        self._refresh_rows()

    def _refresh_rows(self) -> None:
        for index, widgets in enumerate(self._row_widgets):
            if index >= len(self._entries):
                break
            entry = self._entries[index]
            widgets["num_label"].setText(f"{index + 1}、")
            self._render_picker_button(widgets["picker_btn"], entry)
            uid = entry.get("image") or ""
            linked = self._linked_image(uid)
            notes = []
            if entry.get("legacy") and linked is None:
                notes.append(f"旧版戳卡名：{entry['legacy']}")
            if int(entry.get("qty") or 1) > 1:
                notes.append(f"旧版记录：{entry['qty']} 枚")
            if uid and linked is None:
                notes.append("原戳卡图片已删除或未同步，请重新选择")
            elif notes:
                notes.append("请选择对应的戳卡图片")
            legacy_text = " · ".join(notes)
            widgets["legacy_label"].setText(legacy_text)
            widgets["legacy_label"].setVisible(bool(legacy_text))
        self._update_state()

    def _render_picker_button(self, button: PushButton, entry: dict) -> None:
        uid = entry.get("image") or ""
        linked = self._linked_image(uid)
        if linked is None:
            if uid:
                button.setText("戳卡图片已删除，点击重新选择")
                button.setToolTip("原戳卡图片已删除或未同步，请重新选择")
            else:
                button.setText("选择对应的戳卡图片")
                button.setToolTip("从本局已上传的戳卡图片中选择对应图片")
            button.setIcon(FluentIcon.PHOTO)
            button.setIconSize(QSize(18, 18))
            return
        idx, image = linked
        name = image.get("name") or captions.UNNAMED_CARD
        short_name = name if len(name) <= 14 else name[:13] + "…"
        button.setText(f"对应戳卡图片：#{idx} {short_name}")
        button.setToolTip(f"对应戳卡图片：#{idx} {name}")
        thumb = _thumb_pixmap(image, 30)
        if not thumb.isNull():
            button.setIcon(QIcon(thumb))
            button.setIconSize(QSize(30, 30))
        else:
            button.setIcon(FluentIcon.PHOTO)
            button.setIconSize(QSize(18, 18))

    def _update_state(self) -> None:
        count = len(self._entries)
        self.count_label.setText(f"共 {count} 项" if count else "")
        self.empty_label.setVisible(count == 0)
        self.empty_label.setText(
            "本局无景戳，无需填写风景戳/文化日戳。" if self._disabled
            else "还没有添加风景戳/文化日戳，点击「添加」逐项填写。"
        )
        self.hint_label.setVisible(not self._disabled)
        self.disabled_label.setVisible(self._disabled)

    def _on_name_changed(self, index: int, text: str) -> None:
        if self._disabled:
            return
        if 0 <= index < len(self._entries):
            self._entries[index]["name"] = text
            self.changed.emit()

    def add_entry(self) -> None:
        if self._disabled:
            return
        self._entries.append({"name": "", "image": "", "legacy": "", "qty": 1})
        self._rebuild_rows()
        if self._row_widgets:
            self._row_widgets[-1]["name_edit"].setFocus()
        self.changed.emit()

    def remove_entry(self, index: int) -> None:
        if self._disabled or not (0 <= index < len(self._entries)):
            return
        del self._entries[index]
        self._rebuild_rows()
        self.changed.emit()

    def _open_picker(self, index: int) -> None:
        if self._disabled or not (0 <= index < len(self._entries)):
            return
        entry = self._entries[index]
        dialog = ImagePickerDialog(
            self.images, entry.get("image") or "", entry.get("name") or "", self
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_uid is not None:
            self.set_entry_image(index, dialog.selected_uid)

    def set_entry_image(self, index: int, uid: str) -> None:
        if self._disabled or not (0 <= index < len(self._entries)):
            return
        self._entries[index]["image"] = str(uid or "").strip()
        self._refresh_rows()
        self.changed.emit()

    def entries(self) -> list[dict]:
        """返回当前界面的条目（含未保存的名称与选图），空行已丢弃。"""
        if not self._disabled:
            for index, widgets in enumerate(self._row_widgets):
                if index < len(self._entries):
                    self._entries[index]["name"] = widgets["name_edit"].text()
        return scenes.normalize_entries(self._entries)


class OfficesPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("OfficesPage")
        self.page_size = int(ctx.settings.get("page_size") or 20)
        self.offset = 0
        self.total = 0
        self.current_id: int | None = None
        self._rows: list = []
        self._images: list[dict] = []
        self._current_office = None
        self._scene_draft: tuple[int, list[dict]] | None = None
        self.scene_editor = None
        self._loading = False
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(280)
        self._search_timer.timeout.connect(self._reset_and_query)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)

        header = PageHeader("网点管理", "搜索、筛选并维护每一个邮政网点的资料、营业日程与跑戳记录")
        add_btn = PushButton(FluentIcon.ADD, "新增网点")
        add_btn.clicked.connect(self._add_office)
        export_btn = PushButton(FluentIcon.SAVE_AS, "导出 CSV")
        export_btn.clicked.connect(self._export_csv)
        update_btn = PrimaryPushButton(FluentIcon.CLOUD, "官网更新")
        update_btn.clicked.connect(lambda: ctx.navigate("update"))
        header.actions_layout.addWidget(add_btn)
        header.actions_layout.addWidget(export_btn)
        header.actions_layout.addWidget(update_btn)
        root.addWidget(header)

        # ---------------- 筛选区
        filter_card = SurfaceCard(padding=12)
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.search_edit = SearchLineEdit()
        self.search_edit.setPlaceholderText("搜索网点名称 / 地址 / 邮编 / 电话 / 区县")
        self.search_edit.setMinimumWidth(240)
        self.search_edit.textChanged.connect(lambda _: self._search_timer.start())
        self.province_combo = ComboBox()
        self.province_combo.setMinimumWidth(112)
        self.city_combo = ComboBox()
        self.city_combo.setMinimumWidth(104)
        self.county_combo = ComboBox()
        self.county_combo.setMinimumWidth(96)
        self.status_combo = ComboBox()
        self.status_combo.setMinimumWidth(124)
        self.status_combo.addItems([x[0] for x in self.STATUS_OPTIONS])
        self.sort_combo = ComboBox()
        self.sort_combo.addItems(["按编号", "按地区", "按名称", "最近更新"])
        self.fav_check = CheckBox("只看想去")
        reset_btn = TransparentToolButton(FluentIcon.ROTATE)
        reset_btn.setToolTip("重置筛选")
        reset_btn.clicked.connect(self._reset_filters)
        for widget in (self.search_edit, self.province_combo, self.city_combo, self.county_combo,
                       self.status_combo, self.sort_combo, self.fav_check, reset_btn):
            row1.addWidget(widget)
        row1.addStretch(1)
        filter_card.body.addLayout(row1)
        row2 = QHBoxLayout()
        self.count_label = CaptionLabel("共 0 条")
        self.page_label = CaptionLabel("第 1 / 1 页")
        self.prev_btn = PushButton("上一页")
        self.next_btn = PushButton("下一页")
        self.prev_btn.clicked.connect(lambda: self._turn_page(-1))
        self.next_btn.clicked.connect(lambda: self._turn_page(1))
        row2.addWidget(self.count_label)
        row2.addStretch(1)
        row2.addWidget(self.page_label)
        row2.addWidget(self.prev_btn)
        row2.addWidget(self.next_btn)
        filter_card.body.addLayout(row2)
        root.addWidget(filter_card)

        # ---------------- 主体：表格 + 详情
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)
        splitter.setStyleSheet("QSplitter::handle{background: transparent;}")

        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(["想去", "省份", "城市", "区县", "网点名称", "邮编", "地址", "日戳", "景戳", "营业日程"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(False)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.verticalHeader().setDefaultSectionSize(44)
        theme.style_data_view(self.table)
        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header_view.setStretchLastSection(False)
        widths = [44, 72, 72, 72, 146, 78, 150, 50, 50, 116]
        for index, width in enumerate(widths):
            self.table.setColumnWidth(index, width)
        header_view.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        for index in (0, 5, 7, 8):
            item = self.table.horizontalHeaderItem(index)
            if item is not None:
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.itemSelectionChanged.connect(self._on_selection)
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.cellDoubleClicked.connect(lambda row, col: self._open_viewer_for_row(row))
        table_card = SurfaceCard(padding=8)
        table_card.body.setSpacing(0)
        table_card.body.addWidget(self.table)
        splitter.addWidget(table_card)

        detail_scroll = QScrollArea()
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        detail_scroll.setStyleSheet("QScrollArea{background: transparent; border: none;}")
        detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        detail_scroll.setMinimumWidth(430)
        detail_scroll.setMaximumWidth(500)
        self.detail_scroll = detail_scroll
        self.detail_container = QWidget()
        self.detail_container.setObjectName("officeDetailContainer")
        self.detail_container.setStyleSheet("QWidget#officeDetailContainer{background: transparent;}")
        self.detail_layout = QVBoxLayout(self.detail_container)
        self.detail_layout.setContentsMargins(0, 0, 2, 0)
        self.detail_layout.setSpacing(12)
        detail_scroll.setWidget(self.detail_container)
        splitter.addWidget(detail_scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        root.addWidget(splitter, 1)

        self._build_detail_empty()
        self._reload_filters()
        self.connect_filter_signals()
        QTimer.singleShot(0, self.refresh)

    STATUS_OPTIONS = [
        ("全部状态", ""), ("全集（日戳+景戳）", "done"), ("部分完成", "partial"), ("未集", "todo"),
        ("日戳已集", "ri_done"), ("日戳未集", "ri_todo"), ("景戳已集", "jing_done"),
        ("景戳未集", "jing_todo"),
    ]
    SORT_OPTIONS = ["id", "region", "name", "updated"]

    # ------------------------------------------------------------ 筛选
    def _reload_filters(self) -> None:
        conn = self.ctx.connect()
        try:
            provinces = repo.list_provinces(conn)
        finally:
            conn.close()
        current_province = self.province_combo.currentText()
        self.province_combo.blockSignals(True)
        self.province_combo.clear()
        self.province_combo.addItem("全部省份")
        self.province_combo.addItems(provinces)
        if current_province and current_province in provinces:
            self.province_combo.setCurrentText(current_province)
        self.province_combo.blockSignals(False)
        self._reload_cities()

    def _reload_cities(self) -> None:
        province = self._province()
        conn = self.ctx.connect()
        try:
            cities = repo.list_cities(conn, province)
        finally:
            conn.close()
        current = self.city_combo.currentText()
        self.city_combo.blockSignals(True)
        self.city_combo.clear()
        self.city_combo.addItem("全部城市")
        self.city_combo.addItems(cities)
        if current and current in cities:
            self.city_combo.setCurrentText(current)
        self.city_combo.blockSignals(False)
        self._reload_counties()

    def _reload_counties(self) -> None:
        conn = self.ctx.connect()
        try:
            counties = repo.list_counties(conn, self._province(), self._city())
        finally:
            conn.close()
        current = self.county_combo.currentText()
        self.county_combo.blockSignals(True)
        self.county_combo.clear()
        self.county_combo.addItem("全部区县")
        self.county_combo.addItems(counties)
        if current and current in counties:
            self.county_combo.setCurrentText(current)
        self.county_combo.blockSignals(False)

    def _province(self) -> str:
        text = self.province_combo.currentText()
        return "" if text in ("", "全部省份") else text

    def _city(self) -> str:
        text = self.city_combo.currentText()
        return "" if text in ("", "全部城市") else text

    def _county(self) -> str:
        text = self.county_combo.currentText()
        return "" if text in ("", "全部区县") else text

    def _status(self) -> str:
        index = self.status_combo.currentIndex()
        if 0 <= index < len(self.STATUS_OPTIONS):
            return self.STATUS_OPTIONS[index][1]
        return ""

    def _sort(self) -> str:
        return self.SORT_OPTIONS[max(0, self.sort_combo.currentIndex())]

    def _reset_filters(self) -> None:
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self.status_combo.setCurrentIndex(0)
        self.sort_combo.setCurrentIndex(0)
        self.fav_check.setChecked(False)
        self.province_combo.blockSignals(True)
        self.province_combo.setCurrentIndex(0)
        self.province_combo.blockSignals(False)
        self._reload_cities()
        self._reset_and_query()

    def _reset_and_query(self) -> None:
        self.offset = 0
        self.refresh()

    def _turn_page(self, delta: int) -> None:
        new_offset = self.offset + delta * self.page_size
        if 0 <= new_offset < max(self.total, 1):
            self.offset = new_offset
            self.refresh()

    def connect_filter_signals(self) -> None:
        self.province_combo.currentIndexChanged.connect(self._on_province_changed)
        self.city_combo.currentIndexChanged.connect(self._on_city_changed)
        self.county_combo.currentIndexChanged.connect(self._reset_and_query)
        self.status_combo.currentIndexChanged.connect(self._reset_and_query)
        self.sort_combo.currentIndexChanged.connect(self._reset_and_query)
        self.fav_check.stateChanged.connect(self._reset_and_query)

    def _on_province_changed(self) -> None:
        self._reload_cities()
        self._reset_and_query()

    def _on_city_changed(self) -> None:
        self._reload_counties()
        self._reset_and_query()

    # ------------------------------------------------------------ 查询与表格
    def refresh(self) -> None:
        conn = self.ctx.connect()
        try:
            total = repo.count_offices(conn, self.search_edit.text(), self._province(), self._city(),
                                       self._county(), self._status(), self.fav_check.isChecked())
            max_page = max(1, (total + self.page_size - 1) // self.page_size)
            if self.offset >= total and total > 0:
                self.offset = (max_page - 1) * self.page_size
            rows = repo.list_offices(conn, self.search_edit.text(), self._province(), self._city(),
                                     self._county(), self.page_size, self.offset, self._status(),
                                     self.fav_check.isChecked(), self._sort())
        finally:
            conn.close()
        self.total = total
        self._rows = list(rows)
        self._loading = True
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        pal = theme.palette()
        for row_index, row in enumerate(rows):
            ri, jing = row["Status_ri"] or 0, row["Status_jing"] or 0
            flags = schedule.row_flags(row)
            hours = row["OpenHours"] or ""
            day_summary = schedule.summarize(flags, "")
            day_tooltip = schedule.summarize(flags, hours)
            values = [
                "★" if row["Favorite"] else "☆",
                row["Province"] or "", row["City"] or "", row["County"] or "",
                row["Sitename"] or "", row["ZipCode"] or "", row["Address"] or "",
                "已集" if ri == 1 else "未集",
                {0: "未集", 1: "已集", 2: "无景戳"}.get(jing, "未集"),
                day_summary or "未知",
            ]
            for col, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                item.setToolTip(str(text))
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row["ID"])
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    item.setForeground(QColor(pal["amber"] if row["Favorite"] else pal["muted"]))
                if col == 5:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col in (7, 8):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if (col == 7 and ri == 1) or (col == 8 and jing == 1):
                        item.setForeground(QColor(pal["green"]))
                    elif (col == 7 and ri == 0) or (col == 8 and jing == 0):
                        item.setForeground(QColor(pal["red"]))
                    else:
                        item.setForeground(QColor(pal["muted"]))
                if col == 9:
                    known = schedule.flags_known(flags)
                    item.setForeground(QColor(pal["primary"] if known else pal["muted"]))
                    if day_tooltip and day_tooltip != day_summary:
                        item.setToolTip(day_tooltip)
                if col == 4:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(row_index, col, item)
        self._loading = False
        max_page = max(1, (total + self.page_size - 1) // self.page_size)
        current_page = self.offset // self.page_size + 1
        self.count_label.setText(f"共 {total:,} 条 · 每页 {self.page_size} 条 · 已选筛选 {self._status() or '全部'}")
        self.page_label.setText(f"第 {current_page} / {max_page} 页")
        self.prev_btn.setEnabled(self.offset > 0)
        self.next_btn.setEnabled(self.offset + self.page_size < total)
        if self.current_id is not None:
            self.table.blockSignals(True)
            try:
                for row_index, row in enumerate(rows):
                    if row["ID"] == self.current_id:
                        self.table.selectRow(row_index)
                        break
            finally:
                self.table.blockSignals(False)
        self._render_detail()

    def _on_cell_clicked(self, row: int, col: int) -> None:
        if col != 0 or row < 0 or row >= len(self._rows):
            return
        office_id = self._rows[row]["ID"]
        conn = self.ctx.connect()
        try:
            new_state = repo.set_favorite(conn, office_id)
        finally:
            conn.close()
        widgets.toast(self, "success", "已加入想去清单" if new_state else "已移出想去清单")
        self.refresh()
        self._render_detail()
        self.ctx.notify_data_changed()

    def _scroll_detail_top(self) -> None:
        bar = self.detail_scroll.verticalScrollBar() if getattr(self, "detail_scroll", None) is not None else None
        if bar is not None:
            bar.setValue(0)

    def _on_selection(self) -> None:
        if self._loading:
            return
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            if self.current_id is not None:
                self.current_id = None
                self._render_detail()
                QTimer.singleShot(0, self._scroll_detail_top)
            return
        index = rows[0].row()
        if 0 <= index < len(self._rows):
            new_id = self._rows[index]["ID"]
            if new_id == self.current_id:
                return
            self.current_id = new_id
            self._render_detail()
            # 切换网点时详情栏回到顶部，避免停在上一个网点的滚动位置（顶部卡片被截断）
            QTimer.singleShot(0, self._scroll_detail_top)

    # ------------------------------------------------------------ 详情
    def _clear_detail(self) -> None:
        while self.detail_layout.count():
            item = self.detail_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def _build_detail_empty(self) -> None:
        self._clear_detail()
        empty = EmptyState(FluentIcon.DOCUMENT, "选择一个网点", "在左侧列表中点击任意网点，即可查看资料、记录跑戳与上传戳图。")
        empty.setMinimumHeight(320)
        self.detail_layout.addWidget(empty)
        self.detail_layout.addStretch(1)

    def _render_detail(self) -> None:
        if self.current_id is None:
            self._build_detail_empty()
            return
        conn = self.ctx.connect()
        try:
            office = repo.get_office(conn, self.current_id)
            images = repo.list_images(conn, self.current_id) if office else []
        finally:
            conn.close()
        if not office:
            self.current_id = None
            self._current_office = None
            self._images = []
            self._build_detail_empty()
            return
        self._current_office = office
        self._images = [
            {
                "id": row["ID"],
                "uid": row["UID"] or "",
                "data": bytes(row["img"]),
                "name": row["Name"] or "",
                "caption": captions.stamp_caption(
                    row["Name"], office["Sitename"], office["Province"], office["City"],
                    office["County"], office["SiteSuffix"] if "SiteSuffix" in office.keys() else "",
                ),
            }
            for row in images if row["img"] is not None
        ]
        self._clear_detail()
        pal = theme.palette()
        ri, jing = office["Status_ri"] or 0, office["Status_jing"] or 0
        status, kind = repo.status_text(ri, jing)

        card = SurfaceCard(padding=16)
        title_row = QHBoxLayout()
        name_label = StrongBodyLabel(office["Sitename"] or "未命名网点")
        name_label.setWordWrap(True)
        font = name_label.font()
        font.setPixelSize(18)
        font.setBold(True)
        name_label.setFont(font)
        title_row.addWidget(name_label, 1)
        fav_btn = TransparentToolButton(FluentIcon.HEART)
        fav_btn.setToolTip("取消想去" if office["Favorite"] else "加入想去清单")
        if office["Favorite"]:
            fav_btn.setStyleSheet(f"color: {pal['amber']};")
        fav_btn.clicked.connect(self._toggle_favorite)
        title_row.addWidget(fav_btn)
        card.body.addLayout(title_row)
        region = " · ".join(x for x in (office["Province"], office["City"], office["County"]) if x)
        card.body.addWidget(CaptionLabel(region))
        pill_row = QHBoxLayout()
        pill_row.addWidget(PillLabel(status, kind))
        if office["Favorite"]:
            pill_row.addWidget(PillLabel("想去", "amber"))
        if office["SiteSuffix"]:
            pill_row.addWidget(PillLabel(office["SiteSuffix"], "red"))
        pill_row.addStretch(1)
        card.body.addLayout(pill_row)

        form = QFormLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(6)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        for label, value in (("邮编", office["ZipCode"]), ("金融业务", office["Jinrong"]),
                             ("电话", office["Phone"]), ("地址", office["Address"])):
            value_label = BodyLabel(str(value or "—"))
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(CaptionLabel(label), value_label)
        card.body.addLayout(form)

        card.body.addWidget(card_title("营业日程"))
        flags = schedule.row_flags(office)
        hours = office["OpenHours"] or ""
        card.body.addWidget(WeekScheduleBar(flags, hours))
        if not schedule.flags_known(flags) and not hours and office["Time"]:
            legacy = CaptionLabel(f"旧版记录：{office['Time']}")
            legacy.setWordWrap(True)
            card.body.addWidget(legacy)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        edit_btn = PushButton(FluentIcon.EDIT, "编辑资料")
        edit_btn.clicked.connect(self._edit_office)
        delete_btn = PushButton(FluentIcon.DELETE, "删除")
        delete_btn.clicked.connect(self._delete_office)
        action_row.addWidget(edit_btn)
        action_row.addWidget(delete_btn)
        action_row.addStretch(1)
        card.body.addLayout(action_row)
        self.detail_layout.addWidget(card)

        # 跑戳记录
        pm_card = SurfaceCard(padding=16)
        pm_card.body.addWidget(card_title("跑戳记录"))
        ri_switch = SwitchButton()
        ri_switch.setOnText("已收集")
        ri_switch.setOffText("未收集")
        ri_switch.setChecked(ri == 1)
        ri_row = QHBoxLayout()
        ri_row.addWidget(BodyLabel("日戳"))
        ri_row.addStretch(1)
        ri_row.addWidget(ri_switch)
        pm_card.body.addLayout(ri_row)
        jing_combo = ComboBox()
        jing_combo.addItems(["未收集", "已收集", "本局无景戳"])
        jing_combo.setCurrentIndex({0: 0, 1: 1, 2: 2}.get(jing, 0))
        jing_row = QHBoxLayout()
        jing_row.addWidget(BodyLabel("风景戳/文化日戳"))
        jing_row.addStretch(1)
        jing_row.addWidget(jing_combo)
        pm_card.body.addLayout(jing_row)
        note_edit = LineEdit()
        note_edit.setPlaceholderText("备注（如：跑戳日期、戳况）")
        note_edit.setText(office["Note"] or "")
        pm_card.body.addWidget(note_edit)
        uses_draft = self._scene_draft is not None and self._scene_draft[0] == self.current_id
        if self._scene_draft is not None and not uses_draft:
            self._scene_draft = None
        if uses_draft:
            initial_entries = self._scene_draft[1]
            resolve_legacy = False
        else:
            initial_entries = scenes.load_entries(office["JingInformation"] or "", office["JingCards"])
            resolve_legacy = not scenes.is_entry_schema(office["JingCards"])
        scene_editor = SceneEditor(initial_entries, self._images, disabled=(jing == 2),
                                   resolve_legacy=resolve_legacy, parent=self)
        self.scene_editor = scene_editor
        jing_combo.currentIndexChanged.connect(lambda idx: scene_editor.set_disabled(idx == 2))
        scene_editor.changed.connect(
            lambda: setattr(self, "_scene_draft", (self.current_id, scene_editor.entries()))
        )
        pm_card.body.addWidget(scene_editor)
        save_btn = PrimaryPushButton(FluentIcon.SAVE, "保存跑戳记录")
        save_btn.clicked.connect(
            lambda: self._save_postmark(ri_switch, jing_combo, note_edit, office, scene_editor)
        )
        pm_card.body.addWidget(save_btn)
        self.detail_layout.addWidget(pm_card)

        # 戳图
        img_card = SurfaceCard(padding=16)
        img_head = QHBoxLayout()
        img_head.addWidget(card_title(f"戳卡图片（{len(self._images)}）"))
        img_head.addStretch(1)
        add_img_btn = PushButton(FluentIcon.ADD, "添加")
        add_img_btn.clicked.connect(self._add_images)
        img_head.addWidget(add_img_btn)
        img_card.body.addLayout(img_head)
        if not self._images:
            img_card.body.addWidget(CaptionLabel("还没有戳图，点击「添加」上传清晰戳卡，支持多选。"))
        else:
            grid = QGridLayout()
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(8)
            for idx, entry in enumerate(self._images):
                image_id, data, caption = entry["id"], entry["data"], entry["caption"]
                tile = QFrame()
                tile.setObjectName("ImageTile")
                tile.setStyleSheet(
                    f"QFrame#ImageTile{{background:{pal['surface_alt']}; border:1px solid {pal['border']}; border-radius:10px;}}"
                )
                tile_layout = QHBoxLayout(tile)
                tile_layout.setContentsMargins(7, 7, 7, 7)
                tile_layout.setSpacing(8)
                thumb = ClickableLabel()
                thumb.setFixedSize(58, 58)
                thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
                thumb.setStyleSheet(f"border:1px solid {pal['border']}; border-radius:8px; background:{pal['surface']};")
                thumb_pixmap = _thumb_pixmap(entry, 54)
                if not thumb_pixmap.isNull():
                    thumb.setPixmap(thumb_pixmap)
                thumb.setToolTip(f"{caption.card_name}\n{caption.office_name}\n{caption.region}\n点击查看大图 · 右键删除")
                thumb.clicked.connect(lambda i=idx: self._open_viewer(i))
                thumb.rightClicked.connect(lambda i=image_id: self._delete_image(i))
                tile_layout.addWidget(thumb, 0, Qt.AlignmentFlag.AlignTop)
                info = QVBoxLayout()
                info.setSpacing(2)
                name_lbl = BodyLabel(caption.card_name)
                name_lbl.setWordWrap(True)
                name_lbl.setToolTip(caption.card_name)
                font = name_lbl.font()
                font.setBold(True)
                name_lbl.setFont(font)
                office_lbl = CaptionLabel(caption.office_name)
                office_lbl.setWordWrap(True)
                office_lbl.setToolTip(caption.office_name)
                region_lbl = CaptionLabel(caption.region)
                region_lbl.setWordWrap(True)
                region_lbl.setToolTip(caption.region)
                info.addWidget(name_lbl)
                info.addWidget(office_lbl)
                info.addWidget(region_lbl)
                btn_row = QHBoxLayout()
                btn_row.setSpacing(4)
                rename_btn = PushButton("改名")
                rename_btn.setFixedHeight(26)
                rename_btn.setToolTip("修改这张图片的显示名称，例如：日戳 / 风景")
                rename_btn.clicked.connect(lambda _=False, i=image_id, nm=entry["name"]: self._rename_image(i, nm))
                del_btn = PushButton("删除")
                del_btn.setFixedHeight(26)
                del_btn.clicked.connect(lambda _=False, i=image_id: self._delete_image(i))
                btn_row.addWidget(rename_btn)
                btn_row.addWidget(del_btn)
                btn_row.addStretch(1)
                info.addSpacing(2)
                info.addLayout(btn_row)
                tile_layout.addLayout(info, 1)
                grid.addWidget(tile, idx, 0)
            img_card.body.addLayout(grid)
        self.detail_layout.addWidget(img_card)
        self.detail_layout.addStretch(1)

    def _toggle_favorite(self) -> None:
        if self.current_id is None:
            return
        conn = self.ctx.connect()
        try:
            state = repo.set_favorite(conn, self.current_id)
        finally:
            conn.close()
        widgets.toast(self, "success", "已加入想去清单" if state else "已移出想去清单")
        self.refresh()
        self.ctx.notify_data_changed()

    def _save_postmark(self, ri_switch, jing_combo, note_edit, office=None, scene_editor=None) -> None:
        if self.current_id is None:
            return
        valid_uids = {str(img.get("uid")) for img in self._images if img.get("uid")}
        entries = scenes.normalize_entries(
            scene_editor.entries() if scene_editor is not None else [], valid_uids
        )
        jing_text = scenes.entries_info(entries)
        cards_json = scenes.dump_entries(entries)
        conn = self.ctx.connect()
        try:
            repo.save_postmark(
                conn, self.current_id, 1 if ri_switch.isChecked() else 0, note_edit.text().strip(),
                int(jing_combo.currentIndex()), jing_text, jing_cards=cards_json,
            )
            self.ctx.log("edit", f"更新跑戳记录：{self._rows_name()}")
        finally:
            conn.close()
        self._scene_draft = None
        widgets.toast(self, "success", "跑戳记录已保存")
        self.refresh()
        self.ctx.notify_data_changed()

    def _rows_name(self) -> str:
        for row in self._rows:
            if row["ID"] == self.current_id:
                return f"{row['Province'] or ''} {row['County'] or ''} {row['Sitename'] or ''}".strip()
        return f"网点 #{self.current_id}"

    def _add_images(self) -> None:
        if self.current_id is None:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "选择戳卡图片", "", "图片 (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not paths:
            return
        added = 0
        conn = self.ctx.connect()
        try:
            for path in paths:
                try:
                    with open(path, "rb") as handle:
                        data = handle.read()
                    normalized = self._normalize_image(data)
                    if normalized:
                        initial_name = " ".join(Path(path).stem.replace("_", " ").split())[:80]
                        repo.add_image(conn, self.current_id, normalized, name=initial_name)
                        added += 1
                except Exception:
                    continue
            if added:
                self.ctx.log("edit", f"添加戳图 {added} 张：{self._rows_name()}")
        finally:
            conn.close()
        if added:
            widgets.toast(self, "success", f"已添加 {added} 张戳图")
            self.refresh()
            self.ctx.notify_data_changed()
        else:
            widgets.toast(self, "warning", "未能读取所选图片")

    @staticmethod
    def _normalize_image(data: bytes) -> bytes | None:
        try:
            from PIL import Image
            image = Image.open(io.BytesIO(data))
            image.load()
            image.thumbnail((1600, 1600))
            if image.mode in ("RGBA", "LA", "P"):
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.split()[-1])
                image = background
            elif image.mode != "RGB":
                image = image.convert("RGB")
            out = io.BytesIO()
            image.save(out, format="JPEG", quality=86, optimize=True)
            result = out.getvalue()
            return result if len(result) <= 8 * 1024 * 1024 else None
        except Exception:
            return data if len(data) <= 8 * 1024 * 1024 else None

    def _open_viewer(self, index: int) -> None:
        if not self._images:
            return
        payload = [(entry["data"], entry["caption"]) for entry in self._images]
        dialog = ImageViewerDialog(payload, index, self)
        dialog.exec()

    def _open_viewer_for_row(self, row: int) -> None:
        if row < 0 or row >= len(self._rows):
            return
        office_id = self._rows[row]["ID"]
        if self.current_id != office_id:
            self.current_id = office_id
            self._render_detail()
        if self._images:
            self._open_viewer(0)

    def _rename_image(self, image_id: int, current_name: str) -> None:
        new_name, ok = QInputDialog.getText(self, "重命名图片", "图片名称（如：日戳 / 风景 / 纪念戳卡）：",
                                            text=current_name)
        if not ok:
            return
        new_name = " ".join(new_name.split())[:80]
        conn = self.ctx.connect()
        try:
            if repo.rename_image(conn, image_id, new_name):
                self.ctx.log("edit", f"重命名戳图：{new_name or '恢复默认名称'}")
                # 若同步到其他设备，时间戳必须刷新
        finally:
            conn.close()
        widgets.toast(self, "success", "图片名称已更新" if new_name else "已恢复默认名称")
        self.refresh()
        self.ctx.notify_data_changed()

    def _delete_image(self, image_id: int) -> None:
        if not widgets.confirm(self, "删除戳图", "确定删除这张戳图吗？删除会同步到其他设备。", "删除", "取消"):
            return
        conn = self.ctx.connect()
        try:
            repo.delete_image(conn, image_id)
        finally:
            conn.close()
        widgets.toast(self, "success", "戳图已删除")
        self.refresh()
        self.ctx.notify_data_changed()

    def _edit_office(self) -> None:
        if self.current_id is None:
            return
        conn = self.ctx.connect()
        try:
            office = repo.get_office(conn, self.current_id)
        finally:
            conn.close()
        if not office:
            return
        dialog = OfficeEditDialog(office, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            conn = self.ctx.connect()
            try:
                repo.save_office(conn, self.current_id, dialog.values(),
                                 open_days=dialog.open_days(), open_hours=dialog.open_hours())
                self.ctx.log("edit", f"编辑资料：{dialog.values()[3]}")
            finally:
                conn.close()
            widgets.toast(self, "success", "资料已保存")
            self._reload_filters()
            self.refresh()
            self.ctx.notify_data_changed()

    def _delete_office(self) -> None:
        if self.current_id is None:
            return
        if not widgets.confirm(self, "删除网点", "删除后该网点的跑戳记录与戳图也会标记删除，并同步到其他设备。建议先导出备份。",
                               "删除", "取消"):
            return
        conn = self.ctx.connect()
        try:
            repo.delete_office(conn, self.current_id)
        finally:
            conn.close()
        self.current_id = None
        widgets.toast(self, "success", "网点已删除")
        self.refresh()
        self.ctx.notify_data_changed()

    def _add_office(self) -> None:
        dialog = AddOfficeDialog(self, self._province(), self._city(), self._county())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            province, city, county, name = dialog.data()
            conn = self.ctx.connect()
            try:
                new_id = repo.add_office(conn, province, city, county, name)
            finally:
                conn.close()
            widgets.toast(self, "success", "网点已新增")
            self.current_id = new_id
            self._reload_filters()
            self.refresh()
            self.ctx.notify_data_changed()

    def _export_csv(self) -> None:
        default_name = f"网点数据_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "导出 CSV", default_name, "CSV 文件 (*.csv)")
        if not path:
            return
        conn = self.ctx.connect()
        try:
            count = backup.export_csv(conn, path)
        finally:
            conn.close()
        self.ctx.log("sync", f"导出 CSV：{count} 条网点 → {path}")
        widgets.toast(self, "success", f"已导出 {count} 条网点数据")
        self.ctx.notify_data_changed()

    def focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def on_theme_changed(self) -> None:
        self.refresh()