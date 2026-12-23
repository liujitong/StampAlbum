"""通用现代组件：渐变卡片、指标卡、环形进度、迷你进度条、状态胶囊、空状态、提示封装。"""
from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import QRectF, Qt, QSize
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, IconWidget, InfoBar, InfoBarPosition,
                            MessageBox, StrongBodyLabel, SubtitleLabel, TitleLabel)

from . import theme


def icon_pixmap(icon: FluentIcon, color: QColor | None = None, size: int = 20):
    qicon = icon.icon(color=color) if color is not None else icon.icon()
    return qicon.pixmap(QSize(size, size))


class SurfaceCard(QFrame):
    """自绘圆角卡片：随主题实时取色，支持渐变 Hero 与色调变体。"""

    def __init__(self, parent=None, radius: int = 16, hero: bool = False, tone: str = "",
                 padding: int = 18, border: bool = True):
        super().__init__(parent)
        self._radius = radius
        self._hero = hero
        self._tone = tone
        self._border = border
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_tone(self, tone: str) -> None:
        self._tone = tone
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        pal = theme.palette()
        if self._hero:
            gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
            gradient.setColorAt(0.0, QColor(pal["hero_from"]))
            gradient.setColorAt(1.0, QColor(pal["hero_to"]))
            painter.fillPath(path, gradient)
        else:
            bg = pal["surface"]
            if self._tone and self._tone in pal:
                bg = pal[self._tone]
            painter.fillPath(path, QColor(bg))
            if self._border:
                painter.setPen(QPen(QColor(pal["border"]), 1))
                painter.drawPath(path)
        painter.end()


class MetricCard(SurfaceCard):
    TONE_FG = {"primary_soft": "primary", "green_soft": "green", "blue_soft": "blue",
               "amber_soft": "amber", "accent_soft": "accent", "red_soft": "red"}

    def __init__(self, title: str, icon: FluentIcon, tone: str = "primary_soft", parent=None):
        self._icon = icon
        self._tone = tone
        super().__init__(parent, radius=16, padding=16)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.icon_box = QLabel()
        self.icon_box.setFixedSize(44, 44)
        self.icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.icon_box)
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.value_label = TitleLabel()
        self.value_label.setText("—")
        self.title_label = CaptionLabel(title)
        text_col.addWidget(self.value_label)
        text_col.addWidget(self.title_label)
        row.addLayout(text_col, 1)
        self.body.addLayout(row)
        self.sub_label = CaptionLabel()
        self.sub_label.setVisible(False)
        self.body.addWidget(self.sub_label)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = theme.palette()
        fg_key = self.TONE_FG.get(self._tone, "primary")
        self.icon_box.setStyleSheet(
            f"background: {pal.get(self._tone, pal['primary_soft'])}; border-radius: 12px;"
        )
        self.icon_box.setPixmap(icon_pixmap(self._icon, theme.qcolor(fg_key), 22))

    def set_value(self, value: str, sub: str = "") -> None:
        self.value_label.setText(value)
        self.sub_label.setText(sub)
        self.sub_label.setVisible(bool(sub))

    def refresh_theme_legacy(self) -> None:
        pass


class ProgressRing(QWidget):
    def __init__(self, value: float = 0.0, size: int = 132, caption: str = "", parent=None):
        super().__init__(parent)
        self._value = max(0.0, min(100.0, float(value)))
        self._caption = caption
        self.setFixedSize(size, size)

    def set_value(self, value: float, caption: str | None = None) -> None:
        self._value = max(0.0, min(100.0, float(value)))
        if caption is not None:
            self._caption = caption
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.palette()
        side = min(self.width(), self.height())
        thickness = max(8.0, side * 0.085)
        rect = QRectF(thickness / 2 + 2, thickness / 2 + 2, side - thickness - 4, side - thickness - 4)
        track_pen = QPen(QColor(pal["surface_alt"] if not theme.isDarkTheme() else pal["border"]), thickness)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.drawArc(rect, 0, 360 * 16)
        if self._value > 0.1:
            pen = QPen(theme.qcolor("primary"), thickness)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawArc(rect, 90 * 16, int(-360 * 16 * self._value / 100.0))
        painter.setPen(QColor(pal["text"]))
        font = QFont(self.font())
        font.setPixelSize(int(side * 0.23))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{self._value:.0f}%")
        if self._caption:
            sub_font = QFont(self.font())
            sub_font.setPixelSize(int(side * 0.10))
            painter.setFont(sub_font)
            painter.setPen(QColor(pal["subtext"]))
            caption_rect = QRectF(rect.left(), rect.center().y() + side * 0.11, rect.width(), side * 0.18)
            painter.drawText(caption_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self._caption)
        painter.end()


class MiniBar(QWidget):
    def __init__(self, value: float = 0.0, color_key: str = "primary", parent=None):
        super().__init__(parent)
        self._value = max(0.0, min(1.0, float(value)))
        self._color_key = color_key
        self.setFixedHeight(8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, value: float) -> None:
        self._value = max(0.0, min(1.0, float(value)))
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.palette()
        radius = self.height() / 2
        track = QPainterPath()
        track.addRoundedRect(QRectF(0, 0, self.width(), self.height()), radius, radius)
        painter.fillPath(track, QColor(pal["surface_alt"] if not theme.isDarkTheme() else pal["border"]))
        if self._value > 0:
            width = max(self.height(), self.width() * self._value)
            fill = QPainterPath()
            fill.addRoundedRect(QRectF(0, 0, width, self.height()), radius, radius)
            painter.fillPath(fill, theme.qcolor(self._color_key))
        painter.end()


class PillLabel(QLabel):
    KINDS = {
        "green": ("green", "green_soft"), "amber": ("amber", "amber_soft"), "red": ("red", "red_soft"),
        "blue": ("blue", "blue_soft"), "primary": ("primary", "primary_soft"),
    }

    def __init__(self, text: str = "", kind: str = "primary", parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_status(text, kind)

    def set_status(self, text: str, kind: str = "primary") -> None:
        fg, bg = self.KINDS.get(kind, self.KINDS["primary"])
        pal = theme.palette()
        self.setText(text)
        self.setStyleSheet(
            f"color: {pal[fg]}; background: {pal[bg]}; border-radius: 10px; padding: 2px 10px;"
            f"font-size: 12px; font-weight: 600;"
        )


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 4)
        outer.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.title_label = TitleLabel(title)
        self.subtitle_label = CaptionLabel(subtitle)
        top.addWidget(self.title_label)
        top.addStretch(1)
        self.actions_layout = QHBoxLayout()
        self.actions_layout.setSpacing(8)
        top.addLayout(self.actions_layout)
        outer.addLayout(top)
        self.subtitle_label.setVisible(bool(subtitle))
        outer.addWidget(self.subtitle_label)


class EmptyState(QWidget):
    def __init__(self, icon: FluentIcon, title: str, description: str = "", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(8)
        icon_label = QLabel()
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_label.setPixmap(icon_pixmap(icon, theme.qcolor("muted"), 40))
        layout.addWidget(icon_label)
        title_label = SubtitleLabel(title)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)
        if description:
            desc = CaptionLabel(description)
            desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
            desc.setWordWrap(True)
            layout.addWidget(desc)


def card_title(text: str) -> StrongBodyLabel:
    label = StrongBodyLabel(text)
    font = label.font()
    font.setPixelSize(15)
    font.setBold(True)
    label.setFont(font)
    return label


def _window(widget):
    return widget.window() if widget is not None else None


def toast(parent, kind: str, title: str, content: str = "", duration: int = 2600) -> None:
    target = _window(parent)
    method = {
        "success": InfoBar.success, "warning": InfoBar.warning,
        "error": InfoBar.error, "info": InfoBar.info,
    }.get(kind, InfoBar.info)
    try:
        method(title=title, content=content, orient=Qt.Orientation.Horizontal, isClosable=True,
               position=InfoBarPosition.TOP_RIGHT, duration=duration, parent=target)
    except Exception:
        pass


def confirm(parent, title: str, content: str, ok_text: str = "确定", cancel_text: str = "取消") -> bool:
    box = MessageBox(title, content, _window(parent))
    box.yesButton.setText(ok_text)
    box.cancelButton.setText(cancel_text)
    return bool(box.exec())


def format_ago(ts: str) -> str:
    if not ts:
        return "—"
    try:
        text = ts.replace("Z", "+00:00")
        moment = datetime.fromisoformat(text)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - moment
        seconds = int(delta.total_seconds())
        if seconds < 0:
            return "刚刚"
        if seconds < 60:
            return "刚刚"
        if seconds < 3600:
            return f"{seconds // 60} 分钟前"
        if seconds < 86400:
            return f"{seconds // 3600} 小时前"
        if seconds < 86400 * 30:
            return f"{seconds // 86400} 天前"
        return moment.astimezone().strftime("%Y-%m-%d")
    except Exception:
        return ts[:16].replace("T", " ")


def format_time(ts: str) -> str:
    if not ts:
        return "—"
    try:
        text = ts.replace("Z", "+00:00")
        moment = datetime.fromisoformat(text)
        if moment.tzinfo is not None:
            moment = moment.astimezone()
        return moment.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ts[:16].replace("T", " ")


def precision_label(precision: str | None) -> str:
    return {"exact": "精确", "county": "区县近似", "city": "城市近似", "province": "省份近似",
            "manual": "手动标注"}.get(precision or "", "未定位")