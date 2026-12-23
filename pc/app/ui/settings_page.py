"""设置页：外观、地图与高德 Key、备份/恢复/体检、自动更新计划与关于。"""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QScrollArea, QVBoxLayout, QWidget)
from PySide6.QtCore import QUrl
from qfluentwidgets import (BodyLabel, CaptionLabel, ComboBox, FluentIcon, LineEdit, PrimaryPushButton,
                            PushButton, StrongBodyLabel)

from .. import backup, official, repo
from ..config import APP_NAME, APP_VERSION, home_root
from ..context import AppContext
from ..db import get_meta
from . import theme, widgets
from .widgets import PageHeader, PillLabel, SurfaceCard, card_title, format_time


class BackupListDialog(QDialog):
    def __init__(self, backups: list[Path], parent=None):
        super().__init__(parent)
        self.setWindowTitle("恢复备份")
        self.setMinimumSize(500, 380)
        self._selected: Path | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(widgets.SubtitleLabel("选择一个备份恢复"))
        layout.addWidget(CaptionLabel("恢复前会自动备份当前数据库；恢复后页面数据会刷新。"))
        self.list_widget = QListWidget()
        for path in backups:
            size = path.stat().st_size / 1024
            modified = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            item_text = f"{path.name}　·　{modified}　·　{size:.0f} KB"
            self.list_widget.addItem(item_text)
        if backups:
            self.list_widget.setCurrentRow(0)
        layout.addWidget(self.list_widget, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = PushButton("取消")
        cancel.clicked.connect(self.reject)
        ok = PrimaryPushButton("恢复所选")
        ok.clicked.connect(self._accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        layout.addLayout(row)
        self._backups = backups

    def _accept(self):
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._backups):
            self._selected = self._backups[row]
            self.accept()

    def selected(self) -> Path | None:
        return self._selected


class SettingsPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("SettingsPage")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background: transparent; border: none;}")
        outer.addWidget(scroll)
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 22, 28, 28)
        layout.setSpacing(14)
        scroll.setWidget(content)
        layout.addWidget(PageHeader("设置", "外观、地图、数据安全与自动化"))

        # ---------------- 外观
        look_card = SurfaceCard(padding=16)
        look_card.body.addWidget(card_title("外观"))
        look_row = QHBoxLayout()
        look_row.setSpacing(10)
        look_row.addWidget(BodyLabel("主题模式"))
        self.theme_combo = ComboBox()
        self.theme_combo.addItems(["浅色", "深色"])
        self.theme_combo.setCurrentIndex(1 if ctx.settings.get("theme") == "dark" else 0)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        look_row.addWidget(self.theme_combo)
        look_row.addSpacing(16)
        look_row.addWidget(BodyLabel("界面字号"))
        self.font_combo = ComboBox()
        for label, value in theme.FONT_SCALE_CHOICES:
            self.font_combo.addItem(label)
        scale_values = [v for _, v in theme.FONT_SCALE_CHOICES]
        current_scale = int(ctx.settings.get("font_scale") or 100)
        self.font_combo.setCurrentIndex(scale_values.index(current_scale) if current_scale in scale_values else 0)
        self.font_combo.currentIndexChanged.connect(self._on_font_changed)
        look_row.addWidget(self.font_combo)
        look_row.addStretch(1)
        look_card.body.addLayout(look_row)
        layout.addWidget(look_card)

        # ---------------- 地图
        map_card = SurfaceCard(padding=16)
        map_card.body.addWidget(card_title("邮戳地图"))
        map_row = QHBoxLayout()
        map_row.addWidget(BodyLabel("底图风格"))
        self.map_style_combo = ComboBox()
        self.map_style_combo.addItems([geo_label for geo_label in ("矢量地图（带路网与注记）", "卫星影像")])
        self.map_style_combo.setCurrentIndex(1 if ctx.settings.get("map_style") == "satellite" else 0)
        self.map_style_combo.currentIndexChanged.connect(self._on_map_style)
        map_row.addWidget(self.map_style_combo)
        map_row.addStretch(1)
        map_card.body.addLayout(map_row)
        key_row = QHBoxLayout()
        key_row.addWidget(BodyLabel("高德 Web 服务 Key（可选）"))
        self.key_edit = LineEdit()
        self.key_edit.setPlaceholderText("留空则使用离线区县中心点近似定位")
        self.key_edit.setText(ctx.settings.get("amap_key") or "")
        self.key_edit.setEchoMode(LineEdit.EchoMode.Password)
        self.key_edit.setMinimumWidth(320)
        key_row.addWidget(self.key_edit, 1)
        self.key_status = PillLabel("已配置" if (ctx.settings.get("amap_key") or "").strip() else "未配置",
                                    "green" if (ctx.settings.get("amap_key") or "").strip() else "amber")
        key_row.addWidget(self.key_status)
        save_key_btn = PrimaryPushButton("保存 Key")
        save_key_btn.clicked.connect(self._save_key)
        key_row.addWidget(save_key_btn)
        map_card.body.addLayout(key_row)
        hint = CaptionLabel("底图瓦片使用高德公开 XYZ 瓦片，无需 Key；只有「高德精确校准」在线地理编码需要免费的 Web 服务 Key"
                            "（在高德开放平台创建“Web服务”类型应用即可）。离线定位精度为区县近似，可在地图上右键手动标注。")
        hint.setWordWrap(True)
        map_card.body.addWidget(hint)
        layout.addWidget(map_card)

        # ---------------- 数据与安全
        data_card = SurfaceCard(padding=16)
        data_card.body.addWidget(card_title("数据与安全"))
        path_row = QHBoxLayout()
        path_row.addWidget(CaptionLabel("数据库"))
        path_label = BodyLabel(self.ctx.db_path)
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path_row.addWidget(path_label, 1)
        copy_btn = PushButton(FluentIcon.COPY, "复制路径")
        copy_btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.ctx.db_path))
        path_row.addWidget(copy_btn)
        data_card.body.addLayout(path_row)
        config_row = QHBoxLayout()
        config_row.addWidget(CaptionLabel("配置/缓存/备份"))
        config_label = BodyLabel(str(home_root()))
        config_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        config_row.addWidget(config_label, 1)
        config_copy = PushButton(FluentIcon.COPY, "复制路径")
        config_copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(str(home_root())))
        config_row.addWidget(config_copy)
        data_card.body.addLayout(config_row)
        config_hint = CaptionLabel("所有设置、瓦片缓存、日志与备份只保存在程序所在目录，不写入系统 APPDATA，卸载/迁移时整目录拷贝即可。")
        config_hint.setWordWrap(True)
        data_card.body.addWidget(config_hint)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        for text, icon, handler in (
            ("立即备份", FluentIcon.SAVE, self._backup_now),
            ("打开备份目录", FluentIcon.FOLDER, self._open_backups),
            ("恢复备份…", FluentIcon.HISTORY, self._restore_backup),
            ("导出 CSV…", FluentIcon.SAVE_AS, self._export_csv),
            ("数据库体检", FluentIcon.COMPLETION if hasattr(FluentIcon, "COMPLETION") else FluentIcon.ACCEPT, self._check_db),
        ):
            btn = PushButton(icon, text)
            btn.clicked.connect(handler)
            btn_row.addWidget(btn)
        btn_row.addStretch(1)
        data_card.body.addLayout(btn_row)
        self.data_status = CaptionLabel("每天首次启动会自动备份一次数据库；所有同步/导入前也会自动备份。")
        self.data_status.setWordWrap(True)
        data_card.body.addWidget(self.data_status)
        self.cleanup_btn = PushButton("清理孤儿记录")
        self.cleanup_btn.setVisible(False)
        self.cleanup_btn.clicked.connect(self._cleanup_orphans)
        data_card.body.addWidget(self.cleanup_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(data_card)

        # ---------------- 自动更新
        auto_card = SurfaceCard(padding=16)
        auto_card.body.addWidget(card_title("官网数据自动更新"))
        self.auto_info = CaptionLabel("")
        self.auto_info.setWordWrap(True)
        auto_card.body.addWidget(self.auto_info)
        open_update = PushButton(FluentIcon.CLOUD_DOWNLOAD if hasattr(FluentIcon, "CLOUD_DOWNLOAD") else FluentIcon.CLOUD, "打开更新中心")
        open_update.clicked.connect(lambda: ctx.navigate("update"))
        auto_card.body.addWidget(open_update, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(auto_card)

        # ---------------- 关于
        about_card = SurfaceCard(padding=16)
        about_card.body.addWidget(card_title("关于"))
        form = QFormLayout()
        form.setSpacing(6)
        form.addRow("应用", BodyLabel(f"{APP_NAME} {APP_VERSION}"))
        form.addRow("设备", BodyLabel(f"{ctx.device_name()} · {ctx.device_id()[:8]}"))
        form.addRow("数据来源", BodyLabel("中国邮政官网网点接口（仅作个人集邮记录）、高德公开瓦片、阿里 DataV 行政区划中心点"))
        form.addRow("版本说明", CaptionLabel("v3.1：成就中心（七大类五档位·积分等级）、统计可视化中心（环形图/热力图/月度趋势/排行）、配置与缓存仅保存于程序目录；延续 v3.0 现代界面、统一同步页、官网全量并发更新与月度计划、邮戳地图、收藏与备份体检"))
        about_card.body.addLayout(form)
        layout.addWidget(about_card)
        layout.addStretch(1)

    def _on_theme_changed(self, index: int):
        self.ctx.settings["theme"] = "dark" if index == 1 else "light"
        self.ctx.apply_appearance()

    def _on_font_changed(self, index: int):
        values = [v for _, v in theme.FONT_SCALE_CHOICES]
        self.ctx.settings["font_scale"] = values[max(0, min(index, len(values) - 1))]
        self.ctx.apply_appearance()

    def _on_map_style(self, index: int):
        self.ctx.settings["map_style"] = "satellite" if index == 1 else "vector"
        self.ctx.save_settings()
        if self.ctx.main_window is not None:
            page = self.ctx.main_window.pages.get("map")
            if page is not None:
                page.map_widget.set_style(self.ctx.settings["map_style"])

    def _save_key(self):
        key = self.key_edit.text().strip()
        self.ctx.settings["amap_key"] = key
        self.ctx.save_settings()
        self.key_status.set_status("已配置" if key else "未配置", "green" if key else "amber")
        widgets.toast(self, "success", "已保存高德 Key" if key else "已清除高德 Key")

    def _backup_now(self):
        try:
            path = backup.create_backup(self.ctx.db_path, self.ctx.backups_dir, "手动")
            backup.prune_backups(self.ctx.backups_dir, 12)
            self.data_status.setText(f"备份成功：{path}")
            self.ctx.log("backup", f"手动备份 → {path.name}")
            widgets.toast(self, "success", "备份完成", path.name)
            self.ctx.notify_data_changed()
        except Exception as exc:  # noqa: BLE001
            widgets.toast(self, "error", "备份失败", str(exc))

    def _open_backups(self):
        self.ctx.backups_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ctx.backups_dir)))

    def _restore_backup(self):
        backups = backup.list_backups(self.ctx.backups_dir)
        if not backups:
            widgets.toast(self, "info", "还没有备份文件", "点击「立即备份」创建第一份备份")
            return
        dialog = BackupListDialog(backups, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = dialog.selected()
        if not selected:
            return
        if not widgets.confirm(self, "恢复备份", f"将用备份「{selected.name}」覆盖当前数据库。\n恢复前会自动保存当前数据库，确定继续吗？",
                               "恢复", "取消"):
            return
        try:
            backup.restore_backup(self.ctx.db_path, selected, self.ctx.backups_dir)
            self.ctx.log("backup", f"恢复备份 {selected.name}")
            widgets.toast(self, "success", "恢复完成", "页面数据已刷新")
            self.ctx.notify_data_changed()
        except Exception as exc:  # noqa: BLE001
            widgets.toast(self, "error", "恢复失败", str(exc))

    def _export_csv(self):
        default_name = f"网点数据_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "导出 CSV", default_name, "CSV 文件 (*.csv)")
        if not path:
            return
        conn = self.ctx.connect()
        try:
            count = backup.export_csv(conn, path)
        finally:
            conn.close()
        self.ctx.log("sync", f"导出 CSV：{count} 条网点")
        widgets.toast(self, "success", f"已导出 {count} 条网点数据")

    def _check_db(self):
        ok, message = backup.integrity_check(self.ctx.db_path)
        conn = self.ctx.connect()
        try:
            orphans = backup.orphan_counts(conn)
            counts = repo.database_counts(conn)
        finally:
            conn.close()
        self.cleanup_btn.setVisible(bool(orphans["postmarks"] or orphans["images"]))
        if ok:
            self.data_status.setText(
                f"体检通过：数据库完整；网点 {counts['offices']}、跑戳 {counts['postmarks']}、戳图 {counts['images']}；"
                f"孤儿跑戳 {orphans['postmarks']} 条、孤儿戳图 {orphans['images']} 张。")
            widgets.toast(self, "success", "数据库体检通过")
        else:
            self.data_status.setText(f"体检发现问题：{message}")
            widgets.toast(self, "error", "数据库体检未通过", message)

    def _cleanup_orphans(self):
        if not widgets.confirm(self, "清理孤儿记录", "将删除不存在所属网点的跑戳记录与戳图（执行前自动备份）。确定继续吗？",
                               "清理", "取消"):
            return
        try:
            removed = backup.cleanup_orphans(self.ctx.db_path, self.ctx.backups_dir)
            self.cleanup_btn.setVisible(False)
            self.data_status.setText(f"已清理孤儿跑戳 {removed['postmarks']} 条、孤儿戳图 {removed['images']} 张，并已自动备份。")
            self.ctx.log("backup", f"清理孤儿记录：跑戳 {removed['postmarks']}、戳图 {removed['images']}")
            widgets.toast(self, "success", "清理完成")
            self.ctx.notify_data_changed()
        except Exception as exc:  # noqa: BLE001
            widgets.toast(self, "error", "清理失败", str(exc))

    def refresh(self):
        conn = self.ctx.connect()
        try:
            last_auto = get_meta(conn, "auto_update_last")
        finally:
            conn.close()
        status = official.schedule_status(self.ctx.settings, last_auto)
        if status["enabled"]:
            self.auto_info.setText(
                f"已启用：每月 {self.ctx.settings.get('auto_update_day')} 日 {int(self.ctx.settings.get('auto_update_hour', 0)):02d}:00，"
                f"范围：{'全国' if self.ctx.settings.get('auto_update_scope') == 'all' else '已导入省份'}；"
                f"下次：{status['next_run'].replace('T', ' ')}。修改请到更新中心。")
        else:
            self.auto_info.setText("月度自动更新未启用。可在「更新中心」开启并设置日期、时间与范围。")

    def on_theme_changed(self):
        self.update()