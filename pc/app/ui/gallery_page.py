"""戳卡画廊：瀑布流缩略图，支持搜索、分页加载与大图查看。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget)
from qfluentwidgets import (CaptionLabel, FluentIcon, FlowLayout, PrimaryPushButton, PushButton,
                            SearchLineEdit, StrongBodyLabel, TransparentToolButton)

from .. import repo
from ..context import AppContext
from . import theme
from .dialogs import ImageViewerDialog
from .widgets import PageHeader, SurfaceCard, card_title


class GalleryCard(QFrame):
    clicked = Signal(int)

    def __init__(self, data: bytes, title: str, subtitle: str, parent=None):
        super().__init__(parent)
        self.setFixedSize(196, 228)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        pal = theme.palette()
        self.setStyleSheet(f"GalleryCard{{background:{pal['surface']}; border:1px solid {pal['border']}; border-radius:14px;}}"
                           f"GalleryCard:hover{{border:1px solid {pal['primary']};}}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)
        thumb = QLabel()
        thumb.setFixedSize(176, 162)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb.setStyleSheet(f"background: {pal['surface_alt']}; border-radius: 10px;")
        pixmap = QPixmap()
        pixmap.loadFromData(data)
        if not pixmap.isNull():
            thumb.setPixmap(pixmap.scaled(176, 162, Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(thumb)
        name_label = StrongBodyLabel(title)
        name_label.setWordWrap(False)
        name_label.setToolTip(title)
        layout.addWidget(name_label)
        layout.addWidget(CaptionLabel(subtitle))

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
        palette = theme.palette()
        for row in rows:
            data = bytes(row["img"]) if row["img"] is not None else b""
            region = " · ".join(x for x in (row["Province"], row["City"], row["County"]) if x)
            custom_name = (row["Name"] or "").strip()
            site = row["Sitename"] or "未命名网点"
            title = custom_name or site
            subtitle = f"{site} · {region}" if custom_name and region else (region if not custom_name else site)
            card = GalleryCard(data, title, subtitle)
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
        name = office["Sitename"] if office else "网点"
        for index, row in enumerate(images):
            if row["img"] is None:
                continue
            if row["ID"] == image_id:
                start = len(payload)
            label = (row["Name"] or "").strip() or f"戳图 {len(payload) + 1}"
            payload.append((bytes(row["img"]), f"{name} · {label}"))
        if payload:
            ImageViewerDialog(payload, start, self).exec()

    def refresh(self):
        self._reset()

    def on_theme_changed(self):
        self._reset()