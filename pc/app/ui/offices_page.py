"""网点管理：全字段搜索/筛选/排序、分页表格、详情侧栏（编辑资料、跑戳记录、戳图、定位）。"""
from __future__ import annotations

import io
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QFormLayout, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, FluentIcon, LineEdit,
                            PrimaryPushButton, PushButton, SearchLineEdit, StrongBodyLabel,
                            SwitchButton, TransparentToolButton)

from .. import backup, geo, repo
from ..context import AppContext
from . import theme, widgets
from .dialogs import AddOfficeDialog, ImageViewerDialog
from .widgets import EmptyState, PageHeader, PillLabel, SurfaceCard, card_title, precision_label


class ClickableLabel(QLabel):
    clicked = Signal()
    rightClicked = Signal()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        elif event.button() == Qt.MouseButton.RightButton:
            self.rightClicked.emit()
        super().mousePressEvent(event)


class OfficeEditDialog(QDialog):
    def __init__(self, office, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑网点资料")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(widgets.SubtitleLabel("编辑网点资料"))
        form = QFormLayout()
        form.setSpacing(8)
        self.fields: dict[str, QLineEdit] = {}
        for key, label, value in (
            ("Province", "省份", office["Province"]), ("City", "城市", office["City"]),
            ("County", "区县", office["County"]), ("Sitename", "网点名称", office["Sitename"]),
            ("SiteSuffix", "名称后缀", office["SiteSuffix"]), ("ZipCode", "邮编", office["ZipCode"]),
            ("Address", "地址", office["Address"]), ("Phone", "电话", office["Phone"]),
            ("Time", "营业时间", office["Time"]),
        ):
            edit = LineEdit()
            edit.setText(str(value or ""))
            self.fields[key] = edit
            form.addRow(label, edit)
        self.jinrong_combo = ComboBox()
        self.jinrong_combo.addItems(["是", "否"])
        current_jr = (office["Jinrong"] or "").strip()
        self.jinrong_combo.setCurrentText("是" if current_jr in ("是", "1", "true", "True") else "否")
        if current_jr and current_jr not in ("是", "否"):
            self.jinrong_combo.addItem(current_jr)
            self.jinrong_combo.setCurrentText(current_jr)
        form.addRow("金融业务", self.jinrong_combo)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = PushButton("取消")
        cancel.clicked.connect(self.reject)
        ok = PrimaryPushButton("保存")
        ok.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        layout.addLayout(buttons)

    def values(self) -> list[str]:
        return [
            self.fields["Province"].text().strip(), self.fields["City"].text().strip(),
            self.fields["County"].text().strip(), self.fields["Sitename"].text().strip(),
            self.fields["SiteSuffix"].text().strip(), self.fields["ZipCode"].text().strip(),
            self.fields["Address"].text().strip(), self.jinrong_combo.currentText().strip(),
            self.fields["Phone"].text().strip(), self.fields["Time"].text().strip(),
        ]


class OfficesPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("OfficesPage")
        self.page_size = int(ctx.settings.get("page_size") or 20)
        self.offset = 0
        self.total = 0
        self.current_id: int | None = None
        self._rows: list = []
        self._images: list = []
        self._loading = False
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(280)
        self._search_timer.timeout.connect(self._reset_and_query)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)

        header = PageHeader("网点管理", "搜索、筛选并维护每一个邮政网点的资料与跑戳记录")
        add_btn = PushButton(FluentIcon.ADD, "新增网点")
        add_btn.clicked.connect(self._add_office)
        export_btn = PushButton(FluentIcon.SAVE_AS, "导出 CSV")
        export_btn.clicked.connect(self._export_csv)
        update_btn = PrimaryPushButton(FluentIcon.CLOUD, "官网更新")
        update_btn.clicked.connect(lambda: ctx.navigate("update"))
        header.actions_layout.addWidget(add_btn)
        header.actions_layout.addWidget(export_btn)
        header.actions_layout.addWidget(update_btn)
        root.addWidget(header)

        # ---------------- 筛选区
        filter_card = SurfaceCard(padding=12)
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.search_edit = SearchLineEdit()
        self.search_edit.setPlaceholderText("搜索网点名称 / 地址 / 邮编 / 电话 / 区县")
        self.search_edit.setMinimumWidth(260)
        self.search_edit.textChanged.connect(lambda _: self._search_timer.start())
        self.province_combo = ComboBox()
        self.province_combo.setMinimumWidth(118)
        self.city_combo = ComboBox()
        self.city_combo.setMinimumWidth(110)
        self.county_combo = ComboBox()
        self.county_combo.setMinimumWidth(100)
        self.status_combo = ComboBox()
        self.status_combo.setMinimumWidth(128)
        self.status_combo.addItems([x[0] for x in self.STATUS_OPTIONS])
        self.sort_combo = ComboBox()
        self.sort_combo.addItems(["按编号", "按地区", "按名称", "最近更新"])
        self.fav_check = CheckBox("只看想去")
        reset_btn = TransparentToolButton(FluentIcon.ROTATE)
        reset_btn.setToolTip("重置筛选")
        reset_btn.clicked.connect(self._reset_filters)
        for widget in (self.search_edit, self.province_combo, self.city_combo, self.county_combo,
                       self.status_combo, self.sort_combo, self.fav_check, reset_btn):
            row1.addWidget(widget)
        row1.addStretch(1)
        filter_card.body.addLayout(row1)
        row2 = QHBoxLayout()
        self.count_label = CaptionLabel("共 0 条")
        self.page_label = CaptionLabel("第 1 / 1 页")
        self.prev_btn = PushButton("上一页")
        self.next_btn = PushButton("下一页")
        self.prev_btn.clicked.connect(lambda: self._turn_page(-1))
        self.next_btn.clicked.connect(lambda: self._turn_page(1))
        row2.addWidget(self.count_label)
        row2.addStretch(1)
        row2.addWidget(self.page_label)
        row2.addWidget(self.prev_btn)
        row2.addWidget(self.next_btn)
        filter_card.body.addLayout(row2)
        root.addWidget(filter_card)

        # ---------------- 主体：表格 + 详情
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)
        splitter.setStyleSheet("QSplitter::handle{background: transparent;}")

        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(["想去", "省份", "城市", "区县", "网点名称", "邮编", "地址", "日戳", "景戳", "定位"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(False)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.verticalHeader().setDefaultSectionSize(40)
        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header_view.setStretchLastSection(False)
        widths = [52, 86, 86, 86, 170, 70, 230, 62, 62, 78]
        for index, width in enumerate(widths):
            self.table.setColumnWidth(index, width)
        header_view.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._on_selection)
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.cellDoubleClicked.connect(lambda row, col: self._open_viewer_for_row(row))
        splitter.addWidget(self.table)

        # 详情侧栏
        detail_scroll = QScrollArea()
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        detail_scroll.setStyleSheet("QScrollArea{background: transparent; border: none;}")
        detail_scroll.setMinimumWidth(360)
        detail_scroll.setMaximumWidth(420)
        self.detail_container = QWidget()
        self.detail_container.setStyleSheet("background: transparent;")
        self.detail_layout = QVBoxLayout(self.detail_container)
        self.detail_layout.setContentsMargins(0, 0, 0, 0)
        self.detail_layout.setSpacing(12)
        detail_scroll.setWidget(self.detail_container)
        splitter.addWidget(detail_scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        root.addWidget(splitter, 1)

        self._build_detail_empty()
        self._reload_filters()
        self.connect_filter_signals()
        QTimer.singleShot(0, self.refresh)

    STATUS_OPTIONS = [
        ("全部状态", ""), ("全集（日戳+景戳）", "done"), ("部分完成", "partial"), ("未集", "todo"),
        ("日戳已集", "ri_done"), ("日戳未集", "ri_todo"), ("景戳已集", "jing_done"),
        ("景戳未集", "jing_todo"),
    ]
    SORT_OPTIONS = ["id", "region", "name", "updated"]

    # ------------------------------------------------------------ 筛选
    def _reload_filters(self) -> None:
        conn = self.ctx.connect()
        try:
            provinces = repo.list_provinces(conn)
        finally:
            conn.close()
        current_province = self.province_combo.currentText()
        self.province_combo.blockSignals(True)
        self.province_combo.clear()
        self.province_combo.addItem("全部省份")
        self.province_combo.addItems(provinces)
        if current_province and current_province in provinces:
            self.province_combo.setCurrentText(current_province)
        self.province_combo.blockSignals(False)
        self._reload_cities()

    def _reload_cities(self) -> None:
        province = self._province()
        conn = self.ctx.connect()
        try:
            cities = repo.list_cities(conn, province)
        finally:
            conn.close()
        current = self.city_combo.currentText()
        self.city_combo.blockSignals(True)
        self.city_combo.clear()
        self.city_combo.addItem("全部城市")
        self.city_combo.addItems(cities)
        if current and current in cities:
            self.city_combo.setCurrentText(current)
        self.city_combo.blockSignals(False)
        self._reload_counties()

    def _reload_counties(self) -> None:
        conn = self.ctx.connect()
        try:
            counties = repo.list_counties(conn, self._province(), self._city())
        finally:
            conn.close()
        current = self.county_combo.currentText()
        self.county_combo.blockSignals(True)
        self.county_combo.clear()
        self.county_combo.addItem("全部区县")
        self.county_combo.addItems(counties)
        if current and current in counties:
            self.county_combo.setCurrentText(current)
        self.county_combo.blockSignals(False)

    def _province(self) -> str:
        text = self.province_combo.currentText()
        return "" if text in ("", "全部省份") else text

    def _city(self) -> str:
        text = self.city_combo.currentText()
        return "" if text in ("", "全部城市") else text

    def _county(self) -> str:
        text = self.county_combo.currentText()
        return "" if text in ("", "全部区县") else text

    def _status(self) -> str:
        index = self.status_combo.currentIndex()
        if 0 <= index < len(self.STATUS_OPTIONS):
            return self.STATUS_OPTIONS[index][1]
        return ""

    def _sort(self) -> str:
        return self.SORT_OPTIONS[max(0, self.sort_combo.currentIndex())]

    def _reset_filters(self) -> None:
        for widget in (self.search_edit,):
            widget.blockSignals(True)
            widget.clear()
            widget.blockSignals(False)
        self.status_combo.setCurrentIndex(0)
        self.sort_combo.setCurrentIndex(0)
        self.fav_check.setChecked(False)
        self.province_combo.blockSignals(True)
        self.province_combo.setCurrentIndex(0)
        self.province_combo.blockSignals(False)
        self._reload_cities()
        self._reset_and_query()

    def _reset_and_query(self) -> None:
        self.offset = 0
        self.refresh()

    def _turn_page(self, delta: int) -> None:
        new_offset = self.offset + delta * self.page_size
        if 0 <= new_offset < max(self.total, 1):
            self.offset = new_offset
            self.refresh()

    def connect_filter_signals(self) -> None:
        self.province_combo.currentIndexChanged.connect(self._on_province_changed)
        self.city_combo.currentIndexChanged.connect(self._on_city_changed)
        self.county_combo.currentIndexChanged.connect(self._reset_and_query)
        self.status_combo.currentIndexChanged.connect(self._reset_and_query)
        self.sort_combo.currentIndexChanged.connect(self._reset_and_query)
        self.fav_check.stateChanged.connect(self._reset_and_query)

    def _on_province_changed(self) -> None:
        self._reload_cities()
        self._reset_and_query()

    def _on_city_changed(self) -> None:
        self._reload_counties()
        self._reset_and_query()

    # ------------------------------------------------------------ 查询与表格
    def refresh(self) -> None:
        conn = self.ctx.connect()
        try:
            total = repo.count_offices(conn, self.search_edit.text(), self._province(), self._city(),
                                       self._county(), self._status(), self.fav_check.isChecked())
            max_page = max(1, (total + self.page_size - 1) // self.page_size)
            if self.offset >= total and total > 0:
                self.offset = (max_page - 1) * self.page_size
            rows = repo.list_offices(conn, self.search_edit.text(), self._province(), self._city(),
                                     self._county(), self.page_size, self.offset, self._status(),
                                     self.fav_check.isChecked(), self._sort())
        finally:
            conn.close()
        self.total = total
        self._rows = list(rows)
        self._loading = True
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        star_color = theme.palette()["amber"]
        fav_color = theme.palette()["primary"]
        for row_index, row in enumerate(rows):
            ri, jing = row["Status_ri"] or 0, row["Status_jing"] or 0
            status, kind = repo.status_text(ri, jing)
            coords_ok = row["Latitude"] is not None and row["Longitude"] is not None
            values = [
                "★" if row["Favorite"] else "☆",
                row["Province"] or "", row["City"] or "", row["County"] or "",
                row["Sitename"] or "", row["ZipCode"] or "", row["Address"] or "",
                "已集" if ri == 1 else "未集",
                {0: "未集", 1: "已集", 2: "无景戳"}.get(jing, "未集"),
                "已定位" if coords_ok else "—",
            ]
            for col, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row["ID"])
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    item.setForeground(QColor(star_color if row["Favorite"] else theme.palette()["muted"]))
                if col in (7, 8):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if (col == 7 and ri == 1) or (col == 8 and jing == 1):
                        item.setForeground(QColor(theme.palette()["green"]))
                    elif (col == 7 and ri == 0) or (col == 8 and jing == 0):
                        item.setForeground(QColor(theme.palette()["red"]))
                    else:
                        item.setForeground(QColor(theme.palette()["muted"]))
                if col == 9:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    item.setForeground(QColor(theme.palette()["primary"] if coords_ok else theme.palette()["muted"]))
                if col == 4:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(row_index, col, item)
        self._loading = False
        max_page = max(1, (total + self.page_size - 1) // self.page_size)
        current_page = self.offset // self.page_size + 1
        self.count_label.setText(f"共 {total:,} 条 · 每页 {self.page_size} 条 · 已选筛选 {self._status() or '全部'}")
        self.page_label.setText(f"第 {current_page} / {max_page} 页")
        self.prev_btn.setEnabled(self.offset > 0)
        self.next_btn.setEnabled(self.offset + self.page_size < total)
        if self.current_id is not None:
            for row_index, row in enumerate(rows):
                if row["ID"] == self.current_id:
                    self.table.selectRow(row_index)
                    break
        self._render_detail()

    def _on_cell_clicked(self, row: int, col: int) -> None:
        if col != 0 or row < 0 or row >= len(self._rows):
            return
        office_id = self._rows[row]["ID"]
        conn = self.ctx.connect()
        try:
            new_state = repo.set_favorite(conn, office_id)
        finally:
            conn.close()
        widgets.toast(self, "success", "已加入想去清单" if new_state else "已移出想去清单")
        self.refresh()
        self._render_detail()
        self.ctx.notify_data_changed()

    def _on_selection(self) -> None:
        if self._loading:
            return
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self.current_id = None
            self._render_detail()
            return
        index = rows[0].row()
        if 0 <= index < len(self._rows):
            self.current_id = self._rows[index]["ID"]
            self._render_detail()

    # ------------------------------------------------------------ 详情
    def _clear_detail(self) -> None:
        while self.detail_layout.count():
            item = self.detail_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def _build_detail_empty(self) -> None:
        self._clear_detail()
        empty = EmptyState(FluentIcon.DOCUMENT, "选择一个网点", "在左侧列表中点击任意网点，即可查看资料、记录跑戳与上传戳图。")
        empty.setMinimumHeight(320)
        self.detail_layout.addWidget(empty)
        self.detail_layout.addStretch(1)

    def _render_detail(self) -> None:
        if self.current_id is None:
            self._build_detail_empty()
            return
        conn = self.ctx.connect()
        try:
            office = repo.get_office(conn, self.current_id)
            images = repo.list_images(conn, self.current_id) if office else []
        finally:
            conn.close()
        if not office:
            self.current_id = None
            self._build_detail_empty()
            return
        self._images = [(row["ID"], bytes(row["img"])) for row in images if row["img"] is not None]
        self._clear_detail()
        ri, jing = office["Status_ri"] or 0, office["Status_jing"] or 0
        status, kind = repo.status_text(ri, jing)

        card = SurfaceCard(padding=16)
        title_row = QHBoxLayout()
        name_label = StrongBodyLabel(office["Sitename"] or "未命名网点")
        name_label.setWordWrap(True)
        font = name_label.font()
        font.setPixelSize(18)
        font.setBold(True)
        name_label.setFont(font)
        title_row.addWidget(name_label, 1)
        fav_btn = TransparentToolButton(FluentIcon.HEART)
        fav_btn.setToolTip("取消想去" if office["Favorite"] else "加入想去清单")
        if office["Favorite"]:
            fav_btn.setStyleSheet(f"color: {theme.palette()['amber']};")
        fav_btn.clicked.connect(self._toggle_favorite)
        title_row.addWidget(fav_btn)
        card.body.addLayout(title_row)
        region = " · ".join(x for x in (office["Province"], office["City"], office["County"]) if x)
        card.body.addWidget(CaptionLabel(region))
        pill_row = QHBoxLayout()
        pill_row.addWidget(PillLabel(status, kind))
        if office["Favorite"]:
            pill_row.addWidget(PillLabel("想去", "amber"))
        if office["SiteSuffix"]:
            pill_row.addWidget(PillLabel(office["SiteSuffix"], "red"))
        pill_row.addStretch(1)
        card.body.addLayout(pill_row)

        form = QFormLayout()
        form.setSpacing(6)
        for label, value in (("邮编", office["ZipCode"]), ("金融业务", office["Jinrong"]),
                             ("电话", office["Phone"]), ("营业时间", office["Time"]),
                             ("地址", office["Address"])):
            value_label = BodyLabel(str(value or "—"))
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(CaptionLabel(label), value_label)
        card.body.addLayout(form)

        # 定位
        has_geo = office["Latitude"] is not None and office["Longitude"] is not None
        geo_label = CaptionLabel(
            f"坐标 {office['Longitude']:.5f}, {office['Latitude']:.5f} · {precision_label(office['GeoPrecision'])}"
            if has_geo else "尚未定位（可在邮戳地图中一键定位）"
        )
        card.body.addWidget(geo_label)
        geo_row = QHBoxLayout()
        geo_row.setSpacing(6)
        map_btn = PushButton("地图查看")
        map_btn.setEnabled(has_geo)
        map_btn.clicked.connect(lambda: self._open_in_map(office["ID"]))
        amap_btn = PushButton("高德打开")
        amap_btn.setEnabled(has_geo)
        amap_btn.clicked.connect(lambda: self._open_amap(office))
        clear_geo_btn = PushButton("清除定位")
        clear_geo_btn.setEnabled(has_geo)
        clear_geo_btn.clicked.connect(self._clear_geo)
        geo_row.addWidget(map_btn)
        geo_row.addWidget(amap_btn)
        geo_row.addWidget(clear_geo_btn)
        geo_row.addStretch(1)
        card.body.addLayout(geo_row)

        action_row = QHBoxLayout()
        edit_btn = PushButton(FluentIcon.EDIT, "编辑资料")
        edit_btn.clicked.connect(self._edit_office)
        delete_btn = PushButton(FluentIcon.DELETE, "删除")
        delete_btn.clicked.connect(self._delete_office)
        action_row.addWidget(edit_btn)
        action_row.addWidget(delete_btn)
        action_row.addStretch(1)
        card.body.addLayout(action_row)
        self.detail_layout.addWidget(card)

        # 跑戳记录
        pm_card = SurfaceCard(padding=16)
        pm_card.body.addWidget(card_title("跑戳记录"))
        ri_switch = SwitchButton()
        ri_switch.setOnText("已收集")
        ri_switch.setOffText("未收集")
        ri_switch.setChecked(ri == 1)
        ri_row = QHBoxLayout()
        ri_row.addWidget(BodyLabel("日戳"))
        ri_row.addStretch(1)
        ri_row.addWidget(ri_switch)
        pm_card.body.addLayout(ri_row)
        jing_combo = ComboBox()
        jing_combo.addItems(["未收集", "已收集", "本局无景戳"])
        jing_combo.setCurrentIndex({0: 0, 1: 1, 2: 2}.get(jing, 0))
        jing_row = QHBoxLayout()
        jing_row.addWidget(BodyLabel("风景戳"))
        jing_row.addStretch(1)
        jing_row.addWidget(jing_combo)
        pm_card.body.addLayout(jing_row)
        note_edit = LineEdit()
        note_edit.setPlaceholderText("备注（如：跑戳日期、戳况）")
        note_edit.setText(office["Note"] or "")
        pm_card.body.addWidget(note_edit)
        jing_edit = LineEdit()
        jing_edit.setPlaceholderText("景戳信息（可选）")
        jing_edit.setText(office["JingInformation"] or "")
        pm_card.body.addWidget(jing_edit)
        save_btn = PrimaryPushButton(FluentIcon.SAVE, "保存跑戳记录")
        save_btn.clicked.connect(lambda: self._save_postmark(ri_switch, jing_combo, note_edit, jing_edit))
        pm_card.body.addWidget(save_btn)
        self.detail_layout.addWidget(pm_card)

        # 戳图
        img_card = SurfaceCard(padding=16)
        img_head = QHBoxLayout()
        img_head.addWidget(card_title(f"戳卡图片（{len(self._images)}）"))
        img_head.addStretch(1)
        add_img_btn = PushButton(FluentIcon.ADD, "添加")
        add_img_btn.clicked.connect(self._add_images)
        img_head.addWidget(add_img_btn)
        img_card.body.addLayout(img_head)
        if not self._images:
            img_card.body.addWidget(CaptionLabel("还没有戳图，点击「添加」上传清晰戳卡，支持多选。"))
        else:
            grid = QHBoxLayout()
            grid.setSpacing(8)
            for idx, (image_id, data) in enumerate(self._images[:4]):
                pixmap = QPixmap()
                pixmap.loadFromData(data)
                thumb = ClickableLabel()
                thumb.setFixedSize(68, 68)
                thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
                thumb.setStyleSheet(f"border: 1px solid {theme.palette()['border']}; border-radius: 8px; background: {theme.palette()['surface_alt']};")
                if not pixmap.isNull():
                    thumb.setPixmap(pixmap.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio,
                                                  Qt.TransformationMode.SmoothTransformation))
                thumb.setToolTip("点击查看大图 · 右键删除")
                thumb.clicked.connect(lambda i=idx: self._open_viewer(i))
                thumb.rightClicked.connect(lambda i=image_id: self._delete_image(i))
                grid.addWidget(thumb)
            if len(self._images) > 4:
                more = CaptionLabel(f"+{len(self._images) - 4}")
                grid.addWidget(more)
            grid.addStretch(1)
            img_card.body.addLayout(grid)
        self.detail_layout.addWidget(img_card)
        self.detail_layout.addStretch(1)

    def _toggle_favorite(self) -> None:
        if self.current_id is None:
            return
        conn = self.ctx.connect()
        try:
            state = repo.set_favorite(conn, self.current_id)
        finally:
            conn.close()
        widgets.toast(self, "success", "已加入想去清单" if state else "已移出想去清单")
        self.refresh()
        self.ctx.notify_data_changed()

    def _save_postmark(self, ri_switch, jing_combo, note_edit, jing_edit) -> None:
        if self.current_id is None:
            return
        conn = self.ctx.connect()
        try:
            repo.save_postmark(
                conn, self.current_id, 1 if ri_switch.isChecked() else 0, note_edit.text().strip(),
                int(jing_combo.currentIndex()), jing_edit.text().strip(),
            )
            self.ctx.log("edit", f"更新跑戳记录：{self._rows_name()}")
        finally:
            conn.close()
        widgets.toast(self, "success", "跑戳记录已保存")
        self.refresh()
        self.ctx.notify_data_changed()

    def _rows_name(self) -> str:
        for row in self._rows:
            if row["ID"] == self.current_id:
                return f"{row['Province'] or ''} {row['County'] or ''} {row['Sitename'] or ''}".strip()
        return f"网点 #{self.current_id}"

    def _add_images(self) -> None:
        if self.current_id is None:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "选择戳卡图片", "", "图片 (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not paths:
            return
        added = 0
        conn = self.ctx.connect()
        try:
            for path in paths:
                try:
                    with open(path, "rb") as handle:
                        data = handle.read()
                    normalized = self._normalize_image(data)
                    if normalized:
                        repo.add_image(conn, self.current_id, normalized)
                        added += 1
                except Exception:
                    continue
            if added:
                self.ctx.log("edit", f"添加戳图 {added} 张：{self._rows_name()}")
        finally:
            conn.close()
        if added:
            widgets.toast(self, "success", f"已添加 {added} 张戳图")
            self.refresh()
            self.ctx.notify_data_changed()
        else:
            widgets.toast(self, "warning", "未能读取所选图片")

    @staticmethod
    def _normalize_image(data: bytes) -> bytes | None:
        try:
            from PIL import Image
            image = Image.open(io.BytesIO(data))
            image.load()
            image.thumbnail((1600, 1600))
            if image.mode in ("RGBA", "LA", "P"):
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.split()[-1])
                image = background
            elif image.mode != "RGB":
                image = image.convert("RGB")
            out = io.BytesIO()
            image.save(out, format="JPEG", quality=86, optimize=True)
            result = out.getvalue()
            return result if len(result) <= 8 * 1024 * 1024 else None
        except Exception:
            return data if len(data) <= 8 * 1024 * 1024 else None

    def _open_viewer(self, index: int) -> None:
        if not self._images:
            return
        payload = [(data, f"{self._rows_name()} · 戳图 {i + 1}") for i, (_, data) in enumerate(self._images)]
        dialog = ImageViewerDialog(payload, index, self)
        dialog.exec()

    def _open_viewer_for_row(self, row: int) -> None:
        if row < 0 or row >= len(self._rows):
            return
        office_id = self._rows[row]["ID"]
        if self.current_id != office_id:
            self.current_id = office_id
            self._render_detail()
        if self._images:
            self._open_viewer(0)

    def _delete_image(self, image_id: int) -> None:
        if not widgets.confirm(self, "删除戳图", "确定删除这张戳图吗？删除会同步到其他设备。", "删除", "取消"):
            return
        conn = self.ctx.connect()
        try:
            repo.delete_image(conn, image_id)
        finally:
            conn.close()
        widgets.toast(self, "success", "戳图已删除")
        self.refresh()
        self.ctx.notify_data_changed()

    def _open_in_map(self, office_id: int) -> None:
        self.ctx.navigate("map")
        if self.ctx.main_window is not None:
            page = self.ctx.main_window.pages.get("map")
            if page is not None:
                page.focus_office(office_id)

    def _open_amap(self, office) -> None:
        if office["Latitude"] is None or office["Longitude"] is None:
            return
        url = geo.amap_marker_url(office["Longitude"], office["Latitude"],
                                  f"{office['Sitename'] or ''}（{office['County'] or ''}）")
        QDesktopServices.openUrl(url)

    def _clear_geo(self) -> None:
        if self.current_id is None:
            return
        conn = self.ctx.connect()
        try:
            repo.clear_office_geo(conn, self.current_id)
        finally:
            conn.close()
        widgets.toast(self, "info", "已清除该网点的定位")
        self.refresh()
        self.ctx.notify_data_changed()

    def _edit_office(self) -> None:
        if self.current_id is None:
            return
        conn = self.ctx.connect()
        try:
            office = repo.get_office(conn, self.current_id)
        finally:
            conn.close()
        if not office:
            return
        dialog = OfficeEditDialog(office, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            conn = self.ctx.connect()
            try:
                repo.save_office(conn, self.current_id, dialog.values())
                self.ctx.log("edit", f"编辑资料：{dialog.values()[3]}")
            finally:
                conn.close()
            widgets.toast(self, "success", "资料已保存")
            self._reload_filters()
            self.refresh()
            self.ctx.notify_data_changed()

    def _delete_office(self) -> None:
        if self.current_id is None:
            return
        if not widgets.confirm(self, "删除网点", "删除后该网点的跑戳记录与戳图也会标记删除，并同步到其他设备。建议先导出备份。",
                               "删除", "取消"):
            return
        conn = self.ctx.connect()
        try:
            repo.delete_office(conn, self.current_id)
        finally:
            conn.close()
        self.current_id = None
        widgets.toast(self, "success", "网点已删除")
        self.refresh()
        self.ctx.notify_data_changed()

    def _add_office(self) -> None:
        dialog = AddOfficeDialog(self, self._province(), self._city(), self._county())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            province, city, county, name = dialog.data()
            conn = self.ctx.connect()
            try:
                new_id = repo.add_office(conn, province, city, county, name)
            finally:
                conn.close()
            widgets.toast(self, "success", "网点已新增")
            self.current_id = new_id
            self._reload_filters()
            self.refresh()
            self.ctx.notify_data_changed()

    def _export_csv(self) -> None:
        default_name = f"网点数据_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "导出 CSV", default_name, "CSV 文件 (*.csv)")
        if not path:
            return
        conn = self.ctx.connect()
        try:
            count = backup.export_csv(conn, path)
        finally:
            conn.close()
        self.ctx.log("sync", f"导出 CSV：{count} 条网点 → {path}")
        widgets.toast(self, "success", f"已导出 {count} 条网点数据")
        self.ctx.notify_data_changed()

    def focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def on_theme_changed(self) -> None:
        self.refresh()