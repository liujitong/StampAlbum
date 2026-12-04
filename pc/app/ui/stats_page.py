"""统计页：完成度、日戳、景戳、未集列表。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QStackedWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from qfluentwidgets import (
    BodyLabel, CaptionLabel, CardWidget, ComboBox, PushButton, SegmentedWidget,
    StrongBodyLabel, TableWidget,
)

from .. import repo
from ..db import connect
from .theme import paint_status_item, style_table
from .widgets import PageHeader, StatCard


class StatsPage(QWidget):
    def __init__(self, db_path: str, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.filter_province = ""
        self.filter_city = ""
        self.filter_county = ""
        self.setObjectName("statsPage")
        self.build_ui()
        self.reload_filters()
        self.refresh()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)
        self.header = PageHeader("统计", "集邮完成情况", self)
        root.addWidget(self.header)

        filter_card = CardWidget(self)
        filter_layout = QHBoxLayout(filter_card)
        filter_layout.setContentsMargins(16, 12, 16, 12)
        filter_layout.setSpacing(8)
        filter_layout.addWidget(BodyLabel("省", self))
        self.province_combo = ComboBox(self)
        self.province_combo.setFixedWidth(130)
        self.province_combo.currentIndexChanged.connect(self.on_province_changed)
        filter_layout.addWidget(self.province_combo)
        filter_layout.addWidget(BodyLabel("市", self))
        self.city_combo = ComboBox(self)
        self.city_combo.setFixedWidth(130)
        self.city_combo.currentIndexChanged.connect(self.on_city_changed)
        filter_layout.addWidget(self.city_combo)
        filter_layout.addWidget(BodyLabel("区/县", self))
        self.county_combo = ComboBox(self)
        self.county_combo.setFixedWidth(130)
        self.county_combo.currentIndexChanged.connect(self.on_county_changed)
        filter_layout.addWidget(self.county_combo)
        self.reset_btn = PushButton("重置筛选", self)
        self.reset_btn.clicked.connect(self.reset_filters)
        filter_layout.addWidget(self.reset_btn)
        filter_layout.addStretch(1)
        self.scope_label = CaptionLabel("", self)
        filter_layout.addWidget(self.scope_label)
        root.addWidget(filter_card)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.card_total = StatCard("总数", "0", "#6C757D", self)
        self.card_done = StatCard("已完成", "0", "#2E9D63", self)
        self.card_partial = StatCard("部分完成", "0", "#C98A00", self)
        self.card_todo = StatCard("未完成", "0", "#C94A4A", self)
        self.card_rate = StatCard("完成率", "0.0%", "#2F6BFF", self)
        for card in [self.card_total, self.card_done, self.card_partial, self.card_todo, self.card_rate]:
            cards.addWidget(card, 1)
        root.addLayout(cards)

        self.segment = SegmentedWidget(self)
        self.segment.addItem("completion", "完成度明细")
        self.segment.addItem("ri", "日戳")
        self.segment.addItem("jing", "景戳")
        self.segment.addItem("todo", "未集列表")
        self.segment.setCurrentItem("completion")
        self.segment.currentItemChanged.connect(self.on_segment_changed)
        root.addWidget(self.segment)

        self.stack = QStackedWidget(self)
        self.completion_table = self._make_table(
            ["省", "市", "县", "网点名称", "状态"], {3: "stretch"})
        self.ri_table = self._make_table(["省", "市", "县", "网点名称"], {3: "stretch"})
        self.jing_table = self._make_table(
            ["省", "市", "县", "网点名称", "景戳详情"], {3: "stretch", 4: "stretch"})
        self.todo_table = self._make_table(
            ["省", "市", "县", "网点名称", "日戳状态", "景戳状态"], {3: "stretch"})

        completion_page = self._wrap_table(self.completion_table, "完成度明细")
        ri_page = self._wrap_table(self.ri_table, "已集日戳列表")
        jing_page = self._wrap_table(self.jing_table, "已集景戳列表")

        todo_page = CardWidget(self)
        todo_layout = QVBoxLayout(todo_page)
        todo_layout.setContentsMargins(12, 12, 12, 12)
        todo_layout.setSpacing(8)
        todo_bar = QHBoxLayout()
        todo_bar.addWidget(StrongBodyLabel("未集列表", self))
        todo_bar.addSpacing(12)
        todo_bar.addWidget(BodyLabel("筛选未集", self))
        self.todo_filter = ComboBox(self)
        self.todo_filter.addItems(["全部", "仅未集日戳", "仅未集景戳", "日戳景戳都未集"])
        self.todo_filter.setFixedWidth(150)
        self.todo_filter.currentIndexChanged.connect(self.load_todo_table)
        todo_bar.addWidget(self.todo_filter)
        todo_bar.addStretch(1)
        self.todo_stats = CaptionLabel("", self)
        todo_bar.addWidget(self.todo_stats)
        todo_layout.addLayout(todo_bar)
        todo_layout.addWidget(self.todo_table, 1)

        for page in [completion_page, ri_page, jing_page, todo_page]:
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)

    def _make_table(self, headers: list[str], stretch: dict) -> TableWidget:
        table = TableWidget(self)
        style_table(table)
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        header = table.horizontalHeader()
        # 大表必须避免 ResizeToContents：每次 setItem 都会触发全表测量，1911 行会卡死。
        for index in range(len(headers)):
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.Stretch)
        return table

    def _wrap_table(self, table: TableWidget, title: str) -> CardWidget:
        card = CardWidget(self)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        bar = QHBoxLayout()
        bar.addWidget(StrongBodyLabel(title, self))
        bar.addStretch(1)
        if title == "已集日戳列表":
            self.ri_stats = CaptionLabel("", self)
            bar.addWidget(self.ri_stats)
        elif title == "已集景戳列表":
            self.jing_stats = CaptionLabel("", self)
            bar.addWidget(self.jing_stats)
        layout.addLayout(bar)
        layout.addWidget(table, 1)
        return card

    # ---------------- 筛选 ----------------
    def reload_filters(self):
        conn = connect(self.db_path)
        try:
            provinces = repo.list_provinces(conn)
            self.province_combo.blockSignals(True)
            self.province_combo.clear()
            self.province_combo.addItem("全部", userData="")
            for value in provinces:
                self.province_combo.addItem(value, userData=value)
            index = self.province_combo.findData(self.filter_province)
            self.province_combo.setCurrentIndex(index if index >= 0 else 0)
            if self.province_combo.currentIndex() == 0:
                self.filter_province = ""
            self.province_combo.blockSignals(False)

            cities = repo.list_cities(conn, self.filter_province)
            self.city_combo.blockSignals(True)
            self.city_combo.clear()
            self.city_combo.addItem("全部", userData="")
            for value in cities:
                self.city_combo.addItem(value, userData=value)
            index = self.city_combo.findData(self.filter_city)
            self.city_combo.setCurrentIndex(index if index >= 0 else 0)
            if self.city_combo.currentIndex() == 0:
                self.filter_city = ""
            self.city_combo.blockSignals(False)

            counties = repo.list_counties(conn, self.filter_province, self.filter_city)
            self.county_combo.blockSignals(True)
            self.county_combo.clear()
            self.county_combo.addItem("全部", userData="")
            for value in counties:
                self.county_combo.addItem(value, userData=value)
            index = self.county_combo.findData(self.filter_county)
            self.county_combo.setCurrentIndex(index if index >= 0 else 0)
            if self.county_combo.currentIndex() == 0:
                self.filter_county = ""
            self.county_combo.blockSignals(False)
        finally:
            conn.close()

    def on_province_changed(self, _index: int):
        self.filter_province = self.province_combo.currentData() or ""
        self.filter_city = ""
        self.filter_county = ""
        self.reload_filters()
        self.refresh()

    def on_city_changed(self, _index: int):
        self.filter_city = self.city_combo.currentData() or ""
        self.filter_county = ""
        self.reload_filters()
        self.refresh()

    def on_county_changed(self, _index: int):
        self.filter_county = self.county_combo.currentData() or ""
        self.refresh()

    def reset_filters(self):
        self.filter_province = ""
        self.filter_city = ""
        self.filter_county = ""
        self.reload_filters()
        self.refresh()

    def on_segment_changed(self, route_key: str):
        index = {"completion": 0, "ri": 1, "jing": 2, "todo": 3}.get(route_key, 0)
        self.stack.setCurrentIndex(index)

    # ---------------- 数据 ----------------
    def refresh(self):
        conn = connect(self.db_path)
        try:
            data = repo.completion_data(conn, self.filter_province, self.filter_city, self.filter_county)
            counts = repo.postmark_counts(conn)
            ri_rows = repo.ri_rows(conn)
            jing_rows = repo.jing_rows(conn)
        finally:
            conn.close()

        self.card_total.set_value(str(data["total"]))
        self.card_done.set_value(str(data["completed"]))
        self.card_partial.set_value(str(data["partial"]))
        self.card_todo.set_value(str(data["not_completed"]))
        self.card_rate.set_value(f"{data['rate']:.1f}%")
        self.header.set_subtitle(f"完成率 {data['rate']:.1f}% · 共 {data['total']} 个网点")
        scope = "全国" if not (self.filter_province or self.filter_city or self.filter_county) else " ".join(
            part for part in [self.filter_province, self.filter_city, self.filter_county] if part)
        self.scope_label.setText(f"统计范围：{scope}")

        self.ri_stats.setText(f"已集 {counts['ri_done']} · 未集 {counts['ri_todo']}")
        self.jing_stats.setText(
            f"已集 {counts['jing_done']} · 未集 {counts['jing_todo']} · 本局无景戳 {counts['jing_none']}")

        self.fill_completion(data["rows"])
        self.fill_simple(self.ri_table, ri_rows, 4)
        self.fill_jing(jing_rows)
        self.load_todo_table()

    def fill_completion(self, rows):
        self.completion_table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            status, kind = repo.status_text(row["Status_ri"], row["Status_jing"])
            values = [row["Province"], row["City"], row["County"], row["Sitename"], status]
            for j, value in enumerate(values):
                item = QTableWidgetItem("" if value is None else str(value))
                if j == 4:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                paint_status_item(item, kind)
                self.completion_table.setItem(i, j, item)

    def fill_simple(self, table: TableWidget, rows, columns: int):
        table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j in range(columns):
                value = row[j + 1]
                table.setItem(i, j, QTableWidgetItem("" if value is None else str(value)))

    def fill_jing(self, rows):
        self.jing_table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            values = [row["Province"], row["City"], row["County"], row["Sitename"], row["JingInformation"]]
            for j, value in enumerate(values):
                self.jing_table.setItem(i, j, QTableWidgetItem("" if value is None else str(value)))

    def load_todo_table(self):
        conn = connect(self.db_path)
        try:
            rows = repo.not_collected_rows(conn, self.todo_filter.currentIndex())
        finally:
            conn.close()
        self.todo_table.setRowCount(len(rows))
        ri_todo = jing_todo = 0
        for i, row in enumerate(rows):
            values = [row[1], row[2], row[3], row[4], row[5], row[6]]
            for j, value in enumerate(values):
                item = QTableWidgetItem("" if value is None else str(value))
                if j >= 4:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.todo_table.setItem(i, j, item)
            if row[5] == "未集":
                ri_todo += 1
            if row[6] == "未集":
                jing_todo += 1
        self.todo_stats.setText(f"共 {len(rows)} 条 · 未集日戳 {ri_todo} · 未集景戳 {jing_todo}")

    def on_theme_changed(self):
        self.refresh()