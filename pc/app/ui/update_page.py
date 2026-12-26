"""官网数据更新中心：省份/城市勾选、模式与并发、试运行、后台进度、结果表、日志与月度计划。"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QPlainTextEdit, QSplitter,
                               QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, ComboBox, FluentIcon, LineEdit, PillPushButton,
                            PrimaryPushButton, ProgressBar, PushButton, SpinBox, StrongBodyLabel,
                            SwitchButton)

from .. import regions, official, repo
from ..context import AppContext
from . import theme, widgets
from .widgets import PageHeader, PillLabel, SurfaceCard, card_title

STATUS_TEXT = {"running": ("运行中", "blue"), "starting": ("启动中", "blue"), "done": ("已完成", "green"),
               "stopped": ("已停止", "amber"), "failed": ("有失败", "red"), "interrupted": ("已中断", "amber")}

log = logging.getLogger(__name__)


class UpdatePage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("UpdatePage")
        self._last_log = ""
        self._last_result_key = None
        self._was_running = False
        self._pending_finish: dict | None = None
        # 记录已经通知过收尾刷新的任务 id，避免启动时重放旧任务，也兼容瞬间完成的小任务
        try:
            _last = ctx.update_controller.last_state()
            self._notified_job_id = (
                _last.get("id", "") if _last.get("status") in ("done", "failed", "stopped", "interrupted") else ""
            )
        except Exception:  # noqa: BLE001
            self._notified_job_id = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)
        root.addWidget(PageHeader(
            "官网数据更新",
            "从中国邮政官网批量同步网点 · 网络并发 + 写库串行 · 可挂后台运行 · 每月定时/手动触发"))

        # ---------------- 状态 + 计划
        top_row = QHBoxLayout()
        top_row.setSpacing(14)
        status_card = SurfaceCard(padding=16)
        status_head = QHBoxLayout()
        status_head.addWidget(card_title("后台任务"))
        self.status_pill = PillLabel("空闲", "primary")
        status_head.addWidget(self.status_pill)
        status_head.addStretch(1)
        self.dry_switch = SwitchButton()
        self.dry_switch.setOnText("试运行")
        self.dry_switch.setOffText("正式")
        status_head.addWidget(CaptionLabel("试运行（只统计不写库）"))
        status_head.addWidget(self.dry_switch)
        status_card.body.addLayout(status_head)
        self.current_label = BodyLabel("尚未开始。请在下方勾选省份/城市后点击「开始更新」。")
        self.current_label.setWordWrap(True)
        status_card.body.addWidget(self.current_label)
        self.progress_bar = ProgressBar()
        self.progress_bar.setValue(0)
        status_card.body.addWidget(self.progress_bar)
        self.counts_label = CaptionLabel("任务 0/0 · 抓取 0 · 新增 0 · 更新 0 · 未变 0 · 疑似撤销 0 · 失败 0")
        status_card.body.addWidget(self.counts_label)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.start_btn = PrimaryPushButton(FluentIcon.PLAY, "开始更新")
        self.start_btn.clicked.connect(self._start)
        self.stop_btn = PushButton(FluentIcon.CANCEL, "停止")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(lambda: self.ctx.update_controller.stop())
        self.estimate_label = CaptionLabel("")
        btn_row.addWidget(self.start_btn)
        btn_row.addWidget(self.stop_btn)
        btn_row.addWidget(self.estimate_label, 1)
        status_card.body.addLayout(btn_row)
        top_row.addWidget(status_card, 1)

        schedule_card = SurfaceCard(padding=16)
        schedule_card.setFixedWidth(350)
        schedule_card.body.addWidget(card_title("每月自动更新"))
        sw_row = QHBoxLayout()
        sw_row.addWidget(BodyLabel("启用月度计划"))
        sw_row.addStretch(1)
        self.auto_switch = SwitchButton()
        self.auto_switch.setChecked(bool(ctx.settings.get("auto_update_enabled")))
        self.auto_switch.checkedChanged.connect(self._save_schedule)
        sw_row.addWidget(self.auto_switch)
        schedule_card.body.addLayout(sw_row)
        day_row = QHBoxLayout()
        day_row.addWidget(BodyLabel("每月"))
        self.day_spin = SpinBox()
        self.day_spin.setRange(1, 28)
        self.day_spin.setValue(int(ctx.settings.get("auto_update_day") or 1))
        self.day_spin.valueChanged.connect(self._save_schedule)
        day_row.addWidget(self.day_spin)
        day_row.addWidget(BodyLabel("日"))
        self.hour_combo = ComboBox()
        for hour in range(24):
            self.hour_combo.addItem(f"{hour:02d}:00")
        self.hour_combo.setCurrentIndex(int(ctx.settings.get("auto_update_hour") or 3))
        self.hour_combo.currentIndexChanged.connect(self._save_schedule)
        day_row.addWidget(self.hour_combo)
        day_row.addStretch(1)
        schedule_card.body.addLayout(day_row)
        scope_row = QHBoxLayout()
        scope_row.addWidget(BodyLabel("更新范围"))
        self.scope_combo = ComboBox()
        self.scope_combo.addItems(["已导入的省份", "全国全部省份"])
        self.scope_combo.setCurrentIndex(1 if ctx.settings.get("auto_update_scope") == "all" else 0)
        self.scope_combo.currentIndexChanged.connect(self._save_schedule)
        scope_row.addWidget(self.scope_combo)
        scope_row.addStretch(1)
        schedule_card.body.addLayout(scope_row)
        self.schedule_label = CaptionLabel("")
        self.schedule_label.setWordWrap(True)
        schedule_card.body.addWidget(self.schedule_label)
        top_row.addWidget(schedule_card)
        root.addLayout(top_row)

        # ---------------- 主体：区域选择 + 结果
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)
        splitter.setChildrenCollapsible(False)

        picker_card = SurfaceCard(padding=14)
        picker_card.setMinimumWidth(330)
        picker_card.setMaximumWidth(420)
        picker_head = QHBoxLayout()
        picker_head.addWidget(card_title("选择更新区域"))
        self.selected_label = CaptionLabel("")
        picker_head.addWidget(self.selected_label)
        picker_head.addStretch(1)
        picker_card.body.addLayout(picker_head)
        self.region_search = LineEdit()
        self.region_search.setPlaceholderText("筛选省份或城市…")
        self.region_search.textChanged.connect(self._filter_tree)
        picker_card.body.addWidget(self.region_search)
        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        for text, handler in (("全选", self._select_all), ("清空", self._clear_all), ("已导入省份", self._select_imported)):
            btn = PushButton(text)
            btn.clicked.connect(handler)
            quick_row.addWidget(btn)
        quick_row.addStretch(1)
        picker_card.body.addLayout(quick_row)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tree.setUniformRowHeights(True)
        self.tree.itemChanged.connect(self._on_tree_changed)
        theme.style_data_view(self.tree)
        picker_card.body.addWidget(self.tree, 1)
        mode_row = QHBoxLayout()
        mode_row.addWidget(BodyLabel("同步模式"))
        self.mode_combo = ComboBox()
        self.mode_combo.addItems([official.MODE_NAMES["add"], official.MODE_NAMES["smart"], official.MODE_NAMES["full"]])
        mode_map = {"add": 0, "smart": 1, "full": 2}
        self.mode_combo.setCurrentIndex(mode_map.get(ctx.settings.get("update_mode", "smart"), 1))
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_row.addWidget(self.mode_combo, 1)
        picker_card.body.addLayout(mode_row)
        self.mode_desc = CaptionLabel("")
        self.mode_desc.setWordWrap(True)
        picker_card.body.addWidget(self.mode_desc)
        conc_row = QHBoxLayout()
        conc_row.addWidget(BodyLabel("并发任务数"))
        self.conc_spin = SpinBox()
        self.conc_spin.setRange(1, 8)
        self.conc_spin.setValue(max(1, min(8, int(ctx.settings.get("update_concurrency") or 4))))
        self.conc_spin.valueChanged.connect(self._on_conc_changed)
        conc_row.addWidget(self.conc_spin)
        conc_row.addWidget(CaptionLabel("建议 4，官网请求间隔已自动限速"))
        conc_row.addStretch(1)
        picker_card.body.addLayout(conc_row)
        splitter.addWidget(picker_card)

        right = QWidget()
        right.setObjectName("updateRightPanel")
        # 只作用于容器本身，避免子表格/日志的调色板被透明样式染黑
        right.setStyleSheet("QWidget#updateRightPanel{background: transparent;}")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)
        result_card = SurfaceCard(padding=14)
        result_card.body.addWidget(card_title("区域结果"))
        self.result_table = QTableWidget(0, 8)
        self.result_table.setHorizontalHeaderLabels(["区域", "状态", "抓取", "新增", "更新", "未变", "疑似撤销", "说明"])
        self.result_table.verticalHeader().setVisible(False)
        self.result_table.setShowGrid(False)
        self.result_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.result_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header = self.result_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for idx, width in enumerate((180, 70, 56, 56, 56, 56, 70)):
            self.result_table.setColumnWidth(idx, width)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        self.result_table.verticalHeader().setDefaultSectionSize(36)
        self.result_table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.result_table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        theme.style_data_view(self.result_table)
        result_card.body.addWidget(self.result_table)
        right_layout.addWidget(result_card, 3)

        log_card = SurfaceCard(padding=14)
        log_head = QHBoxLayout()
        log_head.addWidget(card_title("实时日志"))
        log_head.addStretch(1)
        clear_btn = PushButton("清空显示")
        clear_btn.clicked.connect(lambda: self.log_view.clear())
        log_head.addWidget(clear_btn)
        log_card.body.addLayout(log_head)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(800)
        self.log_view.setMinimumHeight(130)
        theme.style_log_view(self.log_view)
        log_card.body.addWidget(self.log_view)
        right_layout.addWidget(log_card, 2)

        history_card = SurfaceCard(padding=14)
        history_card.body.addWidget(card_title("历史更新记录"))
        self.history_table = QTableWidget(0, 7)
        self.history_table.setHorizontalHeaderLabels(["开始时间", "模式", "区域数", "新增", "更新", "疑似撤销", "状态/用时"])
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setShowGrid(False)
        self.history_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.history_table.verticalHeader().setDefaultSectionSize(34)
        self.history_table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.history_table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.history_table.setMaximumHeight(150)
        theme.style_data_view(self.history_table)
        history_card.body.addWidget(self.history_table)
        right_layout.addWidget(history_card, 1)

        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

        self._build_tree()
        self._on_mode_changed()
        self._update_schedule_label()
        self._refresh_history()
        self._timer = QTimer(self)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self._poll)
        self._timer.start()
        widgets.safe_connect(self.ctx.data_changed, self._refresh_history, "官网更新历史")
        self._poll()

    # ------------------------------------------------------------ 区域树
    def _build_tree(self) -> None:
        self._tree_updating = True
        self.tree.blockSignals(True)
        self.tree.clear()
        conn = self.ctx.connect()
        try:
            imported_provinces = set(repo.list_provinces(conn))
            db_cities: dict[str, list[str]] = {}
            for province in imported_provinces:
                db_cities[province] = repo.list_cities(conn, province)
        finally:
            conn.close()
        self._imported_provinces = imported_provinces
        province_items = regions.regions_data().get("provinces", [])
        for province in province_items:
            name = province["name"]
            top = QTreeWidgetItem([name + ("" if name in imported_provinces else "（未导入）")])
            top.setData(0, Qt.ItemDataRole.UserRole, name)
            top.setFlags(top.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            top.setCheckState(0, Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(top)
            seen = set()
            for city in province.get("cities") or []:
                city_name = city["name"]
                if city_name == name:
                    continue
                seen.add(city_name)
                child = QTreeWidgetItem([city_name])
                child.setData(0, Qt.ItemDataRole.UserRole, city_name)
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                child.setCheckState(0, Qt.CheckState.Unchecked)
                top.addChild(child)
            for city_name in db_cities.get(name, []):
                if city_name and city_name not in seen and city_name != name:
                    child = QTreeWidgetItem([city_name])
                    child.setData(0, Qt.ItemDataRole.UserRole, city_name)
                    child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    child.setCheckState(0, Qt.CheckState.Unchecked)
                    top.addChild(child)
        # 数据库里有但省市区数据里没有的省份，也列出来
        known = {p["name"] for p in province_items}
        for province in sorted(imported_provinces - known):
            top = QTreeWidgetItem([province])
            top.setData(0, Qt.ItemDataRole.UserRole, province)
            top.setFlags(top.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            top.setCheckState(0, Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(top)
        self.tree.blockSignals(False)
        self._tree_updating = False
        self._update_selected_label()

    def _filter_tree(self, text: str) -> None:
        needle = text.strip()
        for index in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(index)
            province_match = needle in top.text(0)
            child_match = False
            for c_index in range(top.childCount()):
                child = top.child(c_index)
                match = province_match or needle in child.text(0)
                child.setHidden(not match)
                child_match = child_match or (needle in child.text(0))
            top.setHidden(bool(needle) and not province_match and not child_match)

    def _set_all(self, state) -> None:
        self.tree.blockSignals(True)
        for index in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(index)
            top.setCheckState(0, state)
            for c_index in range(top.childCount()):
                top.child(c_index).setCheckState(0, state)
        self.tree.blockSignals(False)
        self._update_selected_label()

    def _select_all(self) -> None:
        self._set_all(Qt.CheckState.Checked)

    def _clear_all(self) -> None:
        self._set_all(Qt.CheckState.Unchecked)

    def _select_imported(self) -> None:
        self.tree.blockSignals(True)
        for index in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(index)
            name = top.data(0, Qt.ItemDataRole.UserRole)
            state = Qt.CheckState.Checked if name in self._imported_provinces else Qt.CheckState.Unchecked
            top.setCheckState(0, state)
            for c_index in range(top.childCount()):
                top.child(c_index).setCheckState(0, state)
        self.tree.blockSignals(False)
        self._update_selected_label()

    def _on_tree_changed(self, *_):
        self._update_selected_label()

    def collect_jobs(self) -> list[dict]:
        jobs: list[dict] = []
        for index in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(index)
            province = top.data(0, Qt.ItemDataRole.UserRole)
            state = top.checkState(0)
            if state == Qt.CheckState.Checked:
                jobs.append({"province": province, "city": "", "county": ""})
            elif state == Qt.CheckState.PartiallyChecked:
                for c_index in range(top.childCount()):
                    child = top.child(c_index)
                    if child.checkState(0) == Qt.CheckState.Checked:
                        jobs.append({"province": province, "city": child.data(0, Qt.ItemDataRole.UserRole),
                                     "county": ""})
        return jobs

    def _update_selected_label(self) -> None:
        jobs = self.collect_jobs()
        self.selected_label.setText(f"已选 {len(jobs)} 个任务")
        self.estimate_label.setText(
            f"已选 {len(jobs)} 个区域任务 · 并发 {self.conc_spin.value()} · "
            f"约 {official.MODE_NAMES.get(self._mode(), '')}")

    # ------------------------------------------------------------ 参数
    def _mode(self) -> str:
        return ["add", "smart", "full"][max(0, min(2, self.mode_combo.currentIndex()))]

    def _on_mode_changed(self) -> None:
        descriptions = {
            "add": "仅新增：只补充数据库中不存在的网点，绝不改动已有资料（与旧版行为一致）。",
            "smart": "智能更新：新增缺失网点，并同步官网有值的字段（地址、电话、营业时间等）；不处理缺失网点。",
            "full": "全量校准：在智能更新基础上，把本次区域内官网未返回的存量网点名称后缀标记为「（疑似撤销）」，不删除数据。",
        }
        self.mode_desc.setText(descriptions[self._mode()])
        self.ctx.settings["update_mode"] = self._mode()
        self.ctx.save_settings()
        self._update_selected_label()

    def _on_conc_changed(self, value: int) -> None:
        self.ctx.settings["update_concurrency"] = int(value)
        self.ctx.save_settings()
        self._update_selected_label()

    def _save_schedule(self, *_):
        self.ctx.settings["auto_update_enabled"] = self.auto_switch.isChecked()
        self.ctx.settings["auto_update_day"] = int(self.day_spin.value())
        self.ctx.settings["auto_update_hour"] = int(self.hour_combo.currentIndex())
        self.ctx.settings["auto_update_scope"] = "all" if self.scope_combo.currentIndex() == 1 else "imported"
        self.ctx.save_settings()
        self._update_schedule_label()

    def _update_schedule_label(self) -> None:
        conn = self.ctx.connect()
        try:
            from ..db import get_meta
            last_auto = get_meta(conn, "auto_update_last")
        finally:
            conn.close()
        status = official.schedule_status(self.ctx.settings, last_auto)
        if status["enabled"]:
            self.schedule_label.setText(
                f"下次自动更新：{status['next_run'].replace('T', ' ')}。仅应用运行时执行；若当月计划错过，"
                f"下次启动会自动补跑一次。")
        else:
            self.schedule_label.setText("月度计划未启用。启用后每月自动在后台更新所选范围，应用未运行时会在下次启动补跑。")

    # ------------------------------------------------------------ 启动/停止
    def _start(self) -> None:
        if self.ctx.update_controller.running:
            return
        jobs = self.collect_jobs()
        if not jobs:
            widgets.toast(self, "warning", "请先勾选至少一个省份或城市")
            return
        dry = self.dry_switch.isChecked()
        started = self.ctx.update_controller.start(
            jobs, mode=self._mode(), concurrency=int(self.conc_spin.value()), dry_run=dry)
        if not started:
            widgets.toast(self, "warning", "已有更新任务在运行")
            return
        self._last_log = ""
        self._last_result_key = None
        self._pending_finish = None
        self.ctx.settings["update_concurrency"] = int(self.conc_spin.value())
        self.ctx.settings["update_mode"] = self._mode()
        self.ctx.save_settings()
        widgets.toast(self, "info", "官网更新已启动", f"{len(jobs)} 个区域任务 · 可切换页面，任务会在后台继续")

    # ------------------------------------------------------------ 轮询刷新
    def _poll(self) -> None:
        # Qt 定时器槽内绝不能抛出未捕获异常：记录到 error.log 并保持事件循环稳定
        try:
            self._poll_state()
        except Exception:  # noqa: BLE001
            log.exception("官网更新轮询刷新失败")

    def _poll_state(self) -> None:
        state = self.ctx.update_controller.snapshot()
        running = self.ctx.update_controller.running and state.get("status") in ("running", "starting")
        status = state.get("status") or "idle"
        text, kind = STATUS_TEXT.get(status, ("空闲", "primary"))
        self.status_pill.set_status(text, kind)
        self.start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
        self.dry_switch.setEnabled(not running)
        self.conc_spin.setEnabled(not running)
        total_jobs = int(state.get("total_jobs") or 0)
        done_jobs = int(state.get("done_jobs") or 0)
        self.progress_bar.setValue(int(done_jobs / total_jobs * 100) if total_jobs else 0)
        if running:
            current = state.get("current") or ""
            prefix = "自动补齐全国网点 · " if state.get("auto_fill") else ""
            self.current_label.setText(
                f"{prefix}正在更新 {done_jobs + 1 if done_jobs < total_jobs else total_jobs}/{total_jobs} · {current}"
                + (" · 试运行" if state.get("dry_run") else ""))
        elif status == "done":
            title = "全国网点补齐完成"
            retry_note = ""
            if state.get("auto_fill") and int(state.get("failed") or 0) > 0:
                title = "全国网点补齐结束"
                retry_note = "；存在失败区域，下次启动或 10 分钟后会自动重试"
            elif not state.get("auto_fill"):
                title = "更新完成"
            self.current_label.setText(
                f"{title}，用时 {state.get('elapsed', '—')} 秒。" + retry_note
                + ("（试运行，未写入数据库）" if state.get("dry_run") else ""))
        elif status == "failed":
            errors = state.get("errors") or []
            retry_note = "；全国补齐将在下次启动自动重试" if state.get("auto_fill") else ""
            self.current_label.setText(f"更新结束，但有 {state.get('failed', 0)} 个区域失败{retry_note}" + (f"：{errors[0]}" if errors else ""))
        elif status == "stopped":
            self.current_label.setText("任务已停止，已完成的部分已保存。")
        elif status == "interrupted":
            self.current_label.setText("上次任务因程序退出而中断，可重新点击开始。")
        self.counts_label.setText(
            f"任务 {done_jobs}/{total_jobs} · 抓取 {state.get('fetched', 0)} · 新增 {state.get('added', 0)} · "
            f"更新 {state.get('updated', 0)} · 未变 {state.get('unchanged', 0)} · "
            f"疑似撤销 {state.get('missing', 0)} · 失败 {state.get('failed', 0)}")

        logs = "\n".join(state.get("logs") or [])
        if logs != self._last_log:
            self._last_log = logs
            self.log_view.setPlainText(logs)
            scrollbar = self.log_view.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

        results = state.get("results") or []
        result_key = (state.get("id"), len(results))
        if result_key != self._last_result_key:
            self._last_result_key = result_key
            self._render_results(results)

        finished_new = (
            not running and status in ("done", "failed", "stopped")
            and bool(state.get("id")) and state.get("id") != self._notified_job_id
        )
        if (self._was_running and not running) or finished_new:
            # 等后台线程完全结束并完成最终持久化后，再在下一轮事件循环安全刷新各页面
            if not running:
                self._notified_job_id = state.get("id") or self._notified_job_id
            self._pending_finish = {
                "id": state.get("id") or "",
                "status": status,
                "added": int(state.get("added") or 0),
                "updated": int(state.get("updated") or 0),
                "missing": int(state.get("missing") or 0),
                "dry_run": bool(state.get("dry_run")),
                "auto_fill": bool(state.get("auto_fill")),
                "failed": int(state.get("failed") or 0),
            }
            QTimer.singleShot(0, self._finish_update_ui)
        self._was_running = running

    def _finish_update_ui(self) -> None:
        pending = self._pending_finish
        self._pending_finish = None
        if not pending or self.ctx.update_controller.running:
            return
        try:
            self.ctx.notify_data_changed()
        except Exception:  # noqa: BLE001
            log.exception("更新完成后通知界面刷新失败")
        try:
            self._refresh_history()
        except Exception:  # noqa: BLE001
            log.exception("刷新更新历史失败")
        if pending.get("status") == "done":
            try:
                if pending.get("auto_fill") and pending.get("failed", 0) > 0:
                    toast_title = "全国网点补齐结束（部分失败，将自动重试）"
                elif pending.get("auto_fill"):
                    toast_title = "全国网点补齐完成"
                else:
                    toast_title = "官网更新完成"
                widgets.toast(
                    self, "success", toast_title,
                    f"新增 {pending.get('added', 0)} · 更新 {pending.get('updated', 0)} · "
                    f"疑似撤销 {pending.get('missing', 0)}",
                )
            except Exception:  # noqa: BLE001
                log.exception("显示更新完成提示失败")

    def _render_results(self, results: list[dict]) -> None:
        self.result_table.setRowCount(len(results))
        pal = theme.palette()
        for index, entry in enumerate(results):
            status_map = {"done": "完成", "failed": "失败", "stopped": "已停止", "empty": "无数据"}
            values = [
                entry.get("label", ""), status_map.get(entry.get("status", ""), entry.get("status", "")),
                str(entry.get("total", 0)), str(entry.get("added", 0)), str(entry.get("updated", 0)),
                str(entry.get("unchanged", 0)), str(entry.get("missing", 0)), entry.get("error", ""),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 1:
                    if entry.get("status") == "failed":
                        item.setForeground(QColor(pal["red"]))
                    elif entry.get("status") == "empty":
                        item.setForeground(QColor(pal["amber"]))
                if 2 <= col <= 6:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.result_table.setItem(index, col, item)

    def _refresh_history(self) -> None:
        try:
            history = self.ctx.update_controller.history()
        except Exception:
            history = []
        self.history_table.setRowCount(len(history))
        status_map = {"done": "完成", "failed": "有失败", "stopped": "已停止", "running": "运行中", "interrupted": "中断"}
        for index, entry in enumerate(history):
            values = [
                (entry.get("at") or "")[:16].replace("T", " "),
                ("试运行·" if entry.get("dry_run") else "") + str(entry.get("mode_name") or entry.get("mode") or ""),
                str(entry.get("jobs", "")), str(entry.get("added", "")), str(entry.get("updated", "")),
                str(entry.get("missing", "")),
                f"{status_map.get(entry.get('status', ''), entry.get('status', ''))} · {entry.get('elapsed', '')}s",
            ]
            for col, value in enumerate(values):
                self.history_table.setItem(index, col, QTableWidgetItem(value))

    def on_theme_changed(self) -> None:
        self._poll()
        self._render_results(self.ctx.update_controller.snapshot().get("results") or [])