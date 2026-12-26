"""设置页：外观、应用更新（Gitee/GitHub Releases）、数据安全、自动更新计划与关于。"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QProgressBar, QScrollArea, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, FluentIcon, PrimaryPushButton,
                            PushButton, StrongBodyLabel, SwitchButton)

from .. import app_updater, backup, official, repo
from ..config import APP_NAME, APP_VERSION, cache_root, home_root
from ..context import AppContext
from ..db import get_meta
from . import theme, widgets
from .widgets import PageHeader, PillLabel, SurfaceCard, card_title

SOURCE_LABELS = ["自动（Gitee + GitHub）", "仅 Gitee", "仅 GitHub"]
SOURCE_VALUES = ["auto", "gitee", "github"]


class UpdateCheckWorker(QThread):
    done = Signal(dict)

    def __init__(self, source: str, parent=None):
        super().__init__(parent)
        self.source = source

    def run(self):  # noqa: D401
        try:
            result = app_updater.check_for_update(APP_VERSION, self.source, "pc")
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "available": False, "current": APP_VERSION, "error": str(exc)}
        self.done.emit(result)


class UpdateDownloadWorker(QThread):
    progress = Signal(int, int)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, info: dict, dest_dir: Path, parent=None):
        super().__init__(parent)
        self.info = info
        self.dest_dir = dest_dir

    def run(self):  # noqa: D401
        try:
            result = app_updater.download_update(
                self.info, self.dest_dir, progress=lambda done, total: self.progress.emit(done, total)
            )
            self.done.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class BackupListDialog(QDialog):
    def __init__(self, backups: list[Path], parent=None):
        super().__init__(parent)
        self.setWindowTitle("恢复备份")
        self.setMinimumSize(540, 400)
        self._selected: Path | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(12)
        layout.addWidget(widgets.SubtitleLabel("选择一个备份恢复"))
        layout.addWidget(CaptionLabel("恢复前会自动备份当前数据库；恢复后页面数据会刷新。"))
        self.list_widget = QListWidget()
        self.list_widget.setAlternatingRowColors(False)
        theme.style_data_view(self.list_widget, bordered=True)
        for path in backups:
            size = path.stat().st_size / 1024
            modified = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            self.list_widget.addItem(f"{path.name}　·　{modified}　·　{size:.0f} KB")
        if backups:
            self.list_widget.setCurrentRow(0)
        layout.addWidget(self.list_widget, 1)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        cancel = PushButton("取消")
        cancel.setMinimumWidth(92)
        cancel.clicked.connect(self.reject)
        ok = PrimaryPushButton("恢复所选")
        ok.setMinimumWidth(110)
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
        self._update_result: dict | None = None
        self._downloaded: dict | None = None
        self._check_worker: UpdateCheckWorker | None = None
        self._download_worker: UpdateDownloadWorker | None = None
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
        layout.addWidget(PageHeader("设置", "外观、应用更新、数据安全与自动化"))

        # ---------------- 外观
        look_card = SurfaceCard(padding=18)
        look_card.body.addWidget(card_title("外观"))
        look_row = QHBoxLayout()
        look_row.setSpacing(10)
        look_row.addWidget(BodyLabel("主题模式"))
        self.theme_combo = ComboBox()
        self.theme_combo.addItems(["浅色", "深色"])
        self.theme_combo.setCurrentIndex(1 if ctx.settings.get("theme") == "dark" else 0)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        look_row.addWidget(self.theme_combo)
        look_row.addSpacing(18)
        look_row.addWidget(BodyLabel("界面字号"))
        self.font_combo = ComboBox()
        for label, _value in theme.FONT_SCALE_CHOICES:
            self.font_combo.addItem(label)
        scale_values = [v for _, v in theme.FONT_SCALE_CHOICES]
        current_scale = int(ctx.settings.get("font_scale") or 100)
        self.font_combo.setCurrentIndex(scale_values.index(current_scale) if current_scale in scale_values else 0)
        self.font_combo.currentIndexChanged.connect(self._on_font_changed)
        look_row.addWidget(self.font_combo)
        look_row.addStretch(1)
        look_card.body.addLayout(look_row)
        layout.addWidget(look_card)

        # ---------------- 应用更新（Gitee / GitHub Releases）
        upd_card = SurfaceCard(padding=18)
        upd_head = QHBoxLayout()
        upd_head.setSpacing(10)
        upd_head.addWidget(card_title("应用更新"))
        upd_head.addWidget(PillLabel(f"当前 v{APP_VERSION}", "primary"))
        upd_head.addStretch(1)
        upd_head.addWidget(CaptionLabel("更新源"))
        self.update_source_combo = ComboBox()
        self.update_source_combo.addItems(SOURCE_LABELS)
        source = ctx.settings.get("app_update_source") or "auto"
        self.update_source_combo.setCurrentIndex(SOURCE_VALUES.index(source) if source in SOURCE_VALUES else 0)
        self.update_source_combo.setMinimumWidth(190)
        self.update_source_combo.currentIndexChanged.connect(self._on_update_source_changed)
        upd_head.addWidget(self.update_source_combo)
        self.check_update_btn = PrimaryPushButton("检查更新")
        self.check_update_btn.setMinimumWidth(112)
        self.check_update_btn.clicked.connect(lambda: self._check_update(silent=False))
        upd_head.addWidget(self.check_update_btn)
        upd_card.body.addLayout(upd_head)
        self.auto_check_update = CheckBox("启动时自动检查新版本")
        self.auto_check_update.setChecked(bool(ctx.settings.get("app_auto_check", True)))
        self.auto_check_update.stateChanged.connect(self._on_auto_check_changed)
        upd_card.body.addWidget(self.auto_check_update)
        self.update_status = CaptionLabel("点击「检查更新」从 Gitee / GitHub Releases 发现新版本；下载后自动校验 SHA-256。")
        self.update_status.setWordWrap(True)
        upd_card.body.addWidget(self.update_status)
        self.update_notes = BodyLabel("")
        self.update_notes.setWordWrap(True)
        self.update_notes.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.update_notes.setVisible(False)
        upd_card.body.addWidget(self.update_notes)
        self.update_progress = QProgressBar()
        self.update_progress.setRange(0, 100)
        self.update_progress.setFixedHeight(8)
        self.update_progress.setTextVisible(False)
        self.update_progress.setVisible(False)
        upd_card.body.addWidget(self.update_progress)
        self.update_detail = CaptionLabel("")
        self.update_detail.setWordWrap(True)
        upd_card.body.addWidget(self.update_detail)
        upd_actions = QHBoxLayout()
        upd_actions.setSpacing(8)
        self.download_update_btn = PrimaryPushButton(FluentIcon.DOWNLOAD, "下载并校验")
        self.download_update_btn.clicked.connect(self._download_update)
        self.download_update_btn.setVisible(False)
        self.install_update_btn = PushButton(FluentIcon.SYNC, "立即更新并重启")
        self.install_update_btn.clicked.connect(self._install_update)
        self.install_update_btn.setVisible(False)
        self.release_page_btn = PushButton(FluentIcon.LINK, "打开发布页")
        self.release_page_btn.clicked.connect(self._open_release_page)
        self.release_page_btn.setVisible(False)
        upd_actions.addWidget(self.download_update_btn)
        upd_actions.addWidget(self.install_update_btn)
        upd_actions.addWidget(self.release_page_btn)
        upd_actions.addStretch(1)
        upd_card.body.addLayout(upd_actions)
        layout.addWidget(upd_card)

        # ---------------- 数据与安全
        data_card = SurfaceCard(padding=18)
        data_card.body.addWidget(card_title("数据与安全"))
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        path_row.addWidget(CaptionLabel("数据库"))
        path_label = BodyLabel(self.ctx.db_path)
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path_row.addWidget(path_label, 1)
        copy_btn = PushButton(FluentIcon.COPY, "复制路径")
        copy_btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.ctx.db_path))
        path_row.addWidget(copy_btn)
        data_card.body.addLayout(path_row)
        config_row = QHBoxLayout()
        config_row.setSpacing(8)
        config_row.addWidget(CaptionLabel("配置/缓存/备份"))
        config_label = BodyLabel(str(home_root()))
        config_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        config_row.addWidget(config_label, 1)
        config_copy = PushButton(FluentIcon.COPY, "复制路径")
        config_copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(str(home_root())))
        config_row.addWidget(config_copy)
        data_card.body.addLayout(config_row)
        config_hint = CaptionLabel("所有设置、更新包缓存、日志与备份只保存在程序所在目录，不写入系统 APPDATA；整目录拷贝即可迁移。")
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
        auto_card = SurfaceCard(padding=18)
        auto_card.body.addWidget(card_title("官网数据自动更新"))
        self.auto_info = CaptionLabel("")
        self.auto_info.setWordWrap(True)
        auto_card.body.addWidget(self.auto_info)
        open_update = PushButton(FluentIcon.CLOUD_DOWNLOAD if hasattr(FluentIcon, "CLOUD_DOWNLOAD") else FluentIcon.CLOUD, "打开更新中心")
        open_update.clicked.connect(lambda: ctx.navigate("update"))
        auto_card.body.addWidget(open_update, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(auto_card)

        # ---------------- 关于
        about_card = SurfaceCard(padding=18)
        about_card.body.addWidget(card_title("关于"))
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        form.addRow("应用", BodyLabel(f"{APP_NAME} {APP_VERSION}"))
        form.addRow("设备", BodyLabel(f"{ctx.device_name()} · {ctx.device_id()[:8]}"))
        form.addRow("数据来源", BodyLabel("中国邮政官网网点接口（仅作个人集邮记录）、行政区划静态数据"))
        version_note = CaptionLabel(
            "v3.2：营业日程改为周一至周日七色块并支持官网营业时间；景戳信息自动拆分计数并可填写戳卡名称；"
            "戳图支持自定义命名；彻底移除地图功能；支持从 Gitee / GitHub Releases 发现、校验并安装新版本。"
        )
        version_note.setWordWrap(True)
        form.addRow("版本说明", version_note)
        about_card.body.addLayout(form)
        layout.addWidget(about_card)
        layout.addStretch(1)

    # ------------------------------------------------------------ 外观
    def _on_theme_changed(self, index: int):
        self.ctx.settings["theme"] = "dark" if index == 1 else "light"
        self.ctx.apply_appearance()

    def _on_font_changed(self, index: int):
        values = [v for _, v in theme.FONT_SCALE_CHOICES]
        self.ctx.settings["font_scale"] = values[max(0, min(index, len(values) - 1))]
        self.ctx.apply_appearance()

    # ------------------------------------------------------------ 应用更新
    def _on_update_source_changed(self, index: int):
        self.ctx.settings["app_update_source"] = SOURCE_VALUES[max(0, min(index, len(SOURCE_VALUES) - 1))]
        self.ctx.save_settings()
        self.update_status.setText("更新源已切换，点击「检查更新」重新检测。")
        self._reset_update_actions()

    def _on_auto_check_changed(self, state):
        self.ctx.settings["app_auto_check"] = bool(state) if not isinstance(state, int) else state != 0
        self.ctx.save_settings()

    def _reset_update_actions(self):
        self._update_result = None
        self._downloaded = None
        for widget in (self.download_update_btn, self.install_update_btn, self.release_page_btn,
                       self.update_notes, self.update_progress):
            widget.setVisible(False)
        self.update_detail.setText("")

    def check_update_silently(self):
        if not self.ctx.settings.get("app_auto_check", True):
            return
        self._check_update(silent=True)

    def _check_update(self, silent: bool = False):
        if self._check_worker is not None and self._check_worker.isRunning():
            return
        self._reset_update_actions()
        self.check_update_btn.setEnabled(False)
        self.update_status.setText("正在检查 Gitee / GitHub Releases…")
        source = SOURCE_VALUES[max(0, self.update_source_combo.currentIndex())]
        self._check_worker = UpdateCheckWorker(source, self)
        self._check_worker.done.connect(lambda result, quiet=silent: self._on_check_done(result, quiet))
        self._check_worker.start()

    def _on_check_done(self, result: dict, silent: bool = False):
        self.check_update_btn.setEnabled(True)
        self._update_result = result
        if not result.get("ok"):
            message = result.get("error") or "网络不可用"
            self.update_status.setText(f"检查失败：{message}")
            if not silent:
                widgets.toast(self, "error", "检查更新失败", message)
            return
        if not result.get("available"):
            self.update_status.setText(f"当前已是最新版本 v{APP_VERSION}（更新源可用）。")
            if not silent:
                widgets.toast(self, "success", "已是最新版本", f"当前 v{APP_VERSION}")
            return
        latest = result.get("latest") or {}
        asset = result.get("asset") or {}
        source_name = "Gitee" if latest.get("source") == "gitee" else "GitHub"
        self.update_status.setText(
            f"发现新版本 v{app_updater.parse_version(latest.get('version')) and '.'.join(str(x) for x in app_updater.parse_version(latest.get('version'))[:3])}"
            f"（当前 v{APP_VERSION} · 来源 {source_name}）。"
        )
        notes = (latest.get("notes") or "").strip()
        self.update_notes.setText(notes[:800] + ("…" if len(notes) > 800 else ""))
        self.update_notes.setVisible(bool(notes))
        size_mb = (int(asset.get("size") or 0) / 1024 / 1024)
        verify_text = "提供 SHA-256 校验文件" if result.get("checksum_asset") else "该 Release 未提供校验文件"
        self.update_detail.setText(f"安装包：{asset.get('name')} · {size_mb:.1f} MB · {verify_text}")
        self.download_update_btn.setVisible(True)
        self.download_update_btn.setEnabled(True)
        self.release_page_btn.setVisible(bool(latest.get("html_url")))
        if not silent:
            widgets.toast(self, "info", f"发现新版本 v{latest.get('version')}", "点击「下载并校验」获取更新包")

    def _download_update(self):
        info = self._update_result
        if not info or not info.get("available"):
            return
        if self._download_worker is not None and self._download_worker.isRunning():
            return
        self.download_update_btn.setEnabled(False)
        self.install_update_btn.setVisible(False)
        self.update_progress.setVisible(True)
        self.update_progress.setValue(0)
        self.update_status.setText("正在下载更新包…")
        self._download_worker = UpdateDownloadWorker(info, app_updater.updates_dir(cache_root()), self)
        self._download_worker.progress.connect(self._on_download_progress)
        self._download_worker.done.connect(self._on_download_done)
        self._download_worker.failed.connect(self._on_download_failed)
        self._download_worker.start()

    def _on_download_progress(self, done: int, total: int):
        if total > 0:
            self.update_progress.setRange(0, 100)
            self.update_progress.setValue(min(100, int(done * 100 / total)))
            self.update_status.setText(f"正在下载更新包… {done / 1024 / 1024:.1f} / {total / 1024 / 1024:.1f} MB")
        else:
            self.update_progress.setRange(0, 0)
            self.update_status.setText(f"正在下载更新包… {done / 1024 / 1024:.1f} MB")

    def _on_download_done(self, result: dict):
        self._downloaded = result
        self.update_progress.setVisible(False)
        self.download_update_btn.setEnabled(True)
        verified = bool(result.get("verified"))
        self.update_status.setText("更新包下载完成并通过 SHA-256 校验。" if verified else "更新包下载完成（Release 未提供校验文件）。")
        self.update_detail.setText(f"已保存到：{result['path']} · {result['size'] / 1024 / 1024:.1f} MB")
        if getattr(sys, "frozen", False):
            self.install_update_btn.setVisible(True)
        else:
            self.update_status.setText(self.update_status.text() + " 源码模式仅下载，不执行自替换。")
        widgets.toast(self, "success", "更新包已就绪", "点击「立即更新并重启」完成升级" if getattr(sys, "frozen", False) else "可在打包版中自动安装")

    def _on_download_failed(self, message: str):
        self.update_progress.setVisible(False)
        self.download_update_btn.setEnabled(True)
        self.update_status.setText(f"下载失败：{message}")
        widgets.toast(self, "error", "更新包下载失败", message)

    def _install_update(self):
        if not self._downloaded:
            return
        latest = (self._update_result or {}).get("latest") or {}
        if not widgets.confirm(self, "立即更新", f"将退出程序、替换为 v{latest.get('version')} 并自动重启。\n确定现在更新吗？",
                               "更新并重启", "稍后"):
            return
        try:
            app_updater.prepare_apply_windows(self._downloaded["path"], pid=os.getpid(), work_dir=home_root())
            widgets.toast(self, "info", "正在退出并应用更新", "程序会自动重启")
            QTimer.singleShot(350, lambda: self.ctx.main_window.close() if self.ctx.main_window else None)
        except Exception as exc:  # noqa: BLE001
            widgets.toast(self, "error", "无法启动更新", str(exc))

    def _open_release_page(self):
        latest = (self._update_result or {}).get("latest") or {}
        url = str(latest.get("html_url") or "")
        if url.startswith("https://"):
            QDesktopServices.openUrl(QUrl(url))

    # ------------------------------------------------------------ 数据与安全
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