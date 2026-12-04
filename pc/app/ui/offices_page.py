"""网点管理页：检索、分页、详情、跑戳记录、戳图、官网更新。"""
from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QListWidget,
    QListWidgetItem, QScrollArea, QSplitter, QTableWidgetItem, QVBoxLayout, QWidget,
)

from qfluentwidgets import (
    BodyLabel, CaptionLabel, CardWidget, ComboBox, FluentIcon as FIF, LineEdit,
    PrimaryPushButton, PushButton, SearchLineEdit,
    StrongBodyLabel, TableWidget, TextEdit,
)

from .. import official, repo
from ..db import connect
from .dialogs import (
    AddOfficeDialog, CompareDialog, FetchSingleWorker, ImageViewer,
    ImportWebDialog, ask, toast,
)
from .theme import paint_status_item, style_table
from .widgets import LegendChip, PageHeader


class OfficesPage(QWidget):
    def __init__(self, db_path: str, settings: dict, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.settings = settings
        self.current_post_id: Optional[int] = None
        self.current_page = 0
        self.page_size = int(settings.get("page_size", 20) or 20)
        self.total_records = 0
        self.search_text = ""
        self.filter_province = ""
        self.filter_city = ""
        self.filter_county = ""
        self.fetch_worker: Optional[FetchSingleWorker] = None
        self.image_info: dict = {}
        self.setObjectName("officesPage")
        self.build_ui()
        self.refresh_table()

    # ---------------- 界面 ----------------
    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        self.header = PageHeader("网点管理", "正在加载…", self)
        top.addWidget(self.header, 1)
        self.import_btn = PushButton(FIF.CLOUD_DOWNLOAD, "官网导入", self)
        self.add_btn = PrimaryPushButton(FIF.ADD, "新增网点", self)
        top.addWidget(self.import_btn)
        top.addWidget(self.add_btn)
        root.addLayout(top)

        filter_card = CardWidget(self)
        filter_layout = QVBoxLayout(filter_card)
        filter_layout.setContentsMargins(16, 12, 16, 10)
        filter_layout.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.search_edit = SearchLineEdit(self)
        self.search_edit.setPlaceholderText("搜索网点名称")
        self.search_edit.setFixedWidth(230)
        self.search_edit.textChanged.connect(self.on_search_changed)
        row.addWidget(self.search_edit)
        row.addSpacing(6)
        row.addWidget(BodyLabel("省", self))
        self.province_combo = ComboBox(self)
        self.province_combo.setFixedWidth(120)
        self.province_combo.currentIndexChanged.connect(self.on_province_changed)
        row.addWidget(self.province_combo)
        row.addWidget(BodyLabel("市", self))
        self.city_combo = ComboBox(self)
        self.city_combo.setFixedWidth(120)
        self.city_combo.currentIndexChanged.connect(self.on_city_changed)
        row.addWidget(self.city_combo)
        row.addWidget(BodyLabel("区/县", self))
        self.county_combo = ComboBox(self)
        self.county_combo.setFixedWidth(120)
        self.county_combo.currentIndexChanged.connect(self.on_county_changed)
        row.addWidget(self.county_combo)
        self.reset_btn = PushButton("重置筛选", self)
        self.reset_btn.clicked.connect(self.reset_filters)
        row.addWidget(self.reset_btn)
        row.addStretch(1)
        self.total_label = CaptionLabel("", self)
        row.addWidget(self.total_label)
        filter_layout.addLayout(row)

        legend = QHBoxLayout()
        legend.setSpacing(8)
        legend.addWidget(CaptionLabel("集邮状态：", self))
        legend.addWidget(LegendChip("全集 / 已集(无景)", "green", self))
        legend.addWidget(LegendChip("部分", "yellow", self))
        legend.addWidget(LegendChip("未集", "red", self))
        legend.addStretch(1)
        filter_layout.addLayout(legend)
        root.addWidget(filter_card)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)

        left = CardWidget(self)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.setSpacing(8)
        self.table = TableWidget(self)
        style_table(self.table)
        table_font = self.table.font()
        table_font.setPointSize(9)
        self.table.setFont(table_font)
        self.table.cellClicked.connect(self.on_cell_clicked)
        self.table.setColumnCount(12)
        self.table.setHorizontalHeaderLabels([
            "ID", "省", "市", "县", "网点名称", "名称后缀", "邮编",
            "地址", "金融业务", "电话", "营业时间", "集邮状态",
        ])
        self.table.hideColumn(0)
        for index, width in enumerate([60, 80, 80, 80, 120, 70, 76, 82, 64, 110, 180, 100]):
            self.table.setColumnWidth(index, width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.compact_columns = True
        for column in (5, 9, 10):
            self.table.setColumnHidden(column, True)
        left_layout.addWidget(self.table, 1)

        pager = QHBoxLayout()
        self.prev_btn = PushButton("上一页", self)
        self.next_btn = PushButton("下一页", self)
        self.page_label = CaptionLabel("", self)
        self.page_size_combo = ComboBox(self)
        self.page_size_combo.setFixedWidth(90)
        for value in sorted({5, 10, 20, 30, 50, 100, self.page_size}):
            self.page_size_combo.addItem(str(value), userData=value)
        self.page_size_combo.setCurrentIndex(self.page_size_combo.findData(self.page_size))
        self.page_size_combo.currentIndexChanged.connect(self.change_page_size)
        pager.addWidget(self.prev_btn)
        pager.addWidget(self.next_btn)
        pager.addSpacing(8)
        pager.addWidget(self.page_label)
        pager.addStretch(1)
        pager.addWidget(BodyLabel("每页", self))
        pager.addWidget(self.page_size_combo)
        pager.addWidget(BodyLabel("条", self))
        left_layout.addLayout(pager)

        actions = QHBoxLayout()
        self.del_btn = PushButton(FIF.DELETE, "删除选中", self)
        self.refresh_btn = PushButton(FIF.SYNC, "刷新列表", self)
        self.columns_btn = PushButton("显示全部列", self)
        self.columns_btn.clicked.connect(self.toggle_columns)
        actions.addWidget(self.del_btn)
        actions.addWidget(self.refresh_btn)
        actions.addWidget(self.columns_btn)
        actions.addStretch(1)
        left_layout.addLayout(actions)

        right = QScrollArea(self)
        right.setWidgetResizable(True)
        right.setFrameShape(QFrame.Shape.NoFrame)
        right.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right.setAutoFillBackground(False)
        right.viewport().setAutoFillBackground(False)
        detail = QWidget()
        detail.setObjectName("detailPanel")
        detail.setAutoFillBackground(False)
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(0, 0, 8, 0)
        detail_layout.setSpacing(10)

        self.info_card = CardWidget(self)
        info_layout = QVBoxLayout(self.info_card)
        info_layout.setContentsMargins(16, 12, 16, 14)
        info_layout.setSpacing(8)
        info_header = QHBoxLayout()
        info_header.addWidget(StrongBodyLabel("邮局基本信息", self))
        info_header.addStretch(1)
        self.updated_label = CaptionLabel("", self)
        info_header.addWidget(self.updated_label)
        info_layout.addLayout(info_header)
        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.edit_province = LineEdit(self)
        self.edit_city = LineEdit(self)
        self.edit_county = LineEdit(self)
        self.edit_sitename = LineEdit(self)
        self.edit_suffix = LineEdit(self)
        self.edit_zip = LineEdit(self)
        self.edit_address = LineEdit(self)
        self.edit_jinrong = ComboBox(self)
        self.edit_jinrong.addItems(["是", "否"])
        self.edit_phone = LineEdit(self)
        self.edit_time = LineEdit(self)
        for label, widget in [
            ("省", self.edit_province), ("市", self.edit_city), ("县", self.edit_county),
            ("网点名称", self.edit_sitename), ("名称后缀", self.edit_suffix), ("邮编", self.edit_zip),
            ("地址", self.edit_address), ("金融业务", self.edit_jinrong), ("电话", self.edit_phone),
            ("营业时间", self.edit_time),
        ]:
            form.addRow(BodyLabel(label, self), widget)
        info_layout.addLayout(form)
        info_buttons = QHBoxLayout()
        self.save_info_btn = PrimaryPushButton(FIF.SAVE, "保存修改", self)
        self.download_btn = PushButton(FIF.CLOUD_DOWNLOAD, "从官网下载", self)
        info_buttons.addWidget(self.save_info_btn)
        info_buttons.addWidget(self.download_btn)
        info_buttons.addStretch(1)
        info_layout.addLayout(info_buttons)
        detail_layout.addWidget(self.info_card)

        self.postmark_card = CardWidget(self)
        pm_layout = QVBoxLayout(self.postmark_card)
        pm_layout.setContentsMargins(16, 12, 16, 14)
        pm_layout.setSpacing(8)
        pm_layout.addWidget(StrongBodyLabel("跑戳记录", self))
        pm_form = QFormLayout()
        pm_form.setSpacing(8)
        self.status_ri_combo = ComboBox(self)
        self.status_ri_combo.addItems(["未集", "已集"])
        self.status_jing_combo = ComboBox(self)
        self.status_jing_combo.addItems(["未集", "已集", "本局无景戳"])
        self.note_edit = TextEdit(self)
        self.note_edit.setFixedHeight(66)
        self.jing_info_edit = TextEdit(self)
        self.jing_info_edit.setFixedHeight(66)
        pm_form.addRow(BodyLabel("日戳状态", self), self.status_ri_combo)
        pm_form.addRow(BodyLabel("景戳状态", self), self.status_jing_combo)
        pm_form.addRow(BodyLabel("备注", self), self.note_edit)
        pm_form.addRow(BodyLabel("景戳详细信息", self), self.jing_info_edit)
        pm_layout.addLayout(pm_form)
        self.save_pm_btn = PrimaryPushButton(FIF.SAVE, "保存跑戳记录", self)
        pm_layout.addWidget(self.save_pm_btn)
        detail_layout.addWidget(self.postmark_card)

        self.image_card = CardWidget(self)
        img_layout = QVBoxLayout(self.image_card)
        img_layout.setContentsMargins(16, 12, 16, 14)
        img_layout.setSpacing(8)
        img_header = QHBoxLayout()
        img_header.addWidget(StrongBodyLabel("戳记图片", self))
        img_header.addStretch(1)
        self.image_count_label = CaptionLabel("", self)
        img_header.addWidget(self.image_count_label)
        img_layout.addLayout(img_header)
        self.image_list = QListWidget(self)
        self.image_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.image_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.image_list.setMovement(QListWidget.Movement.Static)
        self.image_list.setIconSize(QSize(104, 104))
        self.image_list.setGridSize(QSize(120, 146))
        self.image_list.setSpacing(4)
        self.image_list.setWordWrap(True)
        self.image_list.setMinimumHeight(320)
        self.image_list.itemDoubleClicked.connect(self.view_image)
        img_layout.addWidget(self.image_list)
        img_buttons = QHBoxLayout()
        self.upload_img_btn = PushButton(FIF.ADD, "上传图片", self)
        self.del_img_btn = PushButton(FIF.DELETE, "删除选中图片", self)
        img_buttons.addWidget(self.upload_img_btn)
        img_buttons.addWidget(self.del_img_btn)
        img_buttons.addStretch(1)
        img_layout.addLayout(img_buttons)
        detail_layout.addWidget(self.image_card)
        detail_layout.addStretch(1)
        right.setWidget(detail)
        detail.setAutoFillBackground(False)
        detail.setStyleSheet("QWidget#detailPanel { background: transparent; }")

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([880, 520])
        root.addWidget(splitter, 1)

        self.import_btn.clicked.connect(self.open_import_dialog)
        self.add_btn.clicked.connect(self.add_post_office)
        self.del_btn.clicked.connect(self.delete_post_office)
        self.refresh_btn.clicked.connect(self.refresh_table)
        self.prev_btn.clicked.connect(self.prev_page)
        self.next_btn.clicked.connect(self.next_page)
        self.save_info_btn.clicked.connect(self.save_post_info)
        self.save_pm_btn.clicked.connect(self.save_postmark)
        self.upload_img_btn.clicked.connect(self.upload_image)
        self.del_img_btn.clicked.connect(self.delete_image)
        self.download_btn.clicked.connect(self.download_from_official)
        self.set_detail_enabled(False)
        self.prev_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        self.del_btn.setEnabled(False)

    # ---------------- 数据加载 ----------------
    def _conn(self):
        return connect(self.db_path)

    def reload_filters(self):
        conn = self._conn()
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

    def load_page(self):
        conn = self._conn()
        try:
            total = repo.count_offices(conn, self.search_text, self.filter_province,
                                       self.filter_city, self.filter_county)
            self.total_records = total
            total_pages = max(1, math.ceil(total / self.page_size))
            self.current_page = min(self.current_page, total_pages - 1)
            offset = self.current_page * self.page_size
            rows = repo.list_offices(conn, self.search_text, self.filter_province,
                                     self.filter_city, self.filter_county, self.page_size, offset)
            counts = repo.database_counts(conn)
            postmark = repo.postmark_counts(conn)
        finally:
            conn.close()

        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            status, kind = repo.status_text(row["Status_ri"], row["Status_jing"])
            values = [
                row["ID"], row["Province"], row["City"], row["County"], row["Sitename"],
                row["SiteSuffix"], row["ZipCode"], row["Address"], row["Jinrong"],
                row["Phone"], row["Time"], status,
            ]
            for j, value in enumerate(values):
                item = QTableWidgetItem("" if value is None else str(value))
                if j == 11:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                else:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                item.setToolTip(item.text())
                paint_status_item(item, kind)
                self.table.setItem(i, j, item)

        self.prev_btn.setEnabled(self.current_page > 0)
        self.next_btn.setEnabled(self.current_page + 1 < total_pages)
        self.page_label.setText(f"第 {self.current_page + 1} / {total_pages} 页 · 共 {total} 条")
        self.total_label.setText(f"共 {total} 个网点")
        self.header.set_subtitle(
            f"共 {counts['offices']} 个网点 · 日戳已集 {postmark['ri_done']} · "
            f"景戳已集 {postmark['jing_done']} · 戳图 {counts['images']} 张"
        )
        self.del_btn.setEnabled(self.current_post_id is not None)

        if self.current_post_id is not None:
            self.select_row_by_id(self.current_post_id, load=False)
        self.table.scrollToTop()

    def refresh_table(self):
        self.current_page = 0
        self.current_post_id = None
        self.reload_filters()
        self.load_page()
        self.clear_detail()
        self.set_detail_enabled(False)

    def reload_keep_selection(self, office_id: int):
        self.reload_filters()
        self.load_page()
        self.select_row_by_id(office_id, load=False)
        self.load_detail(office_id)
        self.set_detail_enabled(True)

    def select_row_by_id(self, office_id: int, load: bool = True) -> bool:
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and item.text() == str(office_id):
                self.table.selectRow(row)
                if load:
                    self.on_cell_clicked(row, 0)
                return True
        return False

    # ---------------- 筛选与分页 ----------------
    def on_search_changed(self, text: str):
        self.search_text = text.strip()
        self.current_page = 0
        self.current_post_id = None
        self.set_detail_enabled(False)
        self.load_page()

    def on_province_changed(self, _index: int):
        self.filter_province = self.province_combo.currentData() or ""
        self.filter_city = ""
        self.filter_county = ""
        self.current_page = 0
        self.current_post_id = None
        self.set_detail_enabled(False)
        self.reload_filters()
        self.load_page()

    def on_city_changed(self, _index: int):
        self.filter_city = self.city_combo.currentData() or ""
        self.filter_county = ""
        self.current_page = 0
        self.current_post_id = None
        self.set_detail_enabled(False)
        self.reload_filters()
        self.load_page()

    def on_county_changed(self, _index: int):
        self.filter_county = self.county_combo.currentData() or ""
        self.current_page = 0
        self.current_post_id = None
        self.set_detail_enabled(False)
        self.load_page()

    def reset_filters(self):
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self.search_text = ""
        self.filter_province = ""
        self.filter_city = ""
        self.filter_county = ""
        self.current_page = 0
        self.current_post_id = None
        self.reload_filters()
        self.load_page()
        self.clear_detail()
        self.set_detail_enabled(False)

    def change_page_size(self, _index: int = 0):
        self.page_size = int(self.page_size_combo.currentText() or 20)
        self.settings["page_size"] = self.page_size
        self.current_page = 0
        self.load_page()

    def prev_page(self):
        if self.current_page > 0:
            self.current_page -= 1
            self.current_post_id = None
            self.set_detail_enabled(False)
            self.load_page()

    def next_page(self):
        total_pages = max(1, math.ceil(self.total_records / self.page_size))
        if self.current_page + 1 < total_pages:
            self.current_page += 1
            self.current_post_id = None
            self.set_detail_enabled(False)
            self.load_page()

    # ---------------- 详情 ----------------
    def on_cell_clicked(self, row: int, _col: int):
        item = self.table.item(row, 0)
        if not item:
            return
        try:
            office_id = int(item.text())
        except ValueError:
            return
        self.current_post_id = office_id
        self.load_detail(office_id)
        self.set_detail_enabled(True)

    def load_detail(self, office_id: int):
        conn = self._conn()
        try:
            office = repo.get_office(conn, office_id)
            if not office:
                return
            postmark = repo.ensure_postmark(conn, office_id)
            images = repo.list_images(conn, office_id)
        finally:
            conn.close()

        self.edit_province.setText(office["Province"] or "")
        self.edit_city.setText(office["City"] or "")
        self.edit_county.setText(office["County"] or "")
        self.edit_sitename.setText(office["Sitename"] or "")
        self.edit_suffix.setText(office["SiteSuffix"] or "")
        self.edit_zip.setText(office["ZipCode"] or "")
        self.edit_address.setText(office["Address"] or "")
        self.edit_jinrong.setCurrentIndex(max(0, self.edit_jinrong.findText(office["Jinrong"] or "否")))
        self.edit_phone.setText(office["Phone"] or "")
        self.edit_time.setText(office["Time"] or "")
        self.updated_label.setText(f"更新于 {office['Update_time'] or '-'}")

        self.status_ri_combo.setCurrentIndex(max(0, int(postmark["Status_ri"] or 0)))
        self.status_jing_combo.setCurrentIndex(max(0, int(postmark["Status_jing"] or 0)))
        self.note_edit.setPlainText(postmark["Note"] or "")
        self.jing_info_edit.setPlainText(postmark["JingInformation"] or "")

        self.image_info = {
            "province": office["Province"], "city": office["City"],
            "county": office["County"], "sitename": office["Sitename"],
        }
        self.load_images(images)

    def load_images(self, images):
        self.image_list.clear()
        for row in images:
            pixmap = QPixmap()
            pixmap.loadFromData(row["img"])
            if pixmap.isNull():
                continue
            item = QListWidgetItem(QIcon(pixmap.scaled(
                104, 104, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)), f"图片 {row['ID']}")
            item.setData(Qt.ItemDataRole.UserRole, row["ID"])
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.image_list.addItem(item)
        self.image_count_label.setText(f"{len(images)} 张")

    def set_detail_enabled(self, enabled: bool):
        for widget in [
            self.edit_province, self.edit_city, self.edit_county, self.edit_sitename,
            self.edit_suffix, self.edit_zip, self.edit_address, self.edit_jinrong,
            self.edit_phone, self.edit_time, self.status_ri_combo, self.status_jing_combo,
            self.note_edit, self.jing_info_edit, self.image_list,
        ]:
            widget.setEnabled(enabled)
        for button in [
            self.save_info_btn, self.download_btn, self.save_pm_btn,
            self.upload_img_btn, self.del_img_btn,
        ]:
            button.setEnabled(enabled)
        self.del_btn.setEnabled(enabled)

    def clear_detail(self):
        for widget in [self.edit_province, self.edit_city, self.edit_county,
                       self.edit_sitename, self.edit_suffix, self.edit_zip,
                       self.edit_address, self.edit_phone, self.edit_time]:
            widget.clear()
        self.edit_jinrong.setCurrentIndex(1)
        self.status_ri_combo.setCurrentIndex(0)
        self.status_jing_combo.setCurrentIndex(0)
        self.note_edit.clear()
        self.jing_info_edit.clear()
        self.image_list.clear()
        self.image_count_label.setText("")
        self.updated_label.setText("")
        self.image_info = {}

    # ---------------- 增删改 ----------------
    def add_post_office(self):
        dialog = AddOfficeDialog(self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        province, city, county, sitename = dialog.values()
        if not sitename:
            toast(self, "warning", "网点名称不能为空")
            return
        conn = self._conn()
        try:
            new_id = repo.add_office(conn, province, city, county, sitename)
            total = repo.count_offices(conn)
        finally:
            conn.close()
        self.search_text = ""
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self.filter_province = self.filter_city = self.filter_county = ""
        self.current_page = max(0, (total - 1) // self.page_size)
        self.current_post_id = new_id
        self.reload_filters()
        self.load_page()
        self.load_detail(new_id)
        self.set_detail_enabled(True)
        toast(self, "success", "新增成功", f"已新增网点 ID={new_id}")
        self.refresh_related()

    def delete_post_office(self):
        if self.current_post_id is None:
            toast(self, "warning", "请先选中要删除的邮局")
            return
        if not ask(self, "确认删除", "删除邮局将同时隐藏其跑戳记录和所有图片，确定继续吗？",
                   "删除", "取消"):
            return
        office_id = self.current_post_id
        conn = self._conn()
        try:
            repo.delete_office(conn, office_id)
        finally:
            conn.close()
        self.current_post_id = None
        self.reload_filters()
        self.load_page()
        self.clear_detail()
        self.set_detail_enabled(False)
        toast(self, "success", "已删除", "该网点及其记录已标记为删除，可通过同步传播到其他设备")
        self.refresh_related()

    def save_post_info(self):
        if self.current_post_id is None:
            return
        values = [
            self.edit_province.text(), self.edit_city.text(), self.edit_county.text(),
            self.edit_sitename.text(), self.edit_suffix.text(), self.edit_zip.text(),
            self.edit_address.text(), self.edit_jinrong.currentText(),
            self.edit_phone.text(), self.edit_time.text(),
        ]
        conn = self._conn()
        try:
            repo.save_office(conn, self.current_post_id, values)
        finally:
            conn.close()
        office_id = self.current_post_id
        self.load_page()
        self.load_detail(office_id)
        self.set_detail_enabled(True)
        toast(self, "success", "保存成功", "邮局信息已更新")
        self.refresh_related()

    def save_postmark(self):
        if self.current_post_id is None:
            return
        conn = self._conn()
        try:
            repo.save_postmark(
                conn, self.current_post_id,
                self.status_ri_combo.currentIndex(),
                self.note_edit.toPlainText(),
                self.status_jing_combo.currentIndex(),
                self.jing_info_edit.toPlainText(),
            )
        finally:
            conn.close()
        self.load_page()
        toast(self, "success", "保存成功", "跑戳记录已保存")
        self.refresh_related()

    def upload_image(self):
        if self.current_post_id is None:
            toast(self, "warning", "请先选择一个邮局")
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "选择图片", "", "图片 (*.png *.jpg *.jpeg)")
        if not paths:
            return
        conn = self._conn()
        try:
            added = 0
            for path in paths:
                ext = path.lower()
                if not ext.endswith((".png", ".jpg", ".jpeg")):
                    toast(self, "warning", "已跳过不支持的格式", path)
                    continue
                with open(path, "rb") as fh:
                    repo.add_image(conn, self.current_post_id, fh.read())
                added += 1
            images = repo.list_images(conn, self.current_post_id)
        finally:
            conn.close()
        self.load_images(images)
        self.load_page()
        toast(self, "success", "上传完成", f"新增 {added} 张图片")
        self.refresh_related()

    def delete_image(self):
        item = self.image_list.currentItem()
        if not item:
            toast(self, "warning", "请先选中一张图片")
            return
        image_id = item.data(Qt.ItemDataRole.UserRole)
        if not ask(self, "确认删除", "确定要删除这张图片吗？", "删除", "取消"):
            return
        conn = self._conn()
        try:
            repo.delete_image(conn, image_id)
            images = repo.list_images(conn, self.current_post_id)
        finally:
            conn.close()
        self.load_images(images)
        self.load_page()
        toast(self, "success", "已删除", "图片已从当前设备移除")
        self.refresh_related()

    def view_image(self, item):
        image_id = item.data(Qt.ItemDataRole.UserRole)
        conn = self._conn()
        try:
            row = repo.get_image(conn, image_id)
        finally:
            conn.close()
        if not row or row["img"] is None:
            return
        pixmap = QPixmap()
        pixmap.loadFromData(row["img"])
        ImageViewer(pixmap, self.image_info, self).exec()

    # ---------------- 官网 ----------------
    def open_import_dialog(self):
        ImportWebDialog(self.db_path, self).exec()

    def download_from_official(self):
        if self.current_post_id is None:
            toast(self, "warning", "请先选择一个邮局")
            return
        province = self.edit_province.text().strip()
        city = self.edit_city.text().strip()
        county = self.edit_county.text().strip()
        sitename = self.edit_sitename.text().strip()
        if not (province and city and county and sitename):
            toast(self, "warning", "信息不完整", "请完善省、市、县、网点名称后再下载")
            return
        if self.fetch_worker and self.fetch_worker.isRunning():
            return
        self.download_btn.setEnabled(False)
        self.download_btn.setText("正在查询…")
        self.table.setEnabled(False)
        toast(self, "info", "正在查询官网", f"{province} {city} {county} {sitename}")
        self.fetch_worker = FetchSingleWorker(province, city, county, sitename, self)
        self.fetch_worker.success.connect(self.on_fetch_success)
        self.fetch_worker.failed.connect(self.on_fetch_failed)
        self.fetch_worker.finished.connect(self.on_fetch_finished)
        self.fetch_worker.start()

    def on_fetch_finished(self):
        self.download_btn.setEnabled(self.current_post_id is not None)
        self.download_btn.setText("从官网下载")
        self.table.setEnabled(True)
        self.fetch_worker = None

    def on_fetch_failed(self, message: str):
        toast(self, "error", "查询失败", message)

    def on_fetch_success(self, item):
        if item is None:
            if ask(self, "未查询到数据",
                   "在官网未查询到该网点。\n\n是否标记为疑似撤销（将在名称后缀添加“（疑似撤销）”）？",
                   "标记", "取消"):
                suffix = self.edit_suffix.text().strip()
                if "（疑似撤销）" not in suffix:
                    self.edit_suffix.setText(suffix + "（疑似撤销）" if suffix else "（疑似撤销）")
                    self.save_post_info()
            return

        official_data = official.official_fields(item)
        current_data = {
            "province": self.edit_province.text().strip(),
            "city": self.edit_city.text().strip(),
            "county": self.edit_county.text().strip(),
            "sitename": self.edit_sitename.text().strip(),
            "sitesuffix": self.edit_suffix.text().strip(),
            "zipcode": self.edit_zip.text().strip(),
            "address": self.edit_address.text().strip(),
            "flagjr": self.edit_jinrong.currentText(),
            "phone": self.edit_phone.text().strip(),
            "time": self.edit_time.text().strip(),
        }
        differences = []
        for key in ["province", "city", "county", "sitename", "sitesuffix",
                    "zipcode", "address", "flagjr", "phone", "time"]:
            if current_data.get(key) != official_data.get(key):
                differences.append({
                    "key": key,
                    "field": official.FIELD_NAMES.get(key, key),
                    "current": current_data.get(key) or "（空）",
                    "official": official_data.get(key) or "（空）",
                })
        if not differences:
            toast(self, "success", "数据已是最新", "与官网数据一致，无需更新")
            return

        def apply_fields(keys: list[str]):
            mapping = {
                "province": self.edit_province, "city": self.edit_city, "county": self.edit_county,
                "sitename": self.edit_sitename, "sitesuffix": self.edit_suffix,
                "zipcode": self.edit_zip, "address": self.edit_address,
                "phone": self.edit_phone, "time": self.edit_time,
            }
            for key in keys:
                if key == "flagjr":
                    index = self.edit_jinrong.findText(official_data.get(key) or "否")
                    self.edit_jinrong.setCurrentIndex(max(0, index))
                elif key in mapping:
                    mapping[key].setText(official_data.get(key) or "")
            self.save_post_info()

        CompareDialog(differences, official_data, current_data, apply_fields, self).exec()

    def toggle_columns(self):
        self.compact_columns = not self.compact_columns
        for column in (5, 9, 10):
            self.table.setColumnHidden(column, self.compact_columns)
        self.columns_btn.setText("显示全部列" if self.compact_columns else "精简列")

    def on_theme_changed(self):
        self.load_page()
        if self.current_post_id is not None:
            self.load_detail(self.current_post_id)

    def refresh_related(self):
        window = self.window()
        if hasattr(window, "refresh_stats_and_gallery"):
            window.refresh_stats_and_gallery()