"""戳卡画廊：瀑布流缩略图，支持搜索、分页加载与大图查看。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, FlowLayout, PrimaryPushButton, PushButton,
                            SearchLineEdit, StrongBodyLabel, TransparentToolButton)

from .. import captions, repo
from ..captions import StampCaption
from ..context import AppContext
from . import theme
from .dialogs import ImageViewerDialog
from .widgets import PageHeader, SurfaceCard, card_title


class GalleryCard(QFrame):
    """戳卡卡片：固定三行文案（戳卡名称 / 网点全称 / 省·市·县），按宽度自动换行。"""
    clicked = Signal(int)
    CARD_WIDTH = 224
    INNER_WIDTH = 200
    THUMB_HEIGHT = 172

    def __init__(self, data: bytes, caption: StampCaption, parent=None):
        super().__init__(parent)
        if not isinstance(caption, StampCaption):
            caption = StampCaption(*caption)
        self.caption = caption
        self.setFixedWidth(self.CARD_WIDTH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        pal = theme.palette()
        self.setStyleSheet(f"GalleryCard{{background:{pal['surface']}; border:1px solid {pal['border']}; border-radius:14px;}}"
                           f"GalleryCard:hover{{border:1px solid {pal['primary']};}}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 11, 11, 11)
        layout.setSpacing(0)
        thumb = QLabel()
        thumb.setFixedSize(self.INNER_WIDTH, self.THUMB_HEIGHT)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb.setStyleSheet(f"background: {pal['surface_alt']}; border-radius: 10px;")
        pixmap = QPixmap()
        pixmap.loadFromData(data)
        if not pixmap.isNull():
            thumb.setPixmap(pixmap.scaled(self.INNER_WIDTH, self.THUMB_HEIGHT,
                                          Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(thumb)
        layout.addSpacing(7)
        self.name_label = StrongBodyLabel(caption.card_name)
        self.office_label = BodyLabel(caption.office_name)
        self.region_label = CaptionLabel(caption.region)
        for label, text in ((self.name_label, caption.card_name),
                            (self.office_label, caption.office_name),
                            (self.region_label, caption.region)):
            label.setWordWrap(True)
            label.setFixedWidth(self.INNER_WIDTH)
            label.setToolTip(text)
        layout.addWidget(self.name_label)
        layout.addSpacing(2)
        layout.addWidget(self.office_label)
        layout.addSpacing(2)
        layout.addWidget(self.region_label)
        self._fit_height()

    def _fit_height(self) -> None:
        """按当前字体与行宽计算每行所需高度，保证三行完整显示（含高 DPI / 大字体）。"""
        self.ensurePolished()
        heights: list[int] = []
        for label in (self.name_label, self.office_label, self.region_label):
            label.ensurePolished()
            height = label.heightForWidth(self.INNER_WIDTH)
            if height <= 0:
                height = label.sizeHint().height()
            height = max(height, label.fontMetrics().height()) + 2
            label.setFixedHeight(height)
            heights.append(height)
        total = 11 + self.THUMB_HEIGHT + 7 + heights[0] + 2 + heights[1] + 2 + heights[2] + 11
        self.setFixedHeight(total)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(1)
        super().mousePressEvent(event)


class GalleryPage(QWidget):
    PAGE = 48

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("GalleryPage")
        self._offset = 0
        self._total = 0
        self._cards: list[QWidget] = []
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(320)
        self._search_timer.timeout.connect(self._reset)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)
        header = PageHeader("戳卡画廊", "收藏的每一张戳卡，都是跑戳路上的纪念")
        self.count_label = CaptionLabel("共 0 张")
        self.search_edit = SearchLineEdit()
        self.search_edit.setPlaceholderText("按图片名称 / 网点 / 区县 / 省份搜索戳卡")
        self.search_edit.setMinimumWidth(220)
        self.search_edit.textChanged.connect(lambda _: self._search_timer.start())
        header.actions_layout.addWidget(self.search_edit)
        header.actions_layout.addWidget(self.count_label)
        root.addWidget(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea{background: transparent; border: none;}")
        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.flow = FlowLayout(self.container, needAni=False)
        self.flow.setContentsMargins(2, 2, 2, 2)
        self.flow.setHorizontalSpacing(14)
        self.flow.setVerticalSpacing(14)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        bottom = QHBoxLayout()
        self.empty_label = CaptionLabel("还没有戳卡图片，可在「网点管理」中为网点添加戳图。")
        self.load_more_btn = PushButton("加载更多")
        self.load_more_btn.clicked.connect(self._load_more)
        bottom.addWidget(self.empty_label)
        bottom.addStretch(1)
        bottom.addWidget(self.load_more_btn)
        root.addLayout(bottom)
        QTimer.singleShot(0, self._reset)

    def _reset(self):
        old_container = self.container
        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.flow = FlowLayout(self.container, needAni=False)
        self.flow.setContentsMargins(2, 2, 2, 2)
        self.flow.setHorizontalSpacing(14)
        self.flow.setVerticalSpacing(14)
        self.scroll.setWidget(self.container)
        self._cards.clear()
        self._offset = 0
        conn = self.ctx.connect()
        try:
            self._total = repo.gallery_count(conn, self.search_edit.text())
        finally:
            conn.close()
        self.count_label.setText(f"共 {self._total:,} 张")
        self._load_more(first=True)

    def _load_more(self, first: bool = False):
        conn = self.ctx.connect()
        try:
            rows = repo.gallery_page(conn, self.PAGE, self._offset, self.search_edit.text())
        finally:
            conn.close()
        for row in rows:
            data = bytes(row["img"]) if row["img"] is not None else b""
            caption = captions.caption_from_row(row)
            card = GalleryCard(data, caption)
            card.clicked.connect(lambda _=1, oid=row["post_id"], iid=row["ID"]: self._open_viewer(oid, iid))
            self.flow.addWidget(card)
            self._cards.append(card)
        self._offset += len(rows)
        self.load_more_btn.setVisible(self._offset < self._total)
        self.empty_label.setVisible(self._total == 0)
        self.count_label.setText(f"共 {self._total:,} 张 · 已显示 {self._offset:,} 张")

    def _open_viewer(self, office_id: int, image_id: int):
        conn = self.ctx.connect()
        try:
            office = repo.get_office(conn, office_id)
            images = repo.list_images(conn, office_id)
        finally:
            conn.close()
        payload = []
        start = 0
        for row in images:
            if row["img"] is None:
                continue
            if row["ID"] == image_id:
                start = len(payload)
            if office is not None:
                caption = captions.stamp_caption(
                    row["Name"], office["Sitename"], office["Province"], office["City"],
                    office["County"], office["SiteSuffix"] if "SiteSuffix" in office.keys() else "",
                )
            else:
                caption = captions.stamp_caption(row["Name"])
            payload.append((bytes(row["img"]), caption))
        if payload:
            ImageViewerDialog(payload, start, self).exec()

    def refresh(self):
        self._reset()

    def on_theme_changed(self):
        self._reset()