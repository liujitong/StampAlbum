"""通用小部件。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from qfluentwidgets import CaptionLabel, CardWidget, SimpleCardWidget, StrongBodyLabel, TitleLabel, isDarkTheme


class StatCard(SimpleCardWidget):
    def __init__(self, title: str, value: str = "0", accent: str = "#2F6BFF", parent=None):
        super().__init__(parent)
        self.setMinimumHeight(92)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(4)
        self.title_label = CaptionLabel(title, self)
        self.value_label = QLabel(value, self)
        self.value_label.setStyleSheet(f"font-size: 26px; font-weight: 700; color: {accent};")
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addStretch(1)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


class LegendChip(QWidget):
    def __init__(self, text: str, kind: str, parent=None):
        super().__init__(parent)
        from .theme import status_colors
        bg, fg = status_colors(kind)
        label = QLabel(text, self)
        label.setStyleSheet(
            f"background: {bg.name()}; color: {fg.name()}; border-radius: 10px; padding: 2px 10px;"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label)


class ClickableLabel(QLabel):
    doubleClicked = Signal()

    def mouseDoubleClickEvent(self, event):
        self.doubleClicked.emit()
        super().mouseDoubleClickEvent(event)


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.title_label = TitleLabel(title, self)
        self.subtitle_label = CaptionLabel(subtitle, self)
        self.subtitle_label.setTextColor(QColor("#7A7A7A") if not isDarkTheme() else QColor("#A8A8A8"), QColor("#7A7A7A"))
        layout.addWidget(self.title_label)
        layout.addWidget(self.subtitle_label)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)