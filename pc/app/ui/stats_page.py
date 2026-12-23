"""统计页：日戳 / 景戳 / 未集三张统计表，可导出 CSV。"""
from __future__ import annotations

import csv
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import CaptionLabel, ComboBox, FluentIcon, Pivot, PushButton

from .. import repo
from ..context import AppContext
from .widgets import MetricCard, PageHeader, SurfaceCard, card_title

PIVOT_KEYS = ["日戳统计", "景戳统计", "未集统计"]


class StatsPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("StatsPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)
        root.addWidget(PageHeader("统计中心", "三张表看清收集进度，支持按条件筛选与导出 CSV"))

        metric_row = QHBoxLayout()
        metric_row.setSpacing(14)
        self.card_total = MetricCard("网点总数", FluentIcon.LIBRARY, "primary_soft")
        self.card_ri = MetricCard("日戳已集", FluentIcon.ACCEPT, "green_soft")
        self.card_jing = MetricCard("景戳已集", FluentIcon.PHOTO, "blue_soft")
        self.card_rate = MetricCard("综合完成率", FluentIcon.PIE_SINGLE, "amber_soft")
        for card in (self.card_total, self.card_ri, self.card_jing, self.card_rate):
            metric_row.addWidget(card, 1)
        root.addLayout(metric_row)

        tab_card = SurfaceCard(padding=14)
        top = QHBoxLayout()
        self.pivot = Pivot()
        for key in PIVOT_KEYS:
            self.pivot.addItem(routeKey=key, text=key)
        top.addWidget(self.pivot)
        top.addStretch(1)
        self.filter_combo = ComboBox()
        self.filter_combo.addItems(["全部未集", "未集日戳", "未集景戳", "日戳景戳都未集"])
        self.filter_combo.currentIndexChanged.connect(lambda _: self._load_tab())
        self.export_btn = PushButton(FluentIcon.SAVE_AS, "导出当前表")
        self.export_btn.clicked.connect(self._export_current)
        top.addWidget(self.filter_combo)
        top.addWidget(self.export_btn)
        tab_card.body.addLayout(top)
        self.info_label = CaptionLabel("")
        tab_card.body.addWidget(self.info_label)

        self.stack = QWidget()
        stack_layout = QVBoxLayout(self.stack)
        stack_layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 3)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        stack_layout.addWidget(self.table)
        tab_card.body.addWidget(self.table, 1)
        root.addWidget(tab_card, 1)

        self.pivot.currentItemChanged.connect(lambda _: self._on_tab_changed())
        self._current_key = "日戳统计"
        self._rows_data: list[list[str]] = []
        self.refresh()

    def _on_tab_changed(self):
        self._current_key = self.pivot.currentRouteKey() or "日戳统计"
        self._load_tab()

    def refresh(self):
        conn = self.ctx.connect()
        try:
            stats = repo.dashboard_stats(conn)
            self._load_rows(conn)
        finally:
            conn.close()
        counts = stats["counts"]
        pm = stats["postmark"]
        self.card_total.set_value(f"{counts['offices']:,}")
        self.card_ri.set_value(f"{pm['ri_done']:,}")
        self.card_jing.set_value(f"{pm['jing_done']:,}")
        self.card_rate.set_value(f"{stats['completion']['rate']:.1f}%")
        for card in (self.card_total, self.card_ri, self.card_jing, self.card_rate):
            card.refresh_theme()
        self._load_tab()

    def _load_rows(self, conn):
        self._ri_rows = [[r[1] or "", r[2] or "", r[3] or "", r[4] or ""] for r in repo.ri_rows(conn)]
        self._jing_rows = [[r[1] or "", r[2] or "", r[3] or "", r[4] or "", r[5] or ""] for r in repo.jing_rows(conn)]
        self._not_rows = {
            0: [[r[1] or "", r[2] or "", r[3] or "", r[4] or "", r[5] or "", r[6] or ""]
                for r in repo.not_collected_rows(conn, 0)],
        }
        self._not_conn_ready = True

    def _get_not_rows(self, filter_type: int):
        if filter_type == 0:
            return self._not_rows[0]
        conn = self.ctx.connect()
        try:
            return [[r[1] or "", r[2] or "", r[3] or "", r[4] or "", r[5] or "", r[6] or ""]
                    for r in repo.not_collected_rows(conn, filter_type)]
        finally:
            conn.close()

    def _load_tab(self):
        key = self._current_key
        is_not = key == "未集统计"
        self.filter_combo.setVisible(is_not)
        if key == "日戳统计":
            headers = ["省份", "城市", "区县", "已集日戳网点"]
            data = self._ri_rows
        elif key == "景戳统计":
            headers = ["省份", "城市", "区县", "已集景戳网点", "景戳信息"]
            data = self._jing_rows
        else:
            headers = ["省份", "城市", "区县", "网点名称", "日戳状态", "景戳状态"]
            filter_type = max(0, self.filter_combo.currentIndex())
            data = self._get_not_rows(filter_type)
        self._rows_data = data
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(data))
        for r_index, row in enumerate(data):
            for c_index, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                if len(headers) > 4 and c_index >= 4:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(r_index, c_index, item)
        self.info_label.setText(f"{key} · 共 {len(data):,} 条")
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(len(headers) - 1 if key == "景戳统计" else 1,
                                                           QHeaderView.ResizeMode.Stretch)

    def _export_current(self):
        default_name = f"{self._current_key}_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "导出统计表", default_name, "CSV 文件 (*.csv)")
        if not path:
            return
        conn = self.ctx.connect()
        try:
            if self._current_key == "日戳统计":
                rows = [[r[1] or "", r[2] or "", r[3] or "", r[4] or ""] for r in repo.ri_rows(conn)]
                headers = ["省份", "城市", "区县", "已集日戳网点"]
            elif self._current_key == "景戳统计":
                rows = [[r[1] or "", r[2] or "", r[3] or "", r[4] or "", r[5] or ""] for r in repo.jing_rows(conn)]
                headers = ["省份", "城市", "区县", "已集景戳网点", "景戳信息"]
            else:
                filter_type = max(0, self.filter_combo.currentIndex())
                rows = [[r[1] or "", r[2] or "", r[3] or "", r[4] or "", r[5] or "", r[6] or ""]
                        for r in repo.not_collected_rows(conn, filter_type)]
                headers = ["省份", "城市", "区县", "网点名称", "日戳状态", "景戳状态"]
        finally:
            conn.close()
        with open(path, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(headers)
            writer.writerows(rows)
        from . import widgets
        widgets.toast(self, "success", f"已导出 {len(rows)} 条记录")

    def on_theme_changed(self):
        self.refresh()