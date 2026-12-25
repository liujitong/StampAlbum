"""通用现代组件：渐变卡片、指标卡、环形进度、迷你进度条、状态胶囊、空状态、提示封装。"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from PySide6.QtCore import QRectF, Qt, QSize
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, IconWidget, InfoBar, InfoBarPosition,
                            MessageBox, StrongBodyLabel, SubtitleLabel, TitleLabel)

from . import theme

_LOGGER = logging.getLogger(__name__)


def clear_layout(layout, *, max_depth: int = 50) -> None:
    """安全清空任意 Qt 布局。

    兼容普通 QLayoutItem 与 qfluentwidgets FlowLayout（其 takeAt 直接返回 QWidget）。
    清理时先把控件从父级移除并 deleteLater，避免刷新过程中出现重影或悬空布局项。
    """
    if layout is None or max_depth <= 0:
        return
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        if isinstance(item, QWidget):
            widget = item
            child_layout = None
        else:
            widget = item.widget() if hasattr(item, "widget") else None
            child_layout = item.layout() if hasattr(item, "layout") else None
        if widget is not None:
            try:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
            except RuntimeError:
                # 底层 C++ 对象已销毁，无需继续处理
                pass
            continue
        if child_layout is not None:
            clear_layout(child_layout, max_depth=max_depth - 1)
            try:
                child_layout.deleteLater()
            except (AttributeError, RuntimeError):
                pass
    try:
        layout.invalidate()
    except (AttributeError, RuntimeError):
        pass


def safe_connect(signal, callback, label: str = "") -> None:
    """连接 UI 刷新回调；单个页面刷新失败时只记录日志，不中断其它页面或事件循环。"""
    def _guarded(*_args) -> None:
        try:
            callback()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("界面刷新失败（%s）", label or getattr(callback, "__name__", "callback"))

    signal.connect(_guarded)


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


class DonutChart(QWidget):
    """环形构成图：最多 3-5 段，带中心汇总与右侧图例（避免仅靠颜色区分）。"""

    def __init__(self, segments: list[tuple[str, float, str]] | None = None,
                 center_title: str = "", parent=None):
        super().__init__(parent)
        self._segments = segments or []
        self._center_title = center_title
        self.setMinimumHeight(196)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_data(self, segments: list[tuple[str, float, str]], center_title: str = "") -> None:
        self._segments = segments
        if center_title:
            self._center_title = center_title
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.palette()
        side = min(self.height() - 24, 156)
        x = 16
        y = (self.height() - side) / 2
        thickness = max(12.0, side * 0.16)
        rect = QRectF(x + thickness / 2, y + thickness / 2, side - thickness, side - thickness)
        total = sum(max(0.0, float(v)) for _, v, _ in self._segments)
        base_pen = QPen(QColor(pal["surface_alt"] if not theme.isDarkTheme() else pal["border"]), thickness)
        base_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(base_pen)
        painter.drawArc(rect, 0, 360 * 16)
        if total > 0:
            start_angle = 90 * 16
            for _, value, color_key in self._segments:
                span = int(-360 * 16 * max(0.0, float(value)) / total)
                if span == 0:
                    continue
                pen = QPen(theme.qcolor(color_key), thickness)
                pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                painter.setPen(pen)
                painter.drawArc(rect, start_angle, span)
                start_angle += span
        # 中心文字
        painter.setPen(QColor(pal["text"]))
        font = QFont(self.font())
        font.setPixelSize(max(18, int(side * 0.2)))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(rect.adjusted(-thickness / 2, -thickness / 2, thickness / 2, thickness / 2),
                         Qt.AlignmentFlag.AlignCenter, f"{int(total):,}")
        if self._center_title:
            sub = QFont(self.font())
            sub.setPixelSize(11)
            painter.setFont(sub)
            painter.setPen(QColor(pal["subtext"]))
            painter.drawText(QRectF(rect.left() - thickness / 2, rect.center().y() + side * 0.14,
                                    rect.width() + thickness, side * 0.16),
                             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self._center_title)
        # 右侧图例：色块 + 名称 + 数值 + 百分比
        lx = x + side + 28
        ly = max(12, (self.height() - len(self._segments) * 30) / 2)
        for label, value, color_key in self._segments:
            dot = QRectF(lx, ly + 5, 12, 12)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.qcolor(color_key))
            painter.drawRoundedRect(dot, 3, 3)
            painter.setPen(QColor(pal["text"]))
            label_font = QFont(self.font())
            label_font.setPixelSize(13)
            painter.setFont(label_font)
            painter.drawText(QRectF(lx + 20, ly, max(60, self.width() - lx - 130), 22),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
            painter.setPen(QColor(pal["subtext"]))
            pct = f"{value / total * 100:.1f}%" if total else "0%"
            painter.drawText(QRectF(self.width() - 118, ly, 102, 22),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                             f"{int(value):,} · {pct}")
            ly += 30
        painter.end()


class HBarChart(QWidget):
    """排序横向条形图：直接标注数值，适合省份/城市排行。"""

    def __init__(self, rows: list[dict] | None = None, color_key: str = "primary",
                 label_width: int = 112, parent=None):
        super().__init__(parent)
        self._rows = rows or []
        self._color_key = color_key
        self._label_width = label_width
        self.setMinimumHeight(60)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_data(self, rows: list[dict]) -> None:
        self._rows = rows or []
        self.setFixedHeight(max(56, len(self._rows) * 30 + 12))
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.palette()
        if not self._rows:
            painter.setPen(QColor(pal["subtext"]))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "暂无数据")
            painter.end()
            return
        max_value = max(float(r.get("value", 0)) for r in self._rows) or 1.0
        row_h = 30
        value_w = 108
        bar_x = self._label_width + 10
        bar_w = max(40.0, self.width() - bar_x - value_w - 8)
        for index, row in enumerate(self._rows):
            y = 6 + index * row_h
            label = str(row.get("label", ""))
            value = float(row.get("value", 0))
            painter.setPen(QColor(pal["text"]))
            font = QFont(self.font())
            font.setPixelSize(13)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            elided = metrics.elidedText(label, Qt.TextElideMode.ElideRight, self._label_width)
            painter.drawText(QRectF(0, y, self._label_width, row_h - 8),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
            track = QRectF(bar_x, y + 7, bar_w, 12)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(pal["surface_alt"] if not theme.isDarkTheme() else pal["border"]))
            painter.drawRoundedRect(track, 6, 6)
            fraction = max(0.0, min(1.0, value / max_value))
            if fraction > 0:
                width = max(12.0, bar_w * fraction)
                painter.setBrush(theme.qcolor(self._color_key))
                painter.drawRoundedRect(QRectF(bar_x, y + 7, width, 12), 6, 6)
            painter.setPen(QColor(pal["subtext"]))
            text = str(row.get("text") or f"{int(value):,}")
            painter.drawText(QRectF(bar_x + bar_w + 6, y, value_w - 6, row_h - 8),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, text)
        painter.end()


class ActivityHeatmap(QWidget):
    """日历热力图：每列一周、每行一天，颜色深浅表示活跃强度。"""

    def __init__(self, days: list[dict] | None = None, parent=None):
        super().__init__(parent)
        self._days = days or []
        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_data(self, days: list[dict]) -> None:
        self._days = days or []
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.palette()
        if not self._days:
            painter.setPen(QColor(pal["subtext"]))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "暂无活跃记录")
            painter.end()
            return
        try:
            first = datetime.fromisoformat(self._days[0]["date"])
        except Exception:
            painter.end()
            return
        weeks = (len(self._days) + first.weekday() + 6) // 7
        gap = 4
        cell = max(8.0, min(15.0, (self.width() - 16 - (weeks - 1) * gap) / max(weeks, 1)))
        grid_w = weeks * cell + (weeks - 1) * gap
        offset_x = max(8.0, (self.width() - grid_w) / 2)
        max_count = max((int(d.get("count", 0)) for d in self._days), default=0) or 1
        base = theme.qcolor("primary")
        empty = QColor(pal["surface_alt"] if not theme.isDarkTheme() else pal["border"])
        for idx, entry in enumerate(self._days):
            try:
                day = datetime.fromisoformat(entry["date"])
            except Exception:
                continue
            col = idx // 7
            row = idx % 7
            count = int(entry.get("count", 0))
            if count <= 0:
                color = empty
            else:
                alpha = int(70 + 185 * min(1.0, count / max_count))
                color = QColor(base)
                color.setAlpha(alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            rect = QRectF(offset_x + col * (cell + gap), 22 + row * (cell + gap), cell, cell)
            painter.drawRoundedRect(rect, 3, 3)
        # 底部图例
        legend_font = QFont(self.font())
        legend_font.setPixelSize(11)
        painter.setFont(legend_font)
        painter.setPen(QColor(pal["subtext"]))
        start_label = self._days[0]["date"][:7]
        end_label = self._days[-1]["date"][:7]
        painter.drawText(QRectF(offset_x, 22 + 7 * (cell + gap) + 4, grid_w, 18),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{start_label} · 每格一天")
        painter.drawText(QRectF(offset_x, 22 + 7 * (cell + gap) + 4, grid_w, 18),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{end_label} · 颜色越深越活跃")
        painter.end()


class MonthBars(QWidget):
    """月度活跃柱状图：近 12 个月活跃天数，零基线，直接标注数值。"""

    def __init__(self, months: list[dict] | None = None, parent=None):
        super().__init__(parent)
        self._months = months or []
        self.setMinimumHeight(168)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_data(self, months: list[dict]) -> None:
        self._months = months or []
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.palette()
        if not self._months:
            painter.setPen(QColor(pal["subtext"]))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "暂无月度数据")
            painter.end()
            return
        left, right, top, bottom = 26, 10, 20, 26
        chart_w = max(40.0, self.width() - left - right)
        chart_h = max(40.0, self.height() - top - bottom)
        max_val = max(1, max(int(m.get("days", 0)) for m in self._months))
        font = QFont(self.font())
        font.setPixelSize(10)
        # 基线
        painter.setPen(QPen(QColor(pal["border"]), 1))
        painter.drawLine(left, top + chart_h, self.width() - right, top + chart_h)
        slot = chart_w / len(self._months)
        bar_w = max(6.0, min(28.0, slot * 0.56))
        painter.setFont(font)
        for idx, entry in enumerate(self._months):
            days = int(entry.get("days", 0))
            bar_h = chart_h * days / max_val if max_val else 0.0
            cx = left + slot * idx + slot / 2
            x = cx - bar_w / 2
            y = top + chart_h - bar_h
            painter.setPen(Qt.PenStyle.NoPen)
            if days > 0:
                painter.setBrush(theme.qcolor("primary"))
                painter.drawRoundedRect(QRectF(x, y, bar_w, max(3.0, bar_h)), 4, 4)
            else:
                painter.setBrush(QColor(pal["surface_alt"] if not theme.isDarkTheme() else pal["border"]))
                painter.drawRoundedRect(QRectF(x, top + chart_h - 3, bar_w, 3), 1.5, 1.5)
            painter.setPen(QColor(pal["subtext"]))
            if days > 0:
                painter.drawText(QRectF(cx - slot / 2, y - 15, slot, 14),
                                 Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, str(days))
            if idx % 2 == 0 or idx == len(self._months) - 1:
                painter.drawText(QRectF(cx - slot / 2, top + chart_h + 5, slot, 16),
                                 Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                                 str(entry.get("label", "")))
        # 最高值参考
        painter.setPen(QColor(pal["muted"]))
        painter.drawText(QRectF(0, 2, 60, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         f"峰值 {max_val} 天")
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
