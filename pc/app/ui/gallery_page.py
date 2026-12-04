"""戳卡画廊：分页缩略图、双击查看大图、全屏浏览。"""
from __future__ import annotations

import math

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap, QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from qfluentwidgets import (
    BodyLabel, CaptionLabel, ComboBox, FluentIcon as FIF, PushButton, StrongBodyLabel, isDarkTheme,
)

from .. import repo
from ..db import connect
from .dialogs import ImageViewer
from .widgets import ClickableLabel, PageHeader


class GalleryPage(QWidget):
    def __init__(self, db_path: str, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.page_size = 12
        self.current_page = 0
        self.total_count = 0
        self.setObjectName("galleryPage")
        self.build_ui()
        self.load_images()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)
        top = QHBoxLayout()
        self.header = PageHeader("戳卡画廊", "共 0 张图片", self)
        top.addWidget(self.header, 1)
        self.full_btn = PushButton(FIF.FULL_SCREEN, "全屏浏览", self)
        self.full_btn.clicked.connect(self.toggle_fullscreen)
        top.addWidget(self.full_btn)
        root.addLayout(top)

        toolbar = QHBoxLayout()
        self.prev_btn = PushButton("上一页", self)
        self.next_btn = PushButton("下一页", self)
        self.page_label = CaptionLabel("", self)
        self.size_combo = ComboBox(self)
        self.size_combo.setFixedWidth(96)
        for value in sorted({6, 12, 18, 24, 30, self.page_size}):
            self.size_combo.addItem(str(value), userData=value)
        self.size_combo.setCurrentIndex(self.size_combo.findData(self.page_size))
        self.size_combo.currentIndexChanged.connect(self.change_page_size)
        toolbar.addWidget(self.prev_btn)
        toolbar.addWidget(self.next_btn)
        toolbar.addSpacing(8)
        toolbar.addWidget(self.page_label)
        toolbar.addStretch(1)
        toolbar.addWidget(BodyLabel("每页显示", self))
        toolbar.addWidget(self.size_combo)
        toolbar.addWidget(BodyLabel("张", self))
        root.addLayout(toolbar)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setAutoFillBackground(False)
        self.scroll.viewport().setAutoFillBackground(False)
        self.container = QWidget()
        self.container.setObjectName("galleryContainer")
        self.container.setAutoFillBackground(False)
        self.container.setStyleSheet("QWidget#galleryContainer { background: transparent; }")
        self.grid = QGridLayout(self.container)
        self.grid.setContentsMargins(0, 4, 8, 8)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(14)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self.prev_btn.clicked.connect(self.prev_page)
        self.next_btn.clicked.connect(self.next_page)
        self.f11_shortcut = QShortcut(QKeySequence("F11"), self)
        self.f11_shortcut.activated.connect(self.toggle_fullscreen)
        self.esc_shortcut = QShortcut(QKeySequence("Esc"), self)
        self.esc_shortcut.activated.connect(self.exit_fullscreen)

    def load_images(self):
        conn = connect(self.db_path)
        try:
            self.total_count = repo.gallery_count(conn)
            rows = repo.gallery_page(conn, self.page_size, self.current_page * self.page_size)
        finally:
            conn.close()

        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        for index, row in enumerate(rows):
            pixmap = QPixmap()
            pixmap.loadFromData(row["img"])
            tile = QWidget(self.container)
            tile.setFixedWidth(218)
            tile_layout = QVBoxLayout(tile)
            tile_layout.setContentsMargins(0, 0, 0, 0)
            tile_layout.setSpacing(6)

            label = ClickableLabel(tile)
            label.setFixedSize(210, 210)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            bg = "#2B2B2B" if isDarkTheme() else "#FFFFFF"
            border = "rgba(255,255,255,0.12)" if isDarkTheme() else "rgba(0,0,0,0.10)"
            label.setStyleSheet(f"border: 1px solid {border}; border-radius: 10px; background: {bg};")
            if not pixmap.isNull():
                label.setPixmap(pixmap.scaled(
                    198, 198, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation))
            else:
                label.setText("加载失败")

            info = {
                "province": row["Province"], "city": row["City"],
                "county": row["County"], "sitename": row["Sitename"],
            }
            image_id = row["ID"]
            label.doubleClicked.connect(
                lambda image_id=image_id, info=info: self.open_large(image_id, info))

            location = " ".join(part for part in [row["Province"], row["City"], row["County"]] if part)
            name = StrongBodyLabel(row["Sitename"] or "未知网点", tile)
            name.setWordWrap(True)
            name.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            where = CaptionLabel(location, tile)
            where.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            where.setWordWrap(True)

            tile_layout.addWidget(label)
            tile_layout.addWidget(name)
            tile_layout.addWidget(where)
            self.grid.addWidget(tile, index // 4, index % 4,
                                 Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)

        total_pages = max(1, math.ceil(self.total_count / self.page_size))
        self.current_page = min(self.current_page, total_pages - 1)
        self.page_label.setText(f"第 {self.current_page + 1} / {total_pages} 页 · 共 {self.total_count} 张")
        self.header.set_subtitle(f"共 {self.total_count} 张戳卡图片")
        self.prev_btn.setEnabled(self.current_page > 0)
        self.next_btn.setEnabled(self.current_page + 1 < total_pages)
        self.scroll.verticalScrollBar().setValue(0)

    def open_large(self, image_id: int, info: dict):
        conn = connect(self.db_path)
        try:
            row = repo.get_image(conn, image_id)
        finally:
            conn.close()
        if not row or row["img"] is None:
            return
        pixmap = QPixmap()
        pixmap.loadFromData(row["img"])
        ImageViewer(pixmap, info, self).exec()

    def prev_page(self):
        if self.current_page > 0:
            self.current_page -= 1
            self.load_images()

    def next_page(self):
        total_pages = max(1, math.ceil(self.total_count / self.page_size))
        if self.current_page + 1 < total_pages:
            self.current_page += 1
            self.load_images()

    def change_page_size(self, _index: int = 0):
        self.page_size = int(self.size_combo.currentText() or 12)
        self.current_page = 0
        self.load_images()

    def toggle_fullscreen(self):
        window = self.window()
        if window.isFullScreen():
            window.showNormal()
            self.full_btn.setText("全屏浏览")
        else:
            window.showFullScreen()
            self.full_btn.setText("退出全屏")

    def exit_fullscreen(self):
        window = self.window()
        if window.isFullScreen():
            window.showNormal()
            self.full_btn.setText("全屏浏览")

    def on_theme_changed(self):
        self.load_images()