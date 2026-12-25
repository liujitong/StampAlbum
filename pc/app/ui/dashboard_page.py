"""工作台首页：收集概览、进度、省份排行、成就徽章与最近动态。"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, FlowLayout, PrimaryPushButton,
                            PushButton, StrongBodyLabel, SubtitleLabel, TitleLabel)

from .. import repo
from ..context import AppContext
from ..official import MODE_NAMES, schedule_status
from ..db import get_meta
from . import widgets
from .widgets import (EmptyState, MetricCard, MiniBar, PillLabel, ProgressRing, SurfaceCard,
                      card_title, format_ago, format_time)

KIND_LABEL = {"update": ("官网更新", "blue"), "sync": ("同步包", "primary"),
              "lan": ("局域网", "amber"), "import": ("导入", "blue"), "backup": ("备份", "green")}


def _greeting() -> str:
    hour = datetime.now().hour
    if hour < 6:
        return "夜深了"
    if hour < 12:
        return "上午好"
    if hour < 14:
        return "中午好"
    if hour < 18:
        return "下午好"
    return "晚上好"


class DashboardPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("DashboardPage")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background: transparent; border: none;} QScrollArea > QWidget > QWidget{background: transparent;}")
        outer.addWidget(scroll)

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        self.layout_main = QVBoxLayout(content)
        self.layout_main.setContentsMargins(28, 22, 28, 28)
        self.layout_main.setSpacing(16)
        scroll.setWidget(content)

        # ---------------- Hero
        self.hero = SurfaceCard(hero=True, padding=26)
        hero_row = QHBoxLayout()
        hero_row.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(6)
        self.welcome_label = QLabel()
        self.welcome_label.setStyleSheet("color: rgba(255,255,255,0.82); font-size: 13px; background: transparent;")
        self.hero_title = QLabel("邮戳收藏工作台")
        self.hero_title.setStyleSheet("color: white; font-size: 30px; font-weight: 700; background: transparent;")
        self.hero_sub = QLabel("把走过的邮局，盖成一本看得见的集邮册。")
        self.hero_sub.setStyleSheet("color: rgba(255,255,255,0.78); font-size: 13px; background: transparent;")
        left.addWidget(self.welcome_label)
        left.addWidget(self.hero_title)
        left.addWidget(self.hero_sub)
        left.addSpacing(8)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.btn_update = QPushButton("官网数据更新")
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.setStyleSheet(
            "QPushButton{background:white; color:#123B30; border:none; border-radius:8px;"
            "padding:8px 16px; font-weight:600;} QPushButton:hover{background:#E9F5F0;}")
        self.btn_update.clicked.connect(lambda: ctx.navigate("update"))
        for text, key, icon in (("局域网互传", "sync", FluentIcon.WIFI), ("戳卡画廊", "gallery", FluentIcon.PHOTO)):
            btn = QPushButton(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton{background:rgba(255,255,255,0.14); color:white; border:1px solid rgba(255,255,255,0.32);"
                "border-radius:8px; padding:8px 14px;} QPushButton:hover{background:rgba(255,255,255,0.24);}")
            btn.clicked.connect(lambda _=False, k=key: ctx.navigate(k))
            actions.addWidget(btn)
        actions.addStretch(1)
        left.addLayout(actions)
        hero_row.addLayout(left, 1)

        right = QVBoxLayout()
        right.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.hero_rate = QLabel("0%")
        self.hero_rate.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.hero_rate.setStyleSheet("color: white; font-size: 56px; font-weight: 700; background: transparent;")
        self.hero_rate_caption = QLabel("日戳 + 景戳综合完成度")
        self.hero_rate_caption.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.hero_rate_caption.setStyleSheet("color: rgba(255,255,255,0.8); font-size: 12px; background: transparent;")
        right.addWidget(self.hero_rate)
        right.addWidget(self.hero_rate_caption)
        hero_row.addLayout(right)
        self.hero.body.addLayout(hero_row)
        self.layout_main.addWidget(self.hero)

        # ---------------- 指标卡
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(14)
        self.card_offices = MetricCard("网点总数", FluentIcon.LIBRARY, "primary_soft")
        self.card_ri = MetricCard("日戳已集", FluentIcon.ACCEPT, "green_soft")
        self.card_jing = MetricCard("景戳已集", FluentIcon.PHOTO, "blue_soft")
        self.card_gallery = MetricCard("戳卡图片", FluentIcon.ALBUM, "amber_soft")
        for card in (self.card_offices, self.card_ri, self.card_jing, self.card_gallery):
            metrics_row.addWidget(card, 1)
        self.layout_main.addLayout(metrics_row)

        # ---------------- 进度 + 省份
        progress_row = QHBoxLayout()
        progress_row.setSpacing(14)
        self.overall_card = SurfaceCard()
        self.overall_card.body.addWidget(card_title("总体进度"))
        ring_row = QHBoxLayout()
        ring_row.setSpacing(18)
        self.ring = ProgressRing(0, 148, "综合完成")
        ring_row.addWidget(self.ring, alignment=Qt.AlignmentFlag.AlignVCenter)
        breakdown = QVBoxLayout()
        breakdown.setSpacing(8)
        self.breakdown_labels = {}
        for key, text, color in (("completed", "已完成（日戳+景戳）", "green"),
                                 ("partial", "部分完成", "amber"),
                                 ("not_completed", "尚未开始", "muted")):
            row = QHBoxLayout()
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {self._pal(color)}; font-size: 12px; background: transparent;")
            name = BodyLabel(text)
            value = StrongBodyLabel("—")
            row.addWidget(dot)
            row.addWidget(name, 1)
            row.addWidget(value)
            breakdown.addLayout(row)
            self.breakdown_labels[key] = (dot, value)
        breakdown.addStretch(1)
        self.schedule_caption = CaptionLabel("营业日程：—")
        breakdown.addWidget(self.schedule_caption)
        self.favorite_caption = CaptionLabel("想去清单：—")
        breakdown.addWidget(self.favorite_caption)
        ring_row.addLayout(breakdown, 1)
        self.overall_card.body.addLayout(ring_row)
        schedule_row = QHBoxLayout()
        self.schedule_bar = MiniBar(0)
        schedule_row.addWidget(self.schedule_bar, 1)
        self.overall_card.body.addLayout(schedule_row)
        progress_row.addWidget(self.overall_card, 5)

        self.province_card = SurfaceCard()
        head = QHBoxLayout()
        head.addWidget(card_title("省份进度"))
        head.addStretch(1)
        link = PushButton("查看统计")
        link.clicked.connect(lambda: ctx.navigate("stats"))
        head.addWidget(link)
        self.province_card.body.addLayout(head)
        self.province_rows_layout = QVBoxLayout()
        self.province_rows_layout.setSpacing(10)
        self.province_card.body.addLayout(self.province_rows_layout)
        self.province_card.body.addStretch(1)
        progress_row.addWidget(self.province_card, 6)
        self.layout_main.addLayout(progress_row)

        # ---------------- 成就 + 动态
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(14)
        self.ach_card = SurfaceCard()
        ach_head = QHBoxLayout()
        ach_head.addWidget(card_title("成就徽章"))
        ach_head.addStretch(1)
        all_btn = PushButton("成就中心")
        all_btn.clicked.connect(lambda: ctx.navigate("achievements"))
        ach_head.addWidget(all_btn)
        self.ach_card.body.addLayout(ach_head)
        self.ach_level = StrongBodyLabel("—")
        self.ach_card.body.addWidget(self.ach_level)
        self.ach_level_bar = MiniBar(0)
        self.ach_card.body.addWidget(self.ach_level_bar)
        self.ach_sub = CaptionLabel("")
        self.ach_card.body.addWidget(self.ach_sub)
        self.ach_flow_container = QWidget()
        self.ach_flow = FlowLayout(self.ach_flow_container, needAni=False)
        self.ach_flow.setContentsMargins(0, 4, 0, 0)
        self.ach_flow.setHorizontalSpacing(10)
        self.ach_flow.setVerticalSpacing(10)
        self.ach_card.body.addWidget(self.ach_flow_container)
        bottom_row.addWidget(self.ach_card, 6)

        self.activity_card = SurfaceCard()
        head2 = QHBoxLayout()
        head2.addWidget(card_title("最近动态"))
        head2.addStretch(1)
        self.activity_card.body.addLayout(head2)
        self.activity_layout = QVBoxLayout()
        self.activity_layout.setSpacing(8)
        self.activity_card.body.addLayout(self.activity_layout)
        self.activity_card.body.addStretch(1)
        bottom_row.addWidget(self.activity_card, 5)
        self.layout_main.addLayout(bottom_row)
        self.layout_main.addStretch(1)

        self.ctx.data_changed.connect(self.refresh)

    def _pal(self, key: str) -> str:
        from . import theme
        return theme.palette().get(key, "#888888")

    def refresh(self) -> None:
        conn = self.ctx.connect()
        try:
            stats = repo.dashboard_stats(conn)
            last_auto = get_meta(conn, "auto_update_last")
            last_job = get_meta(conn, "last_auto_note")
        finally:
            conn.close()
        counts = stats["counts"]
        pm = stats["postmark"]
        comp = stats["completion"]
        schedule_info = stats["schedule"]
        self.welcome_label.setText(f"{_greeting()} · {self.ctx.device_name()} · 把走过的邮局，盖成一本看得见的集邮册")

        total_collected = pm["ri_done"] + pm["jing_done"]
        self.hero_rate.setText(f"{comp['rate']:.0f}%")
        schedule = schedule_status(self.ctx.settings, last_auto)
        if schedule["enabled"]:
            self.hero_sub.setText(f"月度自动更新：{schedule['next_run'].replace('T', ' ')}")
        else:
            self.hero_sub.setText("提示：在「官网数据更新」里可设置每月自动同步全国网点")

        self.card_offices.set_value(f"{counts['offices']:,}", f"覆盖 {len(stats['provinces'])} 个省级行政区")
        self.card_ri.set_value(f"{pm['ri_done']:,}", f"待收集 {pm['ri_todo']:,} 个网点")
        self.card_jing.set_value(f"{pm['jing_done']:,}", f"本局无景戳 {pm['jing_none']:,} 个")
        self.card_gallery.set_value(f"{counts['images']:,}", f"共收集邮戳 {total_collected:,} 枚")
        for card in (self.card_offices, self.card_ri, self.card_jing, self.card_gallery):
            card.refresh_theme()

        self.ring.set_value(comp["rate"], "综合完成")
        for key, (dot, value) in self.breakdown_labels.items():
            value.setText(f"{comp[key]:,}")
        schedule_rate = (schedule_info["with_days"] / schedule_info["total"] * 100) if schedule_info["total"] else 0
        self.schedule_caption.setText(f"营业日程：{schedule_info['with_days']:,} / {schedule_info['total']:,}（{schedule_rate:.0f}%）")
        self.favorite_caption.setText(f"想去清单：{stats['favorites']:,} 个网点收藏待跑")
        self.schedule_bar.set_value(schedule_info["with_days"] / schedule_info["total"] if schedule_info["total"] else 0)

        # 省份进度前 6
        while self.province_rows_layout.count():
            item = self.province_rows_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        provinces = stats["provinces"][:6]
        if not provinces:
            self.province_rows_layout.addWidget(CaptionLabel("暂无省份数据，请先通过「官网数据更新」导入网点。"))
        for entry in provinces:
            row_widget = QWidget()
            row_widget.setStyleSheet("background: transparent;")
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            name = BodyLabel(entry["province"])
            name.setFixedWidth(96)
            caption = CaptionLabel(f"{entry['completed']}/{entry['total']}")
            caption.setFixedWidth(70)
            bar = MiniBar(entry["rate"] / 100.0, "primary")
            rate = CaptionLabel(f"{entry['rate']:.0f}%")
            rate.setFixedWidth(40)
            rate.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(name)
            row.addWidget(caption)
            row.addWidget(bar, 1)
            row.addWidget(rate)
            self.province_rows_layout.addWidget(row_widget)

        # 成就
        while self.ach_flow.count():
            item = self.ach_flow.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        summary = stats.get("achievement_summary") or {}
        achievements = stats["achievements"]
        unlocked_count = sum(1 for a in achievements if a["unlocked"])
        level = summary.get("level") or {}
        self.ach_level.setText(
            f"Lv.{level.get('level', 1)} {level.get('title', '初来乍到')} · {summary.get('points', 0)} 积分"
        )
        self.ach_level_bar.set_value(level.get("progress", 0))
        self.ach_sub.setText(
            f"已解锁 {unlocked_count} / {len(achievements)} 项（{summary.get('completion', 0):.1f}%）· 继续出发，点亮更多邮局"
        )
        from . import theme
        pal = theme.palette()
        unlocked_items = [a for a in achievements if a["unlocked"]][:4]
        upcoming = summary.get("upcoming") or []
        highlight = unlocked_items + [a for a in upcoming if a["key"] not in {u["key"] for u in unlocked_items}][:4]
        tier_tones = {1: "surface_alt", 2: "blue_soft", 3: "amber_soft", 4: "accent_soft", 5: "red_soft"}
        for ach in highlight[:8]:
            unlocked = ach["unlocked"] if "unlocked" in ach else False
            tone = tier_tones.get(ach.get("tier", 1), "primary_soft") if unlocked else "surface_alt"
            badge = SurfaceCard(radius=12, padding=10, tone=tone)
            badge.setFixedWidth(188)
            badge.body.setSpacing(2)
            title = StrongBodyLabel(f"{ach.get('icon', '★')} {ach['title']}")
            if not unlocked:
                title.setStyleSheet(f"color: {pal['subtext']};")
            badge.body.addWidget(title)
            tier_text = f"{ach.get('tier_label', '铜')} · {ach.get('points', 10)}分 · {'已达成' if unlocked else '进行中'}"
            badge.body.addWidget(CaptionLabel(tier_text))
            desc = CaptionLabel(ach["desc"])
            desc.setWordWrap(True)
            badge.body.addWidget(desc)
            unit = ach.get("unit", "")
            progress = CaptionLabel(f"{ach['current']} / {ach['target']}{unit}")
            badge.body.addWidget(progress)
            self.ach_flow.addWidget(badge)

        # 最近动态
        while self.activity_layout.count():
            item = self.activity_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        logs = stats["logs"]
        if not logs:
            self.activity_layout.addWidget(CaptionLabel("还没有动态，去更新官网数据或同步一次吧。"))
        for entry in logs[:8]:
            row_widget = QWidget()
            row_widget.setStyleSheet("background: transparent;")
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            kind = entry.get("Kind") or "log"
            kind_text, kind_color = KIND_LABEL.get(kind, (kind, "primary"))
            pill = PillLabel(kind_text, kind_color)
            pill.setFixedWidth(64)
            text = BodyLabel(entry.get("Summary") or "")
            text.setWordWrap(True)
            time_label = CaptionLabel(format_ago(entry.get("Ts") or ""))
            time_label.setFixedWidth(56)
            time_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(pill)
            row.addWidget(text, 1)
            row.addWidget(time_label)
            self.activity_layout.addWidget(row_widget)

    def on_theme_changed(self) -> None:
        self.refresh()