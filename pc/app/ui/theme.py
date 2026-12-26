"""视觉主题：以“邮政青绿 + 朱砂红”为品牌色的现代 Fluent 设计体系。

调研要点（详见 docs/design-research.md）：
- Fluent 2 的“材质、深度、圆角、字体层级”四原则：Mica 背景、16px 圆角卡片、弱阴影、语义色
- 高对比可读性、8pt 网格、状态色（成功/警示/危险）+ 中性色
- 支持浅色/深色与 90%/100%/115% 三档字号，照顾长时间使用的舒适度
"""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QFrame
from qfluentwidgets import Theme, isDarkTheme, qconfig, setTheme, setThemeColor

BRAND_PRIMARY = "#1F7A5C"   # 邮政青绿
BRAND_ACCENT = "#C4573F"    # 邮戳朱砂
FONT_SCALE_CHOICES = [("标准 100%", 100), ("紧凑 90%", 90), ("大字 115%", 115)]

LIGHT = {
    "bg": "#F4F6F5", "surface": "#FFFFFF", "surface_alt": "#EEF3F1", "border": "#DDE4E1",
    "text": "#1B2421", "subtext": "#5C6A65", "muted": "#8A9691",
    "primary": "#1F7A5C", "primary_soft": "#E3F1EC", "accent": "#C4573F", "accent_soft": "#FBEDE9",
    "green": "#1E8E5A", "green_soft": "#E2F4EA", "amber": "#B7791F", "amber_soft": "#FBF1DC",
    "red": "#C0392B", "red_soft": "#FBE7E4", "blue": "#2563A8", "blue_soft": "#E4EEF9",
    "hero_from": "#174E40", "hero_to": "#2C8C6D", "hero_text": "#FFFFFF", "hero_sub": "#D6EDE5",
    "on_primary": "#FFFFFF",
    "table_alt": "#F8FAF9", "table_hover": "#F0F7F4", "table_selected": "#DCEFE8", "table_line": "#EDF2F0",
    "map_bg": "#E8ECEA", "marker_done": "#1E8E5A", "marker_partial": "#C98A1B",
    "marker_todo": "#C4573F", "marker_fav": "#2563A8", "water": "#CDE3F2",
}
DARK = {
    "bg": "#141817", "surface": "#1D2422", "surface_alt": "#242E2B", "border": "#31403B",
    "text": "#ECF3F0", "subtext": "#A9B8B3", "muted": "#7F8F8A",
    "primary": "#4FC79C", "primary_soft": "#1E3A31", "accent": "#E7806A", "accent_soft": "#3D2A25",
    "green": "#4CC38A", "green_soft": "#1E3A2E", "amber": "#E0A43C", "amber_soft": "#3C3320",
    "red": "#E06C5E", "red_soft": "#3E2724", "blue": "#6FA8E8", "blue_soft": "#1F2E40",
    "hero_from": "#10382D", "hero_to": "#1F5C49", "hero_text": "#FFFFFF", "hero_sub": "#C3E3D8",
    "on_primary": "#0E1B16",
    "table_alt": "#1A211F", "table_hover": "#24302C", "table_selected": "#214538", "table_line": "#2A3632",
    "map_bg": "#1B211F", "marker_done": "#4CC38A", "marker_partial": "#E0A43C",
    "marker_todo": "#E7806A", "marker_fav": "#6FA8E8", "water": "#22323D",
}


def palette() -> dict:
    return DARK if isDarkTheme() else LIGHT


def qcolor(key: str, alpha: int | None = None) -> QColor:
    color = QColor(palette().get(key, key))
    if alpha is not None:
        color.setAlpha(alpha)
    return color


def font_family() -> str:
    families = set(QFontDatabase.families())
    for candidate in ("Microsoft YaHei UI", "Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei"):
        if candidate in families:
            return candidate
    return "Microsoft YaHei"


def _app_palette(p: dict) -> QPalette:
    """原生 Qt 控件调色板：必须跟随应用内主题，而不是 Windows 系统深浅色。

    否则系统为深色、应用选浅色时，QTableWidget/QTreeWidget/QPlainTextEdit
    等原生控件会保持黑底白字，出现“又黑又白”的割裂感。
    """
    pal = QPalette()
    colors = {
        QPalette.ColorRole.Window: p["bg"],
        QPalette.ColorRole.WindowText: p["text"],
        QPalette.ColorRole.Base: p["surface"],
        QPalette.ColorRole.AlternateBase: p["table_alt"],
        QPalette.ColorRole.Text: p["text"],
        QPalette.ColorRole.Button: p["surface_alt"],
        QPalette.ColorRole.ButtonText: p["text"],
        QPalette.ColorRole.Highlight: p["primary"],
        QPalette.ColorRole.HighlightedText: p["on_primary"],
        QPalette.ColorRole.ToolTipBase: p["surface"],
        QPalette.ColorRole.ToolTipText: p["text"],
        QPalette.ColorRole.PlaceholderText: p["muted"],
        QPalette.ColorRole.Link: p["primary"],
        QPalette.ColorRole.LinkVisited: p["primary"],
        QPalette.ColorRole.BrightText: p["accent"],
        QPalette.ColorRole.Mid: p["border"],
        QPalette.ColorRole.Dark: p["border"],
        QPalette.ColorRole.Light: p["surface"],
    }
    for role, color in colors.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText, QPalette.ColorRole.PlaceholderText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(p["muted"]))
    return pal


def _native_stylesheet(p: dict) -> str:
    """原生数据视图 / 日志框统一样式，与应用卡片、圆角与品牌色一致。"""
    return f"""
QAbstractItemView[appDataView="true"] {{
    background-color: {p['surface']};
    alternate-background-color: {p['table_alt']};
    color: {p['text']};
    border: none;
    border-radius: 10px;
    gridline-color: {p['border']};
    outline: 0;
    selection-background-color: {p['table_selected']};
    selection-color: {p['text']};
}}
QAbstractItemView[appDataView="true"][appBordered="true"] {{
    border: 1px solid {p['border']};
    padding: 4px;
}}
QTableView[appDataView="true"]::item {{
    padding: 0px 10px;
    border: none;
    border-bottom: 1px solid {p['table_line']};
}}
QTableView[appDataView="true"]::item:hover {{
    background-color: {p['table_hover']};
}}
QTableView[appDataView="true"]::item:selected {{
    background-color: {p['table_selected']};
    color: {p['text']};
}}
QTreeView[appDataView="true"]::item, QListView[appDataView="true"]::item {{
    padding: 7px 8px;
    margin: 1px 4px;
    border: none;
    border-radius: 8px;
}}
QTreeView[appDataView="true"]::item:hover, QListView[appDataView="true"]::item:hover {{
    background-color: {p['table_hover']};
}}
QTreeView[appDataView="true"]::item:selected, QListView[appDataView="true"]::item:selected {{
    background-color: {p['table_selected']};
    color: {p['text']};
}}
QHeaderView[appDataHeader="true"] {{
    background-color: {p['surface_alt']};
    border: none;
}}
QHeaderView[appDataHeader="true"]::section {{
    background-color: {p['surface_alt']};
    color: {p['subtext']};
    padding: 8px 10px;
    border: none;
    border-bottom: 1px solid {p['border']};
    font-weight: 600;
}}
QHeaderView[appDataHeader="true"]::section:hover {{
    background-color: {p['primary_soft']};
    color: {p['primary']};
}}
QTableCornerButton::section {{
    background-color: {p['surface_alt']};
    border: none;
}}
QPlainTextEdit[appLogView="true"], QTextEdit[appLogView="true"] {{
    background-color: {p['surface_alt']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 10px;
    padding: 8px 10px;
    selection-background-color: {p['table_selected']};
    selection-color: {p['text']};
    font-family: Consolas, 'Microsoft YaHei UI';
    font-size: 12px;
}}
"""


def style_data_view(widget, bordered: bool = False):
    """把 QTableWidget/QTreeWidget/QListWidget 纳入统一主题（不跟随系统深色）。"""
    widget.setProperty("appDataView", True)
    widget.setProperty("appBordered", bool(bordered))
    try:
        widget.setFrameShape(QFrame.Shape.NoFrame)
    except Exception:
        pass
    widget.setMouseTracking(True)
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    try:
        header = widget.horizontalHeader()
        header.setProperty("appDataHeader", True)
        header.setHighlightSections(False)
        header.setMinimumHeight(38)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    except Exception:
        pass
    return widget


def style_log_view(widget):
    """让日志/只读文本框背景、文字、选区颜色跟随主题。"""
    widget.setProperty("appLogView", True)
    try:
        widget.setFrameShape(QFrame.Shape.NoFrame)
    except Exception:
        pass
    return widget


def apply_theme(app: QApplication, settings: dict) -> None:
    mode = (settings.get("theme") or "light").lower()
    setTheme(Theme.DARK if mode == "dark" else Theme.LIGHT)
    setThemeColor(BRAND_PRIMARY)
    scale = int(settings.get("font_scale") or 100)
    base = 10.0 * scale / 100.0
    font = QFont(font_family())
    font.setPointSizeF(base)
    if sys.platform == "win32":
        try:
            font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        except Exception:
            pass
    app.setFont(font)
    # 关键：Fluent 控件主题与原生 Qt 调色板保持一致（浅色 / 深色都覆盖系统设置）
    p = palette()
    app.setPalette(_app_palette(p))
    try:
        app.setStyleSheet(_native_stylesheet(p))
    except Exception:
        pass


def enable_mica(window) -> bool:
    """Windows 11 支持 Mica；不支持时安全跳过。"""
    try:
        if hasattr(window, "setMicaEffectEnabled"):
            window.setMicaEffectEnabled(True)
            return True
    except Exception:
        pass
    return False