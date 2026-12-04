"""配色与表格样式。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHeaderView, QTableWidgetItem

from qfluentwidgets import TableWidget, isDarkTheme

STATUS_STYLES = {
    "green": (("#DFF6E4", "#1F5B33"), ("#1E3D2C", "#9BE3B4")),
    "yellow": (("#FFF4D6", "#6B4E00"), ("#3D3520", "#F2CE7A")),
    "red": (("#FFE3E3", "#7A1F1F"), ("#402323", "#F3A3A3")),
}


def apply_page_background(widget, object_name: str) -> None:
    color = "#202020" if isDarkTheme() else "#F3F3F3"
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    widget.setStyleSheet(f"QWidget#{object_name} {{ background-color: {color}; }}")


def status_colors(kind: str) -> tuple[QColor, QColor]:
    light, dark = STATUS_STYLES.get(kind, STATUS_STYLES["red"])
    bg, fg = dark if isDarkTheme() else light
    return QColor(bg), QColor(fg)


def paint_status_item(item: QTableWidgetItem, kind: str) -> None:
    bg, fg = status_colors(kind)
    item.setBackground(bg)
    item.setForeground(fg)


def style_table(table: TableWidget) -> None:
    table.setBorderVisible(False)
    table.setBorderRadius(8)
    table.setWordWrap(False)
    table.setAlternatingRowColors(False)
    table.setShowGrid(False)
    table.setSelectionBehavior(TableWidget.SelectionBehavior.SelectRows)
    table.setSelectionMode(TableWidget.SelectionMode.SingleSelection)
    table.setEditTriggers(TableWidget.EditTrigger.NoEditTriggers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(38)
    table.horizontalHeader().setHighlightSections(False)
    table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)


def stretch_columns(table: TableWidget, stretch_indexes: set[int]) -> None:
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    for index in stretch_indexes:
        header.setSectionResizeMode(index, QHeaderView.ResizeMode.Stretch)