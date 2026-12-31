"""成就中心：等级总览、分类/档位/状态筛选、成就墙与“差一点解锁”推荐。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, ComboBox, FlowLayout, StrongBodyLabel)

from .. import achievements as engine
from .. import repo
from ..context import AppContext
from . import theme
from .widgets import (HBarChart, MiniBar, PageHeader, PillLabel, ProgressRing, SurfaceCard,
                      card_title, clear_layout, safe_connect)

TIER_TONE = {1: "surface_alt", 2: "blue_soft", 3: "amber_soft", 4: "accent_soft", 5: "red_soft"}
TIER_PILL = {1: "amber", 2: "blue", 3: "amber", 4: "primary", 5: "red"}


class AchievementsPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("AchievementsPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)
        root.addWidget(PageHeader(
            "成就中心",
            "七大类 · 五档位 · 积分等级体系：从第一枚邮戳到走遍神州，每一步成长都看得见",
        ))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background: transparent; border: none;} QScrollArea > QWidget > QWidget{background: transparent;}")
        root.addWidget(scroll, 1)
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        self.body = QVBoxLayout(content)
        self.body.setContentsMargins(0, 0, 6, 8)
        self.body.setSpacing(14)
        scroll.setWidget(content)

        # ---------------- 等级总览
        top_row = QHBoxLayout()
        top_row.setSpacing(14)
        self.level_card = SurfaceCard()
        level_head = QVBoxLayout()
        level_head.setSpacing(4)
        level_head.addWidget(card_title("集邮等级"))
        self.level_title = StrongBodyLabel("—")
        self.level_title.setStyleSheet("font-size: 26px; font-weight: 700;")
        self.level_points = CaptionLabel("")
        level_head.addWidget(self.level_title)
        level_head.addWidget(self.level_points)
        self.level_bar = MiniBar(0)
        level_head.addWidget(self.level_bar)
        self.level_next = CaptionLabel("")
        level_head.addWidget(self.level_next)
        self.level_row = QHBoxLayout()
        self.level_row.addLayout(level_head, 1)
        self.level_ring = ProgressRing(0, 132, "总完成率")
        self.level_row.addWidget(self.level_ring, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.level_card.body.addLayout(self.level_row)
        top_row.addWidget(self.level_card, 5)

        self.tier_card = SurfaceCard()
        self.tier_card.body.addWidget(card_title("档位分布（已解锁 / 总数）"))
        self.tier_bars = HBarChart(color_key="primary", label_width=74)
        self.tier_card.body.addWidget(self.tier_bars)
        top_row.addWidget(self.tier_card, 4)

        self.upcoming_card = SurfaceCard()
        self.upcoming_card.body.addWidget(card_title("差一点就能解锁"))
        self.upcoming_layout = QVBoxLayout()
        self.upcoming_layout.setSpacing(10)
        self.upcoming_card.body.addLayout(self.upcoming_layout)
        self.upcoming_card.body.addStretch(1)
        top_row.addWidget(self.upcoming_card, 5)
        self.body.addLayout(top_row)

        # ---------------- 分类进度
        self.category_card = SurfaceCard()
        cat_head = QHBoxLayout()
        cat_head.addWidget(card_title("分类进度"))
        cat_head.addStretch(1)
        self.category_caption = CaptionLabel("")
        cat_head.addWidget(self.category_caption)
        self.category_card.body.addLayout(cat_head)
        self.category_grid = QGridLayout()
        self.category_grid.setHorizontalSpacing(24)
        self.category_grid.setVerticalSpacing(10)
        self.category_grid.setColumnStretch(0, 1)
        self.category_grid.setColumnStretch(1, 1)
        self.category_card.body.addLayout(self.category_grid)
        self.body.addWidget(self.category_card)

        # ---------------- 筛选
        filter_card = SurfaceCard(padding=12)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)
        filter_label = StrongBodyLabel("筛选")
        filter_label.setFixedWidth(42)
        filter_row.addWidget(filter_label)
        self.category_combo = ComboBox()
        self.category_combo.addItems(["全部分类"] + [label for _, label, _ in engine.CATEGORIES])
        self.category_combo.setFixedWidth(148)
        self.category_combo.currentIndexChanged.connect(lambda _: self._render_wall())
        filter_row.addWidget(self.category_combo)
        self.status_combo = ComboBox()
        self.status_combo.addItems(["全部状态", "已解锁", "未解锁"])
        self.status_combo.setFixedWidth(124)
        self.status_combo.currentIndexChanged.connect(lambda _: self._render_wall())
        filter_row.addWidget(self.status_combo)
        self.tier_combo = ComboBox()
        self.tier_combo.addItems(["全部档位"] + [f"{engine.TIER_LABELS[t]} · {engine.TIER_POINTS[t]}积分" for t in (1, 2, 3, 4, 5)])
        self.tier_combo.setFixedWidth(166)
        self.tier_combo.currentIndexChanged.connect(lambda _: self._render_wall())
        filter_row.addWidget(self.tier_combo)
        filter_row.addStretch(1)
        self.wall_caption = CaptionLabel("")
        self.wall_caption.setFixedWidth(110)
        self.wall_caption.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        filter_row.addWidget(self.wall_caption)
        filter_card.body.addLayout(filter_row)
        self.body.addWidget(filter_card)

        # ---------------- 成就墙
        self.wall_container = QWidget()
        self.wall_container.setStyleSheet("background: transparent;")
        self.wall_flow = FlowLayout(self.wall_container, needAni=False)
        self.wall_flow.setContentsMargins(0, 0, 0, 0)
        self.wall_flow.setHorizontalSpacing(12)
        self.wall_flow.setVerticalSpacing(14)
        self.body.addWidget(self.wall_container)
        self.wall_empty = CaptionLabel("没有符合筛选条件的成就，试试放宽筛选条件。")
        self.wall_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wall_empty.setMinimumHeight(72)
        self.wall_empty.setVisible(False)
        self.body.addWidget(self.wall_empty)

        self._summary: dict = {"items": []}
        safe_connect(self.ctx.data_changed, self._on_data_changed, "成就中心")
        QTimer.singleShot(0, self._on_data_changed)

    def _on_data_changed(self):
        """只在成就页可见时重算；隐藏时保持惰性，导航进入时会刷新。"""
        if self.isVisible():
            self.refresh()

    def _clear_layout(self, layout):
        # FlowLayout.takeAt 直接返回 QWidget，必须用兼容两种返回类型的清理函数
        clear_layout(layout)

    def refresh(self):
        conn = self.ctx.connect()
        try:
            summary = repo.achievement_summary(conn)
        finally:
            conn.close()
        self._summary = summary
        lv = summary["level"]
        self.level_title.setText(f"Lv.{lv['level']} · {lv['title']}")
        self.level_points.setText(
            f"{summary['points']} / {summary['max_points']} 积分 · 已解锁 {summary['unlocked']} / {summary['total']} 项成就"
            f"（{summary['completion']:.1f}%）"
        )
        self.level_bar.set_value(lv["progress"])
        if lv["level"] >= len(engine.LEVELS):
            self.level_next.setText("已达到最高等级，继续收集点亮更多成就吧")
        else:
            self.level_next.setText(
                f"距离「{lv['next_title']}」还需 {max(0, lv['next_points'] - summary['points'])} 积分"
            )
        self.level_ring.set_value(summary["completion"], "成就达成")
        self.tier_bars.set_data([
            {"label": t["label"], "value": t["unlocked"],
             "text": f"{t['unlocked']} / {t['total']}"}
            for t in summary["tiers"]
        ])

        self._clear_layout(self.upcoming_layout)
        if not summary["upcoming"]:
            empty = CaptionLabel("全部成就已解锁，太厉害了！")
            self.upcoming_layout.addWidget(empty)
        for item in summary["upcoming"][:5]:
            row = QVBoxLayout()
            row.setSpacing(4)
            line = QHBoxLayout()
            line.setSpacing(6)
            title = BodyLabel(f"{item['icon']} {item['title']}")
            title.setWordWrap(False)
            line.addWidget(title, 1)
            line.addWidget(CaptionLabel(f"{item['tier_label']} · {self._fmt_value(item)}"))
            row.addLayout(line)
            desc = CaptionLabel(item["desc"])
            desc.setWordWrap(True)
            row.addWidget(desc)
            bar = MiniBar(item["progress"], "primary")
            row.addWidget(bar)
            self.upcoming_layout.addLayout(row)

        self._clear_layout(self.category_grid)
        categories = summary["categories"]
        for idx, cat in enumerate(categories):
            col = idx % 2
            row = idx // 2
            box = QWidget()
            box.setStyleSheet("background: transparent;")
            layout = QVBoxLayout(box)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(4)
            top = QHBoxLayout()
            top.addWidget(StrongBodyLabel(f"{cat['icon']} {cat['label']}"), 1)
            top.addWidget(CaptionLabel(f"{cat['unlocked']}/{cat['total']} · {cat['points']} 分"))
            layout.addLayout(top)
            bar = MiniBar(cat["unlocked"] / cat["total"] if cat["total"] else 0, "primary")
            layout.addWidget(bar)
            self.category_grid.addWidget(box, row, col)
        self.category_caption.setText(f"共 {summary['total']} 项成就 · 满分 {summary['max_points']} 积分")
        self._render_wall()

    def _fmt_value(self, item: dict) -> str:
        cur = item["current"]
        if isinstance(cur, float) and cur.is_integer():
            cur = int(cur)
        return f"{cur} / {item['target']}{item['unit']}"

    def _render_wall(self):
        self._clear_layout(self.wall_flow)
        items = self._summary.get("items", [])
        cat_index = self.category_combo.currentIndex()
        cat_key = None if cat_index <= 0 else engine.CATEGORIES[cat_index - 1][0]
        status = self.status_combo.currentIndex()
        tier = self.tier_combo.currentIndex()  # 0 = all, 1..5
        pal = theme.palette()
        shown = 0
        for item in items:
            if cat_key and item["category"] != cat_key:
                continue
            if status == 1 and not item["unlocked"]:
                continue
            if status == 2 and item["unlocked"]:
                continue
            if tier > 0 and item["tier"] != tier:
                continue
            shown += 1
            unlocked = item["unlocked"]
            tone = TIER_TONE[item["tier"]] if unlocked else "surface_alt"
            card = SurfaceCard(radius=14, padding=14, tone=tone)
            card.setFixedSize(268, 190)
            card.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            card.body.setSpacing(7)
            head = QHBoxLayout()
            head.setSpacing(9)
            icon = StrongBodyLabel(item["icon"])
            icon.setStyleSheet("font-size: 22px;")
            icon.setFixedWidth(30)
            icon.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            head.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
            title_col = QVBoxLayout()
            title_col.setSpacing(1)
            title = StrongBodyLabel(item["title"])
            title.setWordWrap(False)
            title.setToolTip(item["title"])
            if not unlocked:
                title.setStyleSheet(f"color: {pal['subtext']};")
            title_col.addWidget(title)
            sub = CaptionLabel(f"{item['category_label']} · {item['tier_label']} · {item['points']}积分")
            sub.setWordWrap(False)
            title_col.addWidget(sub)
            head.addLayout(title_col, 1)
            if unlocked:
                pill = PillLabel("已解锁", "green")
                head.addWidget(pill, alignment=Qt.AlignmentFlag.AlignTop)
            card.body.addLayout(head)
            desc = CaptionLabel(item["desc"])
            desc.setWordWrap(True)
            desc.setFixedHeight(38)
            desc.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            desc.setToolTip(item["desc"])
            card.body.addWidget(desc)
            card.body.addStretch(1)
            if item["secret"] and not unlocked:
                hidden = CaptionLabel("隐藏成就 · 达成后揭晓")
                hidden.setStyleSheet(f"color: {pal['muted']};")
                card.body.addWidget(hidden)
                card.body.addWidget(MiniBar(0, "blue"))
                tail = CaptionLabel("达成后揭晓条件")
                card.body.addWidget(tail)
            else:
                bar = MiniBar(item["progress"], "primary" if unlocked else "blue")
                card.body.addWidget(bar)
                tail = CaptionLabel(self._fmt_value(item) + (" · 已达成" if unlocked else ""))
                tail.setWordWrap(False)
                card.body.addWidget(tail)
            self.wall_flow.addWidget(card)
        self.wall_caption.setText(f"显示 {shown} / {len(items)} 项")
        self.wall_empty.setVisible(shown == 0)

    def on_theme_changed(self):
        self.refresh()