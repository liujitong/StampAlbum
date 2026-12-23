package com.liujitong.stampalbum.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.MyLocation
import androidx.compose.material.icons.outlined.Remove
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.Geo
import com.liujitong.stampalbum.data.GeoMath
import com.liujitong.stampalbum.data.GeoPoint
import com.liujitong.stampalbum.data.Repository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * 自绘瓦片地图：高德免 Key 瓦片（矢量/卫星，GCJ-02），支持拖动、双指缩放、双击放大、点位收藏/状态着色、
 * 离线行政区划近似定位（无需任何 API Key），并可使用用户自备的高德 Web 服务 Key 精确校准。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MapScreen(
    repo: Repository,
    version: Int,
    onOpenOffice: (Long) -> Unit,
    onChanged: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val prefs = remember { context.getSharedPreferences("stampalbum", android.content.Context.MODE_PRIVATE) }
    var points by remember { mutableStateOf<List<GeoPoint>>(emptyList()) }
    var zoom by remember { mutableStateOf(4) }
    var centerLng by remember { mutableStateOf(105.0) }
    var centerLat by remember { mutableStateOf(35.0) }
    var style by remember { mutableStateOf(prefs.getString("map_style", "vector") ?: "vector") }
    var favoriteOnly by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf<GeoPoint?>(null) }
    var canvasSize by remember { mutableStateOf(IntSize(0, 0)) }
    var message by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var geoVersion by remember { mutableStateOf(0) }
    val tiles = remember { mutableStateMapOf<String, ImageBitmap>() }
    val firstFit = remember { mutableStateOf(false) }

    LaunchedEffect(version, favoriteOnly, geoVersion) {
        val loaded = withContext(Dispatchers.IO) { repo.mapPoints(favoriteOnly) }
        points = loaded
        if (!firstFit.value && loaded.isNotEmpty()) {
            firstFit.value = true
            centerLng = loaded.map { it.longitude }.average()
            centerLat = loaded.map { it.latitude }.average()
            val spread = (loaded.maxOf { it.longitude } - loaded.minOf { it.longitude }) +
                (loaded.maxOf { it.latitude } - loaded.minOf { it.latitude })
            zoom = when {
                spread > 20 -> 4
                spread > 6 -> 6
                spread > 1.5 -> 8
                spread > 0.3 -> 10
                else -> 13
            }
        }
        if (loaded.isEmpty()) selected = null
    }

    LaunchedEffect(zoom, centerLng, centerLat, style, canvasSize) {
        if (canvasSize.width <= 0 || canvasSize.height <= 0) return@LaunchedEffect
        val needed = GeoMath.tilesForView(centerLng, centerLat, zoom.toDouble(), canvasSize.width, canvasSize.height)
        for ((z, x, y) in needed) {
            val key = "${style}_${z}_${x}_$y"
            if (tiles.containsKey(key)) continue
            val bitmap = withContext(Dispatchers.IO) { Geo.tileBitmap(context.applicationContext, style, z, x, y) }
            if (bitmap != null) tiles[key] = bitmap.asImageBitmap()
        }
    }

    LaunchedEffect(message) {
        if (message.isNotBlank()) {
            delay(3500)
            message = ""
        }
    }

    fun worldToScreen(lng: Double, lat: Double, z: Int, w: Int, h: Int): Offset {
        val cx = GeoMath.lngToWorldX(centerLng, z.toDouble())
        val cy = GeoMath.latToWorldY(centerLat, z.toDouble())
        return Offset(
            (GeoMath.lngToWorldX(lng, z.toDouble()) - cx + w / 2.0).toFloat(),
            (GeoMath.latToWorldY(lat, z.toDouble()) - cy + h / 2.0).toFloat(),
        )
    }

    fun zoomAt(newZoom: Int, focusX: Float, focusY: Float, w: Int, h: Int) {
        val target = newZoom.coerceIn(GeoMath.MIN_ZOOM, GeoMath.MAX_ZOOM)
        if (target == zoom || w <= 0 || h <= 0) return
        val cx = GeoMath.lngToWorldX(centerLng, zoom.toDouble())
        val cy = GeoMath.latToWorldY(centerLat, zoom.toDouble())
        val lngAtFocus = GeoMath.worldXToLng(cx + (focusX - w / 2.0), zoom.toDouble())
        val latAtFocus = GeoMath.worldYToLat(cy + (focusY - h / 2.0), zoom.toDouble())
        centerLng = GeoMath.worldXToLng(GeoMath.lngToWorldX(lngAtFocus, target.toDouble()) - (focusX - w / 2.0), target.toDouble())
        centerLat = GeoMath.worldYToLat(GeoMath.latToWorldY(latAtFocus, target.toDouble()) - (focusY - h / 2.0), target.toDouble())
        zoom = target
    }

    fun pickMarker(x: Float, y: Float): GeoPoint? {
        val w = canvasSize.width; val h = canvasSize.height
        if (w <= 0) return null
        return points.minByOrNull { p ->
            val s = worldToScreen(p.longitude, p.latitude, zoom, w, h)
            abs(s.x - x) + abs(s.y - y)
        }?.takeIf { p ->
            val s = worldToScreen(p.longitude, p.latitude, zoom, w, h)
            abs(s.x - x) + abs(s.y - y) < 44f
        }
    }

    fun locateMissing() {
        if (busy) return
        busy = true
        scope.launch {
            val key = prefs.getString("amap_key", "") ?: ""
            val count = withContext(Dispatchers.IO) {
                Geo.geocodeMissing(context.applicationContext, repo, true, key)
            }
            busy = false
            geoVersion++
            onChanged()
            message = if (count > 0) "已定位 $count 个网点${if (key.isNotBlank()) "（含高德精确校准）" else "（离线区县近似定位）"}" else "没有需要定位的网点"
        }
    }

    val darkBg = MaterialTheme.colorScheme.background.let { 0.299f * it.red + 0.587f * it.green + 0.114f * it.blue < 0.5f }
    val markerIdle = if (darkBg) Color(0xFF9AA39C) else Color(0xFF56615A)

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("地图寻戳", fontWeight = FontWeight.Bold)
                Text("${points.size} 个已定位网点 · 底图 © 高德地图 · GCJ-02", fontSize = 11.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }, actions = {
            TextButton(onClick = {
                style = if (style == "vector") "satellite" else "vector"
                prefs.edit().putString("map_style", style).apply()
            }) { Text(if (style == "vector") "矢量" else "卫星") }
        })
    }) { padding ->
        MapContent(
            padding = padding, points = points, zoom = zoom, centerLng = centerLng, centerLat = centerLat,
            style = style, favoriteOnly = favoriteOnly, selected = selected, message = message, busy = busy,
            tiles = tiles, markerIdle = markerIdle,
            onSize = { canvasSize = it },
            onZoomTap = { focusX, focusY, delta ->
                zoomAt(zoom + delta, focusX, focusY, canvasSize.width, canvasSize.height)
            },
            onPan = { panX, panY ->
                val cx = GeoMath.lngToWorldX(centerLng, zoom.toDouble())
                val cy = GeoMath.latToWorldY(centerLat, zoom.toDouble())
                centerLng = GeoMath.worldXToLng(cx - panX, zoom.toDouble())
                centerLat = GeoMath.worldYToLat(cy - panY, zoom.toDouble())
            },
            onTap = { x, y -> selected = pickMarker(x, y) },
            onSelect = { selected = it },
            onFavoriteOnly = { favoriteOnly = it },
            onLocate = { locateMissing() },
            onOpenOffice = onOpenOffice,
            onOpenAmap = { p ->
                val uri = Uri.parse("https://uri.amap.com/marker?position=${p.longitude},${p.latitude}" +
                    "&name=${Uri.encode(p.sitename)}&coordinate=gaode&callnative=1")
                runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, uri)) }
            },
        )
    }
}

@Composable
private fun MapContent(
    padding: PaddingValues,
    points: List<GeoPoint>,
    zoom: Int,
    centerLng: Double,
    centerLat: Double,
    style: String,
    favoriteOnly: Boolean,
    selected: GeoPoint?,
    message: String,
    busy: Boolean,
    tiles: Map<String, ImageBitmap>,
    markerIdle: Color,
    onSize: (IntSize) -> Unit,
    onZoomTap: (Float, Float, Int) -> Unit,
    onPan: (Float, Float) -> Unit,
    onTap: (Float, Float) -> Unit,
    onSelect: (GeoPoint?) -> Unit,
    onFavoriteOnly: (Boolean) -> Unit,
    onLocate: () -> Unit,
    onOpenOffice: (Long) -> Unit,
    onOpenAmap: (GeoPoint) -> Unit,
) {
    Box(Modifier.fillMaxSize().padding(padding)) {
        Canvas(
            modifier = Modifier.fillMaxSize()
                .onSizeChanged(onSize)
                .pointerInput(zoom, centerLng, centerLat, points) {
                    detectTapGestures(
                        onDoubleTap = { pos -> onZoomTap(pos.x, pos.y, 1) },
                        onTap = { pos -> onTap(pos.x, pos.y) },
                    )
                }
                .pointerInput(zoom, centerLng, centerLat, points) {
                    detectTransformGestures { centroid, pan, zoomChange, _ ->
                        if (zoomChange > 1.25f) onZoomTap(centroid.x, centroid.y, 1)
                        else if (zoomChange < 0.8f) onZoomTap(centroid.x, centroid.y, -1)
                        onPan(pan.x, pan.y)
                    }
                },
        ) {
            val w = size.width; val h = size.height
            val z = zoom
            val cx = GeoMath.lngToWorldX(centerLng, z.toDouble())
            val cy = GeoMath.latToWorldY(centerLat, z.toDouble())
            drawRect(Color(0xFFEDE9E1))
            val tileSize = GeoMath.TILE_SIZE.toFloat()
            for ((key, image) in tiles) {
                val parts = key.split("_")
                if (parts.size != 4 || parts[0] != style) continue
                val tz = parts[1].toIntOrNull() ?: continue
                if (tz != z) continue
                val tx = parts[2].toIntOrNull() ?: continue
                val ty = parts[3].toIntOrNull() ?: continue
                val ox = (tx * tileSize - cx + w / 2.0).roundToInt()
                val oy = (ty * tileSize - cy + h / 2.0).roundToInt()
                drawImage(
                    image = image,
                    dstOffset = IntOffset(ox, oy),
                    dstSize = IntSize(GeoMath.TILE_SIZE, GeoMath.TILE_SIZE),
                )
            }
            for (p in points) {
                val sx = (GeoMath.lngToWorldX(p.longitude, z.toDouble()) - cx + w / 2.0).toFloat()
                val sy = (GeoMath.latToWorldY(p.latitude, z.toDouble()) - cy + h / 2.0).toFloat()
                if (sx < -40 || sy < -40 || sx > w + 40 || sy > h + 40) continue
                val color = when {
                    p.favorite -> Color(0xFFC4573F)
                    p.completed -> Color(0xFF1F7A5C)
                    else -> markerIdle
                }
                val radius = if (selected?.id == p.id) 10.dp.toPx() else 6.5.dp.toPx()
                drawCircle(Color.White, radius = radius + 2.dp.toPx(), center = Offset(sx, sy))
                drawCircle(color, radius = radius, center = Offset(sx, sy))
                if (selected?.id == p.id) {
                    drawCircle(Color.White, radius = radius + 8.dp.toPx(), center = Offset(sx, sy),
                        style = Stroke(width = 2.dp.toPx()))
                }
            }
        }

        // 地图控件
        Column(
            Modifier.align(Alignment.TopEnd).padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            horizontalAlignment = Alignment.End,
        ) {
            Surface(shape = MaterialTheme.shapes.medium, tonalElevation = 3.dp, shadowElevation = 2.dp) {
                Column {
                    IconButton(onClick = { onZoomTap(0f, 0f, 1) }) {
                        Icon(Icons.Outlined.Add, contentDescription = "放大")
                    }
                    IconButton(onClick = { onZoomTap(0f, 0f, -1) }) {
                        Icon(Icons.Outlined.Remove, contentDescription = "缩小")
                    }
                }
            }
            FilledTonalButton(onClick = onLocate, enabled = !busy) {
                Icon(Icons.Outlined.MyLocation, contentDescription = null, modifier = Modifier.size(18.dp))
                Text(if (busy) "定位中…" else "定位未定位", fontSize = 12.sp)
            }
        }

        Column(Modifier.align(Alignment.TopStart).padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            FilterChip(selected = favoriteOnly, onClick = { onFavoriteOnly(!favoriteOnly) }, label = { Text("只看收藏") })
            if (message.isNotBlank()) {
                Surface(shape = MaterialTheme.shapes.small, color = MaterialTheme.colorScheme.inverseSurface) {
                    Text(message, Modifier.padding(horizontal = 10.dp, vertical = 6.dp), fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.inverseOnSurface)
                }
            }
        }

        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(12.dp)) {
            val p = selected
            if (p != null) {
                Card(Modifier.fillMaxWidth(), elevation = CardDefaults.cardElevation(defaultElevation = 6.dp)) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(p.sitename.ifBlank { "未命名网点" }, fontWeight = FontWeight.Bold,
                                fontSize = 16.sp, modifier = Modifier.weight(1f))
                            if (p.favorite) Text("★ 已收藏", color = MaterialTheme.colorScheme.tertiary, fontSize = 12.sp)
                        }
                        Text(p.region, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text("精度：${precisionText(p.precision)} · ${"%.5f".format(p.latitude)}, ${"%.5f".format(p.longitude)}",
                            fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 6.dp)) {
                            Button(onClick = { onOpenOffice(p.id) }) { Text("查看详情") }
                            FilledTonalButton(onClick = { onOpenAmap(p) }) { Text("在高德地图打开") }
                        }
                    }
                }
            } else {
                Surface(shape = MaterialTheme.shapes.small, tonalElevation = 2.dp) {
                    Text("拖动平移 · 双指或双击缩放 · 点击圆点查看网点。红色为收藏、绿色为已集。",
                        Modifier.padding(horizontal = 10.dp, vertical = 6.dp), fontSize = 11.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

private fun precisionText(value: String?): String = when (value) {
    "exact" -> "高德精确"
    "county" -> "区县近似"
    "city" -> "城市近似"
    "province" -> "省份近似"
    "manual" -> "手动标注"
    else -> "未知"
}