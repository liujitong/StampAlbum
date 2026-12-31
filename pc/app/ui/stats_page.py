"""统计中心：可视化概览（完成构成/活跃热力/月度趋势/省份·城市排行）+ 明细统计表与 CSV 导出。"""
from __future__ import annotations

import csv
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
                               QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import BodyLabel, CaptionLabel, ComboBox, FluentIcon, Pivot, PushButton, StrongBodyLabel

from .. import repo
from ..context import AppContext
from . import theme, widgets
from .widgets import (ActivityHeatmap, DonutChart, HBarChart, MetricCard, MonthBars, PageHeader,
                      SurfaceCard, card_title)

PIVOT_KEYS = ["日戳统计", "景戳统计", "未集统计"]


class StatsPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("StatsPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)
        root.addWidget(PageHeader("统计中心", "完成构成、活跃趋势、省份与城市排行一屏掌握，下方三张明细表支持筛选与导出 CSV"))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background: transparent; border: none;} QScrollArea > QWidget > QWidget{background: transparent;}")
        root.addWidget(scroll, 1)
        content = QWidget()
        content.setObjectName("statsContent")
        # 只作用于容器本身；不能用无选择器的 background:transparent，否则会把子表格调色板染黑
        content.setStyleSheet("QWidget#statsContent{background: transparent;}")
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 6, 8)
        body.setSpacing(14)
        scroll.setWidget(content)

        # ---------------- 指标卡
        metric_row = QHBoxLayout()
        metric_row.setSpacing(14)
        self.card_total = MetricCard("网点总数", FluentIcon.LIBRARY, "primary_soft")
        self.card_ri = MetricCard("日戳已集", FluentIcon.ACCEPT, "green_soft")
        self.card_jing = MetricCard("景戳已集", FluentIcon.PHOTO, "blue_soft")
        self.card_rate = MetricCard("综合完成率", FluentIcon.PIE_SINGLE, "amber_soft")
        for card in (self.card_total, self.card_ri, self.card_jing, self.card_rate):
            metric_row.addWidget(card, 1)
        body.addLayout(metric_row)

        # ---------------- 第一行：完成构成 + 活跃打卡
        row1 = QHBoxLayout()
        row1.setSpacing(14)
        self.donut_card = SurfaceCard()
        self.donut_card.body.addWidget(card_title("集戳完成度构成"))
        self.donut = DonutChart(center_title="网点总数")
        self.donut_card.body.addWidget(self.donut)
        self.donut_caption = CaptionLabel("")
        self.donut_card.body.addWidget(self.donut_caption)
        row1.addWidget(self.donut_card, 5)

        self.activity_card = SurfaceCard()
        act_head = QHBoxLayout()
        act_head.addWidget(card_title("活跃打卡热力"))
        act_head.addStretch(1)
        self.streak_pill = StrongBodyLabel("连续 0 天")
        act_head.addWidget(self.streak_pill)
        self.activity_card.body.addLayout(act_head)
        self.activity_sub = CaptionLabel("")
        self.activity_card.body.addWidget(self.activity_sub)
        self.heatmap = ActivityHeatmap()
        self.activity_card.body.addWidget(self.heatmap)
        row1.addWidget(self.activity_card, 6)
        body.addLayout(row1)

        # ---------------- 第二行：月度趋势 + 省份排行
        row2 = QHBoxLayout()
        row2.setSpacing(14)
        self.month_card = SurfaceCard()
        self.month_card.body.addWidget(card_title("近 12 个月活跃趋势（活跃天数）"))
        self.month_bars = MonthBars()
        self.month_card.body.addWidget(self.month_bars)
        row2.addWidget(self.month_card, 6)

        self.province_card = SurfaceCard()
        self.province_card.body.addWidget(card_title("省份完成率排行 TOP 8"))
        self.province_bars = HBarChart(color_key="primary")
        self.province_card.body.addWidget(self.province_bars)
        row2.addWidget(self.province_card, 5)
        body.addLayout(row2)

        # ---------------- 第三行：城市排行 + 覆盖与成就概览
        row3 = QHBoxLayout()
        row3.setSpacing(14)
        self.city_card = SurfaceCard()
        self.city_card.body.addWidget(card_title("城市收集排行 TOP 8（有戳网点数）"))
        self.city_bars = HBarChart(color_key="blue", label_width=126)
        self.city_card.body.addWidget(self.city_bars)
        row3.addWidget(self.city_card, 6)

        self.overview_card = SurfaceCard()
        self.overview_card.body.addWidget(card_title("覆盖与成就"))
        self.overview_labels: dict[str, StrongBodyLabel] = {}
        for key, text in (("provinces", "点亮省份"), ("cities", "到访城市"), ("counties", "到访区县"),
                          ("hours", "营业时间已收录"), ("favorites", "想去清单"), ("notes", "手写备注")):
            row = QHBoxLayout()
            row.addWidget(BodyLabel(text), 1)
            value = StrongBodyLabel("—")
            row.addWidget(value)
            self.overview_card.body.addLayout(row)
            self.overview_labels[key] = value
        self.level_label = StrongBodyLabel("—")
        self.overview_card.body.addWidget(self.level_label)
        self.ach_bar = widgets.MiniBar(0)
        self.overview_card.body.addWidget(self.ach_bar)
        self.ach_caption = CaptionLabel("")
        self.overview_card.body.addWidget(self.ach_caption)
        row3.addWidget(self.overview_card, 5)
        body.addLayout(row3)

        # ---------------- 明细表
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
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setMinimumHeight(340)
        theme.style_data_view(self.table)
        stack_layout.addWidget(self.table)
        tab_card.body.addWidget(self.table, 1)
        body.addWidget(tab_card)
        body.addStretch(1)

        self.pivot.currentItemChanged.connect(lambda _: self._on_tab_changed())
        self._current_key = "日戳统计"
        self._rows_data: list[list[str]] = []
        widgets.safe_connect(self.ctx.data_changed, self._on_data_changed, "统计中心")
        QTimer.singleShot(0, self._on_data_changed)

    def _on_data_changed(self):
        """只在统计页可见时重算；隐藏时保持惰性，导航进入时会刷新。"""
        if self.isVisible():
            self.refresh()

    def _on_tab_changed(self):
        self._current_key = self.pivot.currentRouteKey() or "日戳统计"
        self._load_tab()

    def refresh(self):
        conn = self.ctx.connect()
        try:
            overview = repo.stats_overview(conn)
            self._load_rows(conn)
        finally:
            conn.close()
        comp = overview["completion"]
        pm = overview["postmark"]
        counts = overview["coverage"]
        self.card_total.set_value(f"{comp['total']:,}", f"覆盖 {counts['provinces_total']} 个省级行政区")
        self.card_ri.set_value(f"{pm['ri_done']:,}", f"待收集 {pm['ri_todo']:,}")
        self.card_jing.set_value(f"{pm['jing_done']:,}", f"本局无景戳 {pm['jing_none']:,}")
        self.card_rate.set_value(f"{comp['rate']:.1f}%", f"已完成 {comp['completed']:,} 个网点")
        for card in (self.card_total, self.card_ri, self.card_jing, self.card_rate):
            card.refresh_theme()

        self.donut.set_data([
            ("已完成（日戳+景戳）", comp["completed"], "green"),
            ("部分完成", comp["partial"], "amber"),
            ("尚未开始", comp["not_completed"], "muted"),
        ], "网点总数")
        self.donut.update()
        self.donut_caption.setText(
            f"完成率 {comp['rate']:.1f}% · 已完成 {comp['completed']:,} · 部分 {comp['partial']:,} · 未开始 {comp['not_completed']:,}"
        )

        self.streak_pill.setText(f"连续 {overview['streak_current']} 天")
        self.activity_sub.setText(
            f"最长连续 {overview['streak_longest']} 天 · 累计活跃 {overview['active_days']} 天 · 操作 {overview['events_total']:,} 次"
        )
        self.heatmap.set_data(overview["heatmap"])
        self.month_bars.set_data(overview["months"])

        # 省份排行（按完成率取前 8）
        prov_rows = [{"label": p["province"], "value": p["rate"],
                      "text": f"{p['rate']:.1f}% · {p['completed']}/{p['total']}"}
                     for p in overview["provinces"][:8]]
        self.province_bars.set_data(prov_rows)
        city_rows = [{"label": f"{c['province']}·{c['city']}" if c["province"] else c["city"],
                      "value": c["collected"], "text": f"{c['collected']}/{c['total']} 网点"}
                     for c in overview["top_cities"][:8]]
        self.city_bars.set_data(city_rows)

        cov = overview["coverage"]
        self.overview_labels["provinces"].setText(f"{cov['provinces_lit']} / {cov['provinces_total']} · 通关 {cov['provinces_cleared']}")
        self.overview_labels["cities"].setText(f"{cov['cities_collected']} / {cov['cities_total']}")
        self.overview_labels["counties"].setText(f"{cov['counties_collected']} / {cov['counties_total']}")
        self.overview_labels["hours"].setText(f"{cov['hours_known']} / {cov['offices']}")
        self.overview_labels["favorites"].setText(f"{cov['favorites']}")
        self.overview_labels["notes"].setText(f"{cov['notes']}")
        summary = overview["achievements"]
        lv = summary["level"]
        self.level_label.setText(
            f"Lv.{lv['level']} {lv['title']} · {summary['points']} / {summary['max_points']} 积分"
        )
        self.ach_bar.set_value(lv["progress"])
        self.ach_caption.setText(
            f"成就 {summary['unlocked']} / {summary['total']} · 下一等级「{lv['next_title']}」还差 "
            f"{max(0, lv['next_points'] - summary['points'])} 积分"
        )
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
        widgets.toast(self, "success", f"已导出 {len(rows)} 条记录")

    def on_theme_changed(self):
        self.refresh()