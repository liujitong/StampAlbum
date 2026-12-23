"""邮戳地图：高德免 Key 瓦片底图（GCJ-02），自绘瓦片地图 + 聚合标记 + 侧栏信息。"""
from __future__ import annotations

import math

from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, Qt, QThread, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QScrollArea,
                               QSizePolicy, QSplitter, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, FluentIcon, PrimaryPushButton,
                            PushButton, SearchLineEdit, StrongBodyLabel, TransparentToolButton)

from .. import geo, repo
from ..context import AppContext
from ..db import connect as db_connect
from . import theme, widgets
from .widgets import PageHeader, PillLabel, SurfaceCard, card_title, precision_label


class _TileSignals(QObject):
    loaded = Signal(int, int, int, str, bytes)


class _TileTask(QRunnable):
    def __init__(self, z: int, x: int, y: int, style: str, signals: _TileSignals):
        super().__init__()
        self.z, self.x, self.y, self.style, self.signals = z, x, y, style, signals

    def run(self):
        data = geo.fetch_tile(self.z, self.x, self.y, self.style)
        if data:
            try:
                self.signals.loaded.emit(self.z, self.x, self.y, self.style, data)
            except RuntimeError:
                pass


class TileMapWidget(QWidget):
    markerSelected = Signal(int)
    mapRightClicked = Signal(float, float)
    zoomChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 380)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.center_lng, self.center_lat = 105.0, 35.0
        self.zoom = 4
        self.style = "vector"
        self.markers: list[dict] = []
        self.selected_id: int | None = None
        self._tiles: dict[tuple, QPixmap] = {}
        self._pending: set[tuple] = set()
        self._failed: set[tuple] = set()
        self._draw_items: list[tuple] = []
        self._dragging = False
        self._drag_start = QPointF()
        self._drag_moved = False
        self._drag_center = (105.0, 35.0)
        self._signals = _TileSignals(self)
        self._signals.loaded.connect(self._on_tile_loaded)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(6)
        self._hint = "暂无坐标点\n点击上方「全部定位」按省市区县中心点一键生成"

    # ------------------------------------------------------------ 数据与视图
    def set_markers(self, markers: list[dict]) -> None:
        self.markers = markers
        if self.selected_id is not None and all(m["id"] != self.selected_id for m in markers):
            self.selected_id = None
        self.update()

    def set_selected(self, office_id: int | None) -> None:
        self.selected_id = office_id
        self.update()

    def set_style(self, style: str) -> None:
        self.style = style if style in geo.TILE_HOSTS else "vector"
        self._failed.clear()
        self.update()

    def set_view(self, lng: float, lat: float, zoom: int | None = None) -> None:
        self.center_lng = max(-180.0, min(180.0, float(lng)))
        self.center_lat = max(-80.0, min(80.0, float(lat)))
        if zoom is not None:
            self.zoom = max(geo.MIN_ZOOM, min(geo.MAX_ZOOM, int(zoom)))
        self.update()

    def zoom_by(self, delta: int) -> None:
        self.zoom = max(geo.MIN_ZOOM, min(geo.MAX_ZOOM, self.zoom + delta))
        self.zoomChanged.emit(self.zoom)
        self.update()

    def fit_markers(self) -> None:
        if not self.markers:
            self.set_view(105.0, 35.0, 4)
            return
        lngs = [m["lng"] for m in self.markers]
        lats = [m["lat"] for m in self.markers]
        if len(self.markers) == 1 or (max(lngs) - min(lngs) < 0.01 and max(lats) - min(lats) < 0.01):
            self.set_view(lngs[0], lats[0], 13)
            return
        center_lng = (min(lngs) + max(lngs)) / 2
        center_lat = (min(lats) + max(lats)) / 2
        width = max(self.width(), 400)
        height = max(self.height(), 300)
        span_lng = max(max(lngs) - min(lngs), 0.02) * 1.25
        span_lat = max(max(lats) - min(lats), 0.02) * 1.45
        best = geo.MIN_ZOOM
        for zoom in range(geo.MAX_ZOOM, geo.MIN_ZOOM - 1, -1):
            x1, y1 = geo.lnglat_to_world(center_lng - span_lng / 2, center_lat + span_lat / 2, zoom)
            x2, y2 = geo.lnglat_to_world(center_lng + span_lng / 2, center_lat - span_lat / 2, zoom)
            if (x2 - x1) <= width - 60 and (y2 - y1) <= height - 60:
                best = zoom
                break
        self.set_view(center_lng, center_lat, best)

    # ------------------------------------------------------------ 坐标换算
    def _screen_of(self, lng: float, lat: float) -> tuple[float, float]:
        cx, cy = geo.lnglat_to_world(self.center_lng, self.center_lat, self.zoom)
        wx, wy = geo.lnglat_to_world(lng, lat, self.zoom)
        return wx - cx + self.width() / 2, wy - cy + self.height() / 2

    def _lnglat_of(self, sx: float, sy: float) -> tuple[float, float]:
        cx, cy = geo.lnglat_to_world(self.center_lng, self.center_lat, self.zoom)
        return geo.world_to_lnglat(cx + sx - self.width() / 2, cy + sy - self.height() / 2, self.zoom)

    # ------------------------------------------------------------ 瓦片
    def _on_tile_loaded(self, z: int, x: int, y: int, style: str, data: bytes) -> None:
        key = (z, x, y, style)
        self._pending.discard(key)
        pixmap = QPixmap()
        if pixmap.loadFromData(data):
            if len(self._tiles) > 500:
                self._tiles.clear()
            self._tiles[key] = pixmap
        else:
            self._failed.add(key)
        self.update()

    def _tile_pixmap(self, z: int, x: int, y: int) -> QPixmap | None:
        key = (z, x, y, self.style)
        cached = self._tiles.get(key)
        if cached is not None:
            return cached
        if key in self._failed or key in self._pending:
            return None
        try:
            path = geo.tile_cache_path(z, x, y, self.style)
            if path.exists() and path.stat().st_size > 0:
                pixmap = QPixmap(str(path))
                if not pixmap.isNull():
                    self._tiles[key] = pixmap
                    return pixmap
        except OSError:
            pass
        if self._pool.activeThreadCount() < 8 and len(self._pending) < 24:
            self._pending.add(key)
            self._pool.start(_TileTask(z, x, y, self.style, self._signals))
        return None

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        pal = theme.palette()
        painter.fillRect(self.rect(), QColor(pal["map_bg"]))
        width, height = self.width(), self.height()
        cx, cy = geo.lnglat_to_world(self.center_lng, self.center_lat, self.zoom)
        origin_x = width / 2 - cx
        origin_y = height / 2 - cy
        tiles = geo.tiles_for_view(self.center_lng, self.center_lat, self.zoom, width, height)
        for tx, ty in tiles:
            x = tx * geo.TILE_SIZE + origin_x
            y = ty * geo.TILE_SIZE + origin_y
            pixmap = self._tile_pixmap(self.zoom, tx, ty)
            if pixmap is not None and not pixmap.isNull():
                painter.drawPixmap(int(round(x)), int(round(y)), geo.TILE_SIZE, geo.TILE_SIZE, pixmap)
            else:
                painter.fillRect(QRectF(x, y, geo.TILE_SIZE, geo.TILE_SIZE), QColor(pal["surface_alt"]))
                painter.setPen(QPen(QColor(pal["border"]), 1))
                painter.drawRect(QRectF(x, y, geo.TILE_SIZE, geo.TILE_SIZE))

        # 聚类与绘制
        cell = 54.0
        buckets: dict[tuple, list[dict]] = {}
        selected_marker = None
        for marker in self.markers:
            sx, sy = self._screen_of(marker["lng"], marker["lat"])
            if not (-60 < sx < width + 60 and -60 < sy < height + 60):
                continue
            if self.selected_id is not None and marker["id"] == self.selected_id:
                selected_marker = (marker, sx, sy)
                continue
            key = (int(sx // cell), int(sy // cell))
            buckets.setdefault(key, []).append((marker, sx, sy))  # type: ignore[arg-type]
        self._draw_items = []
        text_color = QColor(pal["text"])
        for bucket in buckets.values():
            if len(bucket) == 1:
                marker, sx, sy = bucket[0]
                self._draw_marker(painter, marker, sx, sy, selected=False)
                self._draw_items.append(("marker", marker, sx, sy, 15))
            else:
                avg_x = sum(item[1] for item in bucket) / len(bucket)
                avg_y = sum(item[2] for item in bucket) / len(bucket)
                radius = 17 if len(bucket) < 50 else 21
                painter.setPen(QPen(QColor(255, 255, 255, 235), 2.5))
                painter.setBrush(QColor(pal["primary"]))
                painter.drawEllipse(QPointF(avg_x, avg_y), radius, radius)
                painter.setPen(QColor("#FFFFFF"))
                font = QFont(self.font())
                font.setPixelSize(12)
                font.setBold(True)
                painter.setFont(font)
                painter.drawText(QRectF(avg_x - radius, avg_y - radius, radius * 2, radius * 2),
                                 Qt.AlignmentFlag.AlignCenter, str(len(bucket)))
                self._draw_items.append(("cluster", bucket, avg_x, avg_y, radius + 3))

        if selected_marker is not None:
            marker, sx, sy = selected_marker
            halo = QColor(pal["primary"])
            halo.setAlpha(50)
            painter.setBrush(halo)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sx, sy), 22, 22)
            self._draw_marker(painter, marker, sx, sy, selected=True)
            self._draw_items.append(("marker", marker, sx, sy, 18))
            # 名称气泡
            font = QFont(self.font())
            font.setPixelSize(12)
            font.setBold(True)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            label = marker["name"]
            text_width = metrics.horizontalAdvance(label) + 16
            box = QRectF(sx - text_width / 2, sy - 48, text_width, 24)
            painter.setPen(QPen(QColor(pal["border"]), 1))
            painter.setBrush(QColor(pal["surface"]))
            painter.drawRoundedRect(box, 8, 8)
            painter.setPen(text_color)
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label)

        if not self.markers:
            painter.setPen(QColor(pal["subtext"]))
            font = QFont(self.font())
            font.setPixelSize(14)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._hint)

        # 版权与缩放
        font = QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(QColor(pal["subtext"]))
        attr = "底图 © 高德地图 · GCJ-02 · 仅用于个人集邮记录"
        metrics = painter.fontMetrics()
        painter.drawText(width - metrics.horizontalAdvance(attr) - 10, height - 8, attr)
        painter.end()

    def _draw_marker(self, painter: QPainter, marker: dict, sx: float, sy: float, selected: bool) -> None:
        pal = theme.palette()
        color_key = {"done": "marker_done", "partial": "marker_partial"}.get(marker.get("kind"), "marker_todo")
        color = QColor(pal[color_key])
        radius = 13 if selected else 9
        if marker.get("favorite"):
            painter.setPen(QPen(QColor(pal["marker_fav"]), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(sx, sy), radius + 4, radius + 4)
        painter.setPen(QPen(QColor("#FFFFFF"), 2.2))
        painter.setBrush(color)
        if marker.get("precision") in ("city", "province"):
            painter.setBrush(QColor(color.red(), color.green(), color.blue(), 205))
        painter.drawEllipse(QPointF(sx, sy), radius, radius)
        painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setBold(True)
        painter.setFont(font)
        glyph = {"done": "✓", "partial": "◐"}.get(marker.get("kind"), "○")
        painter.drawText(QRectF(sx - radius, sy - radius, radius * 2, radius * 2), Qt.AlignmentFlag.AlignCenter, glyph)

    # ------------------------------------------------------------ 交互
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_start = event.position()
            self._drag_moved = False
            self._drag_center = (self.center_lng, self.center_lat)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._dragging:
            pos = event.position()
            dx = pos.x() - self._drag_start.x()
            dy = pos.y() - self._drag_start.y()
            if abs(dx) + abs(dy) > 4:
                self._drag_moved = True
            cx, cy = geo.lnglat_to_world(*self._drag_center, self.zoom)
            lng, lat = geo.world_to_lnglat(cx - dx, cy - dy, self.zoom)
            self.center_lng = max(-180.0, min(180.0, lng))
            self.center_lat = max(-80.0, min(80.0, lat))
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            if not self._drag_moved:
                pos = event.position()
                self._hit_test(pos.x(), pos.y())
        elif event.button() == Qt.MouseButton.RightButton:
            pos = event.position()
            lng, lat = self._lnglat_of(pos.x(), pos.y())
            self.mapRightClicked.emit(lng, lat)
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            lng, lat = self._lnglat_of(pos.x(), pos.y())
            self.center_lng, self.center_lat = lng, lat
            self.zoom = min(geo.MAX_ZOOM, self.zoom + 1)
            self.zoomChanged.emit(self.zoom)
            self.update()

    def wheelEvent(self, event):  # noqa: N802
        delta = event.angleDelta().y()
        if delta == 0:
            return
        steps = 1 if delta > 0 else -1
        new_zoom = max(geo.MIN_ZOOM, min(geo.MAX_ZOOM, self.zoom + steps))
        if new_zoom == self.zoom:
            return
        pos = event.position()
        lng, lat = self._lnglat_of(pos.x(), pos.y())
        self.zoom = new_zoom
        cx, cy = geo.lnglat_to_world(lng, lat, self.zoom)
        lng_new, lat_new = geo.world_to_lnglat(cx - (pos.x() - self.width() / 2),
                                               cy - (pos.y() - self.height() / 2), self.zoom)
        self.center_lng = max(-180.0, min(180.0, lng_new))
        self.center_lat = max(-80.0, min(80.0, lat_new))
        self.zoomChanged.emit(self.zoom)
        self.update()

    def _hit_test(self, sx: float, sy: float) -> None:
        for kind, data, x, y, radius in reversed(self._draw_items):
            if math.hypot(sx - x, sy - y) <= radius:
                if kind == "cluster":
                    markers = data
                    avg_lng = sum(item[0]["lng"] for item in markers) / len(markers)
                    avg_lat = sum(item[0]["lat"] for item in markers) / len(markers)
                    self.set_view(avg_lng, avg_lat, min(geo.MAX_ZOOM, self.zoom + 2))
                else:
                    marker = data
                    self.selected_id = marker["id"]
                    self.markerSelected.emit(marker["id"])
                    self.update()
                return


class GeoWorker(QThread):
    progress = Signal(int, int, str)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, db_path: str, amap_key: str, province: str = "", parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.amap_key = amap_key
        self.province = province
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            result = geo.batch_geocode(
                self.db_path, only_missing=True, province=self.province, amap_key=self.amap_key,
                progress=lambda cur, total, stage: self.progress.emit(cur, total, stage),
                should_stop=lambda: self._stop,
            )
            self.done.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class MapPage(QWidget):
    STATUS_OPTIONS = [("全部状态", ""), ("已集", "done"), ("部分", "partial"), ("未集", "todo"),
                      ("日戳已集", "ri_done"), ("景戳已集", "jing_done")]

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("MapPage")
        self.selected_id: int | None = None
        self._worker: GeoWorker | None = None
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(320)
        self._search_timer.timeout.connect(self.reload_markers)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)
        header = PageHeader("邮戳地图", "高德免 Key 瓦片底图 · GCJ-02 坐标 · 离线按区县中心点近似定位，可选高德 Key 精确校准")
        self.style_combo = ComboBox()
        self.style_combo.addItems([geo.MAP_STYLES["vector"], geo.MAP_STYLES["satellite"]])
        self.style_combo.currentIndexChanged.connect(self._on_style_changed)
        self.locate_combo = ComboBox()
        self.locate_combo.addItems(["离线区县定位", "高德精确校准（需 Key）"])
        self.locate_btn = PrimaryPushButton(FluentIcon.GLOBE, "全部定位")
        self.locate_btn.clicked.connect(self._batch_locate)
        self.fit_btn = PushButton(FluentIcon.FIT_PAGE, "适应全部")
        self.fit_btn.clicked.connect(lambda: self.map_widget.fit_markers())
        header.actions_layout.addWidget(self.style_combo)
        header.actions_layout.addWidget(self.locate_combo)
        header.actions_layout.addWidget(self.fit_btn)
        header.actions_layout.addWidget(self.locate_btn)
        root.addWidget(header)

        # 筛选条
        filter_card = SurfaceCard(padding=10)
        frow = QHBoxLayout()
        frow.setSpacing(8)
        self.search_edit = SearchLineEdit()
        self.search_edit.setPlaceholderText("搜索网点名称 / 地址 / 区县")
        self.search_edit.setMinimumWidth(220)
        self.search_edit.textChanged.connect(lambda _: self._search_timer.start())
        self.province_combo = ComboBox()
        self.city_combo = ComboBox()
        self.status_combo = ComboBox()
        self.status_combo.addItems([x[0] for x in self.STATUS_OPTIONS])
        self.fav_check = CheckBox("只看想去")
        self.reset_btn = TransparentToolButton(FluentIcon.ROTATE)
        self.reset_btn.setToolTip("重置筛选")
        self.reset_btn.clicked.connect(self._reset_filters)
        for widget in (self.search_edit, self.province_combo, self.city_combo, self.status_combo,
                       self.fav_check, self.reset_btn):
            frow.addWidget(widget)
        self.stats_label = CaptionLabel("")
        frow.addStretch(1)
        frow.addWidget(self.stats_label)
        filter_card.body.addLayout(frow)
        root.addWidget(filter_card)

        self.province_combo.currentIndexChanged.connect(self._on_province_changed)
        self.city_combo.currentIndexChanged.connect(self.reload_markers)
        self.status_combo.currentIndexChanged.connect(self.reload_markers)
        self.fav_check.stateChanged.connect(self.reload_markers)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)
        self.map_widget = TileMapWidget()
        self.map_widget.markerSelected.connect(self._on_marker_selected)
        self.map_widget.mapRightClicked.connect(self._on_map_right_click)
        self.map_widget.zoomChanged.connect(self._on_zoom_changed)
        splitter.addWidget(self.map_widget)

        sidebar_scroll = QScrollArea()
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sidebar_scroll.setStyleSheet("QScrollArea{background: transparent; border: none;}")
        sidebar_scroll.setMinimumWidth(320)
        sidebar_scroll.setMaximumWidth(360)
        sidebar = QWidget()
        sidebar.setStyleSheet("background: transparent;")
        self.sidebar_layout = QVBoxLayout(sidebar)
        self.sidebar_layout.setContentsMargins(0, 0, 0, 0)
        self.sidebar_layout.setSpacing(12)
        sidebar_scroll.setWidget(sidebar)
        splitter.addWidget(sidebar_scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        root.addWidget(splitter, 1)

        # 缩放按钮 + 状态浮层
        self.zoom_label = CaptionLabel("缩放 4")
        self.sidebar_layout.addWidget(self._build_selected_empty())
        self.selected_card = SurfaceCard(padding=16)
        self.selected_card.setVisible(False)
        self.sidebar_layout.addWidget(self.selected_card)
        unlocated_card = SurfaceCard(padding=14)
        self.unlocated_title = card_title("未定位网点")
        unlocated_card.body.addWidget(self.unlocated_title)
        self.unlocated_list = QListWidget()
        self.unlocated_list.setMaximumHeight(240)
        self.unlocated_list.itemDoubleClicked.connect(self._locate_list_item)
        unlocated_card.body.addWidget(self.unlocated_list)
        unlocated_card.body.addWidget(CaptionLabel("双击列表项即可离线定位并定位到该网点；在地图上右键可手动标注选中网点。"))
        self.sidebar_layout.addWidget(unlocated_card)
        self.sidebar_layout.addStretch(1)

        self._reload_filters()
        QTimer.singleShot(0, self.reload_markers)

        self.ctx.data_changed.connect(self.reload_markers)

    # ------------------------------------------------------------ 筛选
    def _build_selected_empty(self):
        empty = SurfaceCard(padding=16)
        empty.body.addWidget(card_title("点位详情"))
        hint = CaptionLabel("点击地图上的标记点，查看网点资料与跑戳状态。")
        hint.setWordWrap(True)
        empty.body.addWidget(hint)
        legend = QHBoxLayout()
        for text, color_key in (("已集", "marker_done"), ("部分", "marker_partial"), ("未集", "marker_todo")):
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {theme.palette()[color_key]}; background: transparent;")
            legend.addWidget(dot)
            legend.addWidget(CaptionLabel(text))
        legend.addStretch(1)
        empty.body.addLayout(legend)
        return empty

    def _reload_filters(self):
        conn = self.ctx.connect()
        try:
            provinces = repo.list_provinces(conn)
        finally:
            conn.close()
        self.province_combo.blockSignals(True)
        self.province_combo.clear()
        self.province_combo.addItem("全部省份")
        self.province_combo.addItems(provinces)
        self.province_combo.blockSignals(False)
        self._reload_cities()

    def _reload_cities(self):
        province = self._province()
        conn = self.ctx.connect()
        try:
            cities = repo.list_cities(conn, province)
        finally:
            conn.close()
        self.city_combo.blockSignals(True)
        self.city_combo.clear()
        self.city_combo.addItem("全部城市")
        self.city_combo.addItems(cities)
        self.city_combo.blockSignals(False)

    def _province(self) -> str:
        text = self.province_combo.currentText()
        return "" if text in ("", "全部省份") else text

    def _city(self) -> str:
        text = self.city_combo.currentText()
        return "" if text in ("", "全部城市") else text

    def _status(self) -> str:
        index = self.status_combo.currentIndex()
        return self.STATUS_OPTIONS[index][1] if 0 <= index < len(self.STATUS_OPTIONS) else ""

    def _on_province_changed(self):
        self._reload_cities()
        self.reload_markers()

    def _reset_filters(self):
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self.province_combo.blockSignals(True)
        self.province_combo.setCurrentIndex(0)
        self.province_combo.blockSignals(False)
        self._reload_cities()
        self.status_combo.setCurrentIndex(0)
        self.fav_check.setChecked(False)
        self.reload_markers()

    def _on_style_changed(self, index: int):
        self.map_widget.set_style("satellite" if index == 1 else "vector")
        self.ctx.settings["map_style"] = self.map_widget.style
        self.ctx.save_settings()

    def _on_zoom_changed(self, zoom: int):
        self.zoom_label.setText(f"缩放 {zoom}")

    # ------------------------------------------------------------ 数据加载
    def reload_markers(self):
        conn = self.ctx.connect()
        try:
            rows = repo.list_map_points(conn, self.search_edit.text(), self._province(), self._city(),
                                        status=self._status(), favorite=self.fav_check.isChecked())
            geo_stats = repo.geo_counts(conn)
        finally:
            conn.close()
        markers = []
        for row in rows:
            status, kind = repo.status_text(row["Status_ri"], row["Status_jing"])
            markers.append({
                "id": row["ID"], "lng": row["Longitude"], "lat": row["Latitude"],
                "name": row["Sitename"] or "网点", "kind": kind, "favorite": bool(row["Favorite"]),
                "precision": row["GeoPrecision"], "status_text": status,
            })
        self.map_widget.set_markers(markers)
        self.stats_label.setText(
            f"显示 {len(markers):,} 个点位 · 已定位 {geo_stats['with_coords']:,}/{geo_stats['total']:,} · 未定位 {geo_stats['missing']:,}"
        )
        self._render_selected()
        self._render_unlocated()

    def _render_unlocated(self):
        conn = self.ctx.connect()
        try:
            all_rows = repo.list_offices(
                conn, self.search_edit.text(), self._province(), self._city(), "", 2000, 0,
                self._status(), self.fav_check.isChecked(), "region")
            missing = [r for r in all_rows if r["Latitude"] is None or r["Longitude"] is None]
        finally:
            conn.close()
        self.unlocated_title.setText(f"未定位网点（当前筛选内前 {len(missing)} 个）")
        self.unlocated_list.clear()
        for row in missing:
            item = QListWidgetItem(f"{row['Province'] or ''} {row['County'] or ''} · {row['Sitename'] or ''}")
            item.setData(Qt.ItemDataRole.UserRole, row["ID"])
            self.unlocated_list.addItem(item)

    def _locate_list_item(self, item: QListWidgetItem):
        office_id = item.data(Qt.ItemDataRole.UserRole)
        conn = self.ctx.connect()
        try:
            result = geo.geocode_one(conn, office_id,
                                     amap_key="" if self.locate_combo.currentIndex() == 0 else self.ctx.settings.get("amap_key", ""),
                                     allow_online=self.locate_combo.currentIndex() == 1)
            conn.commit()
            office = repo.get_office(conn, office_id)
        finally:
            conn.close()
        if not result:
            widgets.toast(self, "warning", "无法定位该网点")
            return
        self.ctx.notify_data_changed()
        if office and office["Latitude"] is not None:
            self.selected_id = office_id
            self.map_widget.set_view(office["Longitude"], office["Latitude"], 13)
            self.map_widget.set_selected(office_id)
            self._render_selected()
            widgets.toast(self, "success", f"已定位（{precision_label(office['GeoPrecision'])}）")

    # ------------------------------------------------------------ 选择与详情
    def _on_marker_selected(self, office_id: int):
        self.selected_id = office_id
        self._render_selected()

    def _render_selected(self):
        if self.selected_id is None:
            self.selected_card.setVisible(False)
            return
        conn = self.ctx.connect()
        try:
            office = repo.get_office(conn, self.selected_id)
        finally:
            conn.close()
        if not office:
            self.selected_id = None
            self.selected_card.setVisible(False)
            return
        while self.selected_card.body.count():
            item = self.selected_card.body.takeAt(0)
            width = item.widget()
            if width:
                width.deleteLater()
        self.selected_card.setVisible(True)
        name = StrongBodyLabel(office["Sitename"] or "未命名网点")
        name.setWordWrap(True)
        font = name.font()
        font.setPixelSize(16)
        font.setBold(True)
        name.setFont(font)
        self.selected_card.body.addWidget(name)
        region = " · ".join(x for x in (office["Province"], office["City"], office["County"]) if x)
        self.selected_card.body.addWidget(CaptionLabel(region))
        status, kind = repo.status_text(office["Status_ri"], office["Status_jing"])
        pill_row = QHBoxLayout()
        pill_row.addWidget(PillLabel(status, kind))
        pill_row.addWidget(PillLabel(precision_label(office["GeoPrecision"]), "blue"))
        if office["Favorite"]:
            pill_row.addWidget(PillLabel("想去", "amber"))
        pill_row.addStretch(1)
        self.selected_card.body.addLayout(pill_row)
        addr = BodyLabel(office["Address"] or "暂无地址")
        addr.setWordWrap(True)
        self.selected_card.body.addWidget(addr)
        if office["Latitude"] is not None:
            self.selected_card.body.addWidget(CaptionLabel(
                f"坐标 {office['Longitude']:.5f}, {office['Latitude']:.5f}"))
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        detail_btn = PushButton("查看详情")
        detail_btn.clicked.connect(lambda: self._open_office_detail(self.selected_id))
        amap_btn = PushButton("高德打开")
        amap_btn.clicked.connect(lambda: self._open_amap(office))
        fav_btn = PushButton("取消想去" if office["Favorite"] else "加入想去")
        fav_btn.clicked.connect(self._toggle_favorite)
        btn_row.addWidget(detail_btn)
        btn_row.addWidget(amap_btn)
        btn_row.addWidget(fav_btn)
        self.selected_card.body.addLayout(btn_row)

    def _open_office_detail(self, office_id: int):
        self.ctx.navigate("offices")
        if self.ctx.main_window is not None:
            page = self.ctx.main_window.pages.get("offices")
            if page is not None:
                page.current_id = office_id
                page.refresh()

    def _open_amap(self, office):
        if office["Latitude"] is None or office["Longitude"] is None:
            widgets.toast(self, "warning", "该网点尚未定位")
            return
        QDesktopServices.openUrl(geo.amap_marker_url(office["Longitude"], office["Latitude"],
                                                     f"{office['Sitename'] or ''}（{office['County'] or ''}）"))

    def _toggle_favorite(self):
        if self.selected_id is None:
            return
        conn = self.ctx.connect()
        try:
            state = repo.set_favorite(conn, self.selected_id)
        finally:
            conn.close()
        widgets.toast(self, "success", "已加入想去清单" if state else "已移出想去清单")
        self.ctx.notify_data_changed()

    def _on_map_right_click(self, lng: float, lat: float):
        if self.selected_id is None:
            widgets.toast(self, "info", "先在地图上点选一个网点标记，再右键设置位置")
            return
        if not widgets.confirm(self, "手动标注位置", f"把选中网点标注到该位置吗？\n经度 {lng:.5f}，纬度 {lat:.5f}", "标注", "取消"):
            return
        conn = self.ctx.connect()
        try:
            repo.set_office_geo(conn, self.selected_id, lat, lng, "manual")
        finally:
            conn.close()
        widgets.toast(self, "success", "已手动标注位置")
        self.ctx.notify_data_changed()

    # ------------------------------------------------------------ 定位
    def _batch_locate(self):
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            widgets.toast(self, "info", "正在停止定位…")
            return
        use_amap = self.locate_combo.currentIndex() == 1
        amap_key = self.ctx.settings.get("amap_key", "").strip() if use_amap else ""
        if use_amap and not amap_key:
            widgets.toast(self, "warning", "尚未配置高德 Web 服务 Key", "请到「设置 → 地图」填写，或改用离线区县定位")
            return
        self._worker = GeoWorker(self.ctx.db_path, amap_key, self._province(), self)
        self._worker.progress.connect(self._on_geo_progress)
        self._worker.done.connect(self._on_geo_done)
        self._worker.failed.connect(self._on_geo_failed)
        self.locate_btn.setText("停止定位")
        self.locate_btn.setIcon(FluentIcon.CANCEL)
        self._worker.start()

    def _on_geo_progress(self, current: int, total: int, stage: str):
        self.stats_label.setText(f"{stage}… {current}/{total}")

    def _on_geo_done(self, result: dict):
        self.locate_btn.setText("全部定位")
        self.locate_btn.setIcon(FluentIcon.GLOBE)
        self.ctx.log("edit", f"批量定位完成：更新 {result.get('updated', 0)}，失败 {result.get('failed', 0)}")
        widgets.toast(self, "success", "定位完成",
                      f"更新 {result.get('updated', 0)} 个网点（{'高德精确' if result.get('mode') == 'amap' else '离线区县近似'}）")
        self.ctx.notify_data_changed()

    def _on_geo_failed(self, message: str):
        self.locate_btn.setText("全部定位")
        self.locate_btn.setIcon(FluentIcon.GLOBE)
        widgets.toast(self, "error", "定位失败", message)

    def focus_office(self, office_id: int):
        conn = self.ctx.connect()
        try:
            office = repo.get_office(conn, office_id)
        finally:
            conn.close()
        if not office:
            return
        self.selected_id = office_id
        self.map_widget.set_selected(office_id)
        if office["Latitude"] is not None and office["Longitude"] is not None:
            self.map_widget.set_view(office["Longitude"], office["Latitude"], 13)
        else:
            widgets.toast(self, "info", "该网点尚未定位", "点击「全部定位」，或在右侧「未定位网点」中双击该项")
        self._render_selected()

    def on_theme_changed(self):
        self.reload_markers()
        self.map_widget.update()