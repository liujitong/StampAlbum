package com.liujitong.stampalbum.data

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.math.tan

/** 纯 Kotlin 地图数学（与 PC 端 geo.py 一致，可在 JVM 单元测试中直接验证）。 */
object GeoMath {
    const val TILE_SIZE = 256
    const val MIN_ZOOM = 3
    const val MAX_ZOOM = 18
    const val EARTH_RADIUS_KM = 6371.0088

    fun clampZoom(zoom: Double): Double = zoom.coerceIn(MIN_ZOOM.toDouble(), MAX_ZOOM.toDouble())

    fun lngToWorldX(lng: Double, zoom: Double): Double =
        (lng + 180.0) / 360.0 * TILE_SIZE * Math.pow(2.0, zoom)

    fun latToWorldY(lat: Double, zoom: Double): Double {
        val clamped = lat.coerceIn(-85.05112878, 85.05112878)
        val rad = clamped * PI / 180.0
        val y = ln(tan(rad) + 1.0 / cos(rad))
        return (1.0 - y / PI) / 2.0 * TILE_SIZE * Math.pow(2.0, zoom)
    }

    fun worldXToLng(x: Double, zoom: Double): Double =
        x / (TILE_SIZE * Math.pow(2.0, zoom)) * 360.0 - 180.0

    fun worldYToLat(y: Double, zoom: Double): Double {
        val n = PI - 2.0 * PI * y / (TILE_SIZE * Math.pow(2.0, zoom))
        return 180.0 / PI * kotlin.math.atan(0.5 * (Math.exp(n) - Math.exp(-n)))
    }

    /** 高德免 Key 瓦片（GCJ-02）。style: "vector" 或 "satellite"。 */
    fun tileUrl(style: String, z: Int, x: Int, y: Int): String {
        val s = ((x + y) % 4 + 4) % 4 + 1
        return if (style == "satellite") {
            "https://webst0$s.is.autonavi.com/appmaptile?style=6&x=$x&y=$y&z=$z"
        } else {
            "https://webrd0$s.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x=$x&y=$y&z=$z"
        }
    }

    fun tilesForView(centerLng: Double, centerLat: Double, zoom: Double, widthPx: Int, heightPx: Int): List<Triple<Int, Int, Int>> {
        val z = clampZoom(zoom).roundToInt().coerceIn(MIN_ZOOM, MAX_ZOOM)
        val cx = lngToWorldX(centerLng, z.toDouble())
        val cy = latToWorldY(centerLat, z.toDouble())
        val left = cx - widthPx / 2.0
        val top = cy - heightPx / 2.0
        val minX = kotlin.math.floor(left / TILE_SIZE).toInt()
        val maxX = kotlin.math.floor((left + widthPx) / TILE_SIZE).toInt()
        val minY = kotlin.math.floor(top / TILE_SIZE).toInt()
        val maxY = kotlin.math.floor((top + heightPx) / TILE_SIZE).toInt()
        val n = 1 shl z
        val result = ArrayList<Triple<Int, Int, Int>>()
        for (ty in minY..maxY) {
            for (tx in minX..maxX) {
                if (ty < 0 || ty >= n) continue
                val wrapped = ((tx % n) + n) % n
                result.add(Triple(z, wrapped, ty))
            }
        }
        return result
    }

    fun haversineKm(lat1: Double, lng1: Double, lat2: Double, lng2: Double): Double {
        val dLat = (lat2 - lat1) * PI / 180.0
        val dLng = (lng2 - lng1) * PI / 180.0
        val a = sin(dLat / 2) * sin(dLat / 2) +
            cos(lat1 * PI / 180.0) * cos(lat2 * PI / 180.0) * sin(dLng / 2) * sin(dLng / 2)
        return 2 * EARTH_RADIUS_KM * asin(sqrt(a.coerceIn(0.0, 1.0)))
    }

    private fun outOfChina(lat: Double, lng: Double): Boolean =
        lng < 72.004 || lng > 137.8347 || lat < 0.8293 || lat > 55.8271

    private fun transformLat(x: Double, y: Double): Double {
        var ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * sqrt(abs(x))
        ret += (20.0 * sin(6.0 * x * PI) + 20.0 * sin(2.0 * x * PI)) * 2.0 / 3.0
        ret += (20.0 * sin(y * PI) + 40.0 * sin(y / 3.0 * PI)) * 2.0 / 3.0
        ret += (160.0 * sin(y / 12.0 * PI) + 320.0 * sin(y * PI / 30.0)) * 2.0 / 3.0
        return ret
    }

    private fun transformLng(x: Double, y: Double): Double {
        var ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * sqrt(abs(x))
        ret += (20.0 * sin(6.0 * x * PI) + 20.0 * sin(2.0 * x * PI)) * 2.0 / 3.0
        ret += (20.0 * sin(x * PI) + 40.0 * sin(x / 3.0 * PI)) * 2.0 / 3.0
        ret += (150.0 * sin(x / 12.0 * PI) + 300.0 * sin(x / 30.0 * PI)) * 2.0 / 3.0
        return ret
    }

    fun wgs84ToGcj02(lat: Double, lng: Double): Pair<Double, Double> {
        if (outOfChina(lat, lng)) return lat to lng
        val dLat = transformLat(lng - 105.0, lat - 35.0)
        val dLng = transformLng(lng - 105.0, lat - 35.0)
        val radLat = lat / 180.0 * PI
        var magic = sin(radLat)
        magic = 1 - 0.00669342162296594323 * magic * magic
        val sqrtMagic = sqrt(magic)
        val mgLat = lat + (dLat * 180.0) / ((6335552.717000426 / (magic * sqrtMagic)) * PI)
        val mgLng = lng + (dLng * 180.0) / ((6378245.0 / sqrtMagic * cos(radLat)) * PI)
        return mgLat to mgLng
    }

    fun gcj02ToWgs84(lat: Double, lng: Double): Pair<Double, Double> {
        if (outOfChina(lat, lng)) return lat to lng
        var wLat = lat
        var wLng = lng
        repeat(3) {
            val (gLat, gLng) = wgs84ToGcj02(wLat, wLng)
            wLat -= gLat - lat
            wLng -= gLng - lng
        }
        return wLat to wLng
    }

    private val SUFFIXES = listOf(
        "维吾尔自治区", "壮族自治区", "回族自治区", "自治区", "特别行政区",
        "自治州", "地区", "林区", "新区", "矿区", "自治县", "自治旗",
        "省", "市", "区", "县", "旗", "盟",
    )

    /** 行政区划名称归一化：去掉行政级别后缀，便于“东湖区”/“东湖”匹配。 */
    fun normalizeRegion(name: String?): String {
        var n = (name ?: "").trim().replace(" ", "")
        if (n.isEmpty()) return ""
        for (suffix in SUFFIXES) {
            if (n.endsWith(suffix) && n.length > suffix.length) {
                n = n.substring(0, n.length - suffix.length)
                break
            }
        }
        return n
    }

    /** 单测用：同一 UID 的离线偏移应当稳定且落在基准点约 1 公里内。 */
    fun stableOffset(uid: String, spanDegrees: Double = 0.012): Pair<Double, Double> {
        var h = 2166136261u
        for (ch in uid) {
            h = h xor ch.code.toUInt()
            h *= 16777619u
        }
        val a = ((h and 0xFFFFu).toDouble() / 65535.0 - 0.5) * 2.0 * spanDegrees
        val b = (((h shr 16) and 0xFFFFu).toDouble() / 65535.0 - 0.5) * 2.0 * spanDegrees
        return a to b
    }
}