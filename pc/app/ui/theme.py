"""视觉主题：以“邮政青绿 + 朱砂红”为品牌色的现代 Fluent 设计体系。

调研要点（详见 docs/design-research.md）：
- Fluent 2 的“材质、深度、圆角、字体层级”四原则：Mica 背景、16px 圆角卡片、弱阴影、语义色
- 高对比可读性、8pt 网格、状态色（成功/警示/危险）+ 中性色
- 支持浅色/深色与 90%/100%/115% 三档字号，照顾长时间使用的舒适度
"""
from __future__ import annotations

import sys

from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QApplication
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


def enable_mica(window) -> bool:
    """Windows 11 支持 Mica；不支持时安全跳过。"""
    try:
        if hasattr(window, "setMicaEffectEnabled"):
            window.setMicaEffectEnabled(True)
            return True
    except Exception:
        pass
    return False