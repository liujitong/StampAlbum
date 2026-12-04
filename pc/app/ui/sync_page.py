"""数据同步页：导出/导入 zip 快照，导入前预览与自动备份。"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QVBoxLayout, QWidget,
)

from qfluentwidgets import (
    BodyLabel, CaptionLabel, CardWidget, CheckBox, ProgressBar,
    PrimaryPushButton, PushButton, StrongBodyLabel, SubtitleLabel,
)

from .. import repo
from ..config import app_root
from ..db import connect
from ..sync import merge_zip, export_zip, read_manifest, SyncError
from .dialogs import toast
from .widgets import PageHeader, StatCard


class ExportWorker(QThread):
    progress = Signal(str, int, int)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, db_path: str, zip_path: str, compress: bool, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.zip_path = zip_path
        self.compress = compress

    def run(self):
        try:
            result = export_zip(self.db_path, self.zip_path, self.compress, self.progress.emit)
            self.done.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class ImportWorker(QThread):
    progress = Signal(str, int, int)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, db_path: str, zip_path: str, backup_dir: str, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.zip_path = zip_path
        self.backup_dir = backup_dir

    def run(self):
        try:
            self.progress.emit("正在备份数据库", 0, 1)
            report = merge_zip(self.db_path, self.zip_path, self.backup_dir, True, self.progress.emit)
            self.done.emit(report)
        except Exception as exc:
            self.failed.emit(str(exc))


class SyncPage(QWidget):
    def __init__(self, db_path: str, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.export_worker = None
        self.import_worker = None
        self.pending_zip = ""
        self.preview_report = None
        self.setObjectName("syncPage")
        self.build_ui()
        self.refresh_counts()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)
        self.header = PageHeader("数据同步", "通过 zip 快照在 PC 与安卓之间对齐数据", self)
        root.addWidget(self.header)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.card_offices = StatCard("网点", "0", "#2F6BFF", self)
        self.card_postmarks = StatCard("跑戳记录", "0", "#2E9D63", self)
        self.card_images = StatCard("戳图", "0", "#C98A00", self)
        self.card_size = StatCard("数据库大小", "0 MB", "#6C757D", self)
        for card in [self.card_offices, self.card_postmarks, self.card_images, self.card_size]:
            cards.addWidget(card, 1)
        root.addLayout(cards)

        export_card = CardWidget(self)
        export_layout = QVBoxLayout(export_card)
        export_layout.setContentsMargins(18, 14, 18, 16)
        export_layout.setSpacing(8)
        export_layout.addWidget(StrongBodyLabel("导出数据快照", self))
        export_layout.addWidget(BodyLabel(
            "生成一个 .zip 文件，包含网点、跑戳记录与戳图，可复制到另一台设备导入。"
            "导出包包含删除标记，导入后删除也会同步。", self))
        self.compress_check = CheckBox("压缩图片（最长边 1600px，质量 85，原图不受影响）", self)
        export_layout.addWidget(self.compress_check)
        export_bar = QHBoxLayout()
        self.export_btn = PrimaryPushButton("导出到文件…", self)
        self.export_btn.clicked.connect(self.choose_export)
        export_bar.addWidget(self.export_btn)
        export_bar.addStretch(1)
        export_layout.addLayout(export_bar)
        self.export_progress = ProgressBar(self)
        self.export_progress.setRange(0, 100)
        self.export_progress.setValue(0)
        self.export_progress.hide()
        export_layout.addWidget(self.export_progress)
        self.export_status = CaptionLabel("", self)
        export_layout.addWidget(self.export_status)
        root.addWidget(export_card)

        import_card = CardWidget(self)
        import_layout = QVBoxLayout(import_card)
        import_layout.setContentsMargins(18, 14, 18, 16)
        import_layout.setSpacing(8)
        import_layout.addWidget(StrongBodyLabel("导入并对齐数据", self))
        import_layout.addWidget(BodyLabel(
            "选择另一台设备导出的同步包。程序会先预览新增/更新/删除数量，"
            "按 UID 与最后修改时间合并，不会覆盖更新的记录。", self))
        pick_bar = QHBoxLayout()
        self.pick_btn = PushButton("选择同步包…", self)
        self.pick_btn.clicked.connect(self.choose_import)
        self.zip_label = CaptionLabel("尚未选择文件", self)
        pick_bar.addWidget(self.pick_btn)
        pick_bar.addSpacing(8)
        pick_bar.addWidget(self.zip_label, 1)
        import_layout.addLayout(pick_bar)
        self.preview_label = CaptionLabel("", self)
        self.preview_label.setWordWrap(True)
        import_layout.addWidget(self.preview_label)
        self.backup_check = CheckBox("导入前自动备份数据库到 backups 文件夹", self)
        self.backup_check.setChecked(True)
        import_layout.addWidget(self.backup_check)
        apply_bar = QHBoxLayout()
        self.apply_btn = PrimaryPushButton("应用导入", self)
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.apply_import)
        apply_bar.addWidget(self.apply_btn)
        apply_bar.addStretch(1)
        import_layout.addLayout(apply_bar)
        self.import_progress = ProgressBar(self)
        self.import_progress.setRange(0, 100)
        self.import_progress.setValue(0)
        self.import_progress.hide()
        import_layout.addWidget(self.import_progress)
        self.import_status = CaptionLabel("", self)
        import_layout.addWidget(self.import_status)
        root.addWidget(import_card)

        note = CardWidget(self)
        note_layout = QVBoxLayout(note)
        note_layout.setContentsMargins(18, 14, 18, 16)
        note_layout.setSpacing(6)
        note_layout.addWidget(StrongBodyLabel("说明", self))
        note_layout.addWidget(BodyLabel(
            "· 数据库 Post.db 属于私有数据，不会进入 Git 仓库，请只通过本页或手动复制同步。\n"
            "· 同一网点在两台设备都修改时，以最后修改时间为准；删除采用软删除，可跨设备传播。\n"
            "· 导入包中的图片按 UID 与 SHA-256 校验，重复导入不会重复插入。", self))
        note_layout.addStretch(1)
        root.addWidget(note)
        root.addStretch(1)

    def refresh_counts(self):
        conn = connect(self.db_path)
        try:
            counts = repo.database_counts(conn)
        finally:
            conn.close()
        size = os.path.getsize(self.db_path) / (1024 * 1024) if os.path.exists(self.db_path) else 0
        self.card_offices.set_value(str(counts["offices"]))
        self.card_postmarks.set_value(str(counts["postmarks"]))
        self.card_images.set_value(str(counts["images"]))
        self.card_size.set_value(f"{size:.0f} MB")

    def choose_export(self):
        default = f"邮戳集邮册_同步_{datetime.now().strftime('%Y%m%d_%H%M')}.zip"
        path, _ = QFileDialog.getSaveFileName(self, "导出同步包", str(Path.home() / default),
                                              "同步包 (*.zip)")
        if not path:
            return
        self.export_btn.setEnabled(False)
        self.export_progress.show()
        self.export_progress.setRange(0, 100)
        self.export_progress.setValue(0)
        self.export_status.setText("正在准备导出…")
        self.export_worker = ExportWorker(self.db_path, path, self.compress_check.isChecked(), self)
        self.export_worker.progress.connect(self.on_export_progress)
        self.export_worker.done.connect(self.on_export_done)
        self.export_worker.failed.connect(self.on_export_failed)
        self.export_worker.start()

    def on_export_progress(self, stage: str, current: int, total: int):
        percent = int(current / total * 100) if total else 0
        self.export_progress.setValue(percent)
        self.export_status.setText(f"{stage}… {percent}%")

    def on_export_done(self, result: dict):
        self.export_btn.setEnabled(True)
        self.export_progress.setValue(100)
        size_mb = result["size"] / (1024 * 1024)
        self.export_status.setText(f"已导出：{result['path']}（{size_mb:.1f} MB）")
        toast(self, "success", "导出完成", f"同步包已生成，大小 {size_mb:.1f} MB")
        self.export_worker = None

    def on_export_failed(self, message: str):
        self.export_btn.setEnabled(True)
        self.export_progress.hide()
        self.export_status.setText("导出失败")
        toast(self, "error", "导出失败", message)
        self.export_worker = None

    def choose_import(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择同步包", "", "同步包 (*.zip)")
        if not path:
            return
        try:
            manifest = read_manifest(path)
            report = merge_zip(self.db_path, path, None, apply=False)
        except (SyncError, Exception) as exc:
            toast(self, "error", "无法读取同步包", str(exc))
            return
        self.pending_zip = path
        self.preview_report = report
        self.zip_label.setText(Path(path).name)
        counts = manifest.get("counts", {})
        r = report
        self.preview_label.setText(
            f"导出时间：{manifest.get('exported_at', '-')} · 来源：{manifest.get('device_name', '-')}"
            f"（{manifest.get('image_mode', '-')}）\n"
            f"包内：网点 {counts.get('offices', 0)} / 跑戳 {counts.get('postmarks', 0)} / 图片 {counts.get('images', 0)}\n"
            f"预计：网点 新增 {r['offices']['added']} 更新 {r['offices']['updated']} "
            f"删除 {r['offices']['deleted']} · 跑戳 新增 {r['postmarks']['added']} "
            f"更新 {r['postmarks']['updated']} · 图片 新增 {r['images']['added']} "
            f"更新 {r['images']['updated']}"
        )
        self.apply_btn.setEnabled(True)
        toast(self, "success", "同步包有效", "已生成合并预览，确认后可应用导入")

    def apply_import(self):
        if not self.pending_zip or not self.preview_report:
            return
        backup_dir = str(app_root() / "backups") if self.backup_check.isChecked() else ""
        self.apply_btn.setEnabled(False)
        self.pick_btn.setEnabled(False)
        self.import_progress.show()
        self.import_progress.setRange(0, 0)
        self.import_status.setText("正在导入…")
        self.import_worker = ImportWorker(self.db_path, self.pending_zip, backup_dir, self)
        self.import_worker.progress.connect(self.on_import_progress)
        self.import_worker.done.connect(self.on_import_done)
        self.import_worker.failed.connect(self.on_import_failed)
        self.import_worker.start()

    def on_import_progress(self, stage: str, current: int, total: int):
        if total <= 1 and stage.startswith("正在备份"):
            self.import_progress.setRange(0, 0)
            self.import_status.setText("正在备份数据库…")
            return
        self.import_progress.setRange(0, 100)
        percent = int(current / total * 100) if total else 0
        self.import_progress.setValue(percent)
        self.import_status.setText(f"{stage}… {percent}%")

    def on_import_done(self, report: dict):
        self.import_progress.setRange(0, 100)
        self.import_progress.setValue(100)
        self.import_status.setText("导入完成")
        self.pick_btn.setEnabled(True)
        self.apply_btn.setEnabled(True)
        self.import_worker = None
        r = report
        toast(self, "success", "导入完成",
              f"网点 +{r['offices']['added']} ~{r['offices']['updated']} -{r['offices']['deleted']}；"
              f"跑戳 +{r['postmarks']['added']} ~{r['postmarks']['updated']}；"
              f"图片 +{r['images']['added']} ~{r['images']['updated']}")
        self.refresh_counts()
        window = self.window()
        if hasattr(window, "refresh_all"):
            window.refresh_all()

    def on_import_failed(self, message: str):
        self.pick_btn.setEnabled(True)
        self.apply_btn.setEnabled(True)
        self.import_progress.hide()
        self.import_status.setText("导入失败")
        toast(self, "error", "导入失败", message)
        self.import_worker = None

    def refresh(self):
        self.refresh_counts()
