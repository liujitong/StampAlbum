package com.liujitong.stampalbum.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class GeoMathTest {
    @Test
    fun tileUrl_usesAmapKeylessHostsAndCyclesSubdomain() {
        val v = GeoMath.tileUrl("vector", 10, 2, 3)
        assertTrue(v.startsWith("https://webrd0"))
        assertTrue(v.contains("style=8"))
        assertTrue(v.contains("x=2") && v.contains("y=3") && v.contains("z=10"))
        assertTrue(v.contains(".is.autonavi.com/appmaptile"))
        val s = GeoMath.tileUrl("satellite", 10, 2, 3)
        assertTrue(s.startsWith("https://webst0"))
        assertTrue(s.contains("style=6"))
        val subs = (0..3).map { GeoMath.tileUrl("vector", 10, it, 0).substringAfter("webrd0").take(1) }
        assertEquals(setOf("1", "2", "3", "4"), subs.toSet())
    }

    @Test
    fun worldCoordinates_roundTrip() {
        for ((lat, lng) in listOf(45.75 to 126.65, 39.9 to 116.4, 31.23 to 121.47, 0.0 to 0.0)) {
            for (z in listOf(3.0, 8.0, 14.0, 18.0)) {
                val x = GeoMath.lngToWorldX(lng, z)
                val y = GeoMath.latToWorldY(lat, z)
                assertEquals(lng, GeoMath.worldXToLng(x, z), 1e-6)
                assertEquals(lat, GeoMath.worldYToLat(y, z), 1e-6)
            }
        }
        // 赤道/本初子午线位于世界中心
        assertEquals(128.0, GeoMath.lngToWorldX(0.0, 0.0), 1e-9)
        assertEquals(128.0, GeoMath.latToWorldY(0.0, 0.0), 1e-9)
    }

    @Test
    fun tilesForView_coversViewportAndWrapsLongitude() {
        val tiles = GeoMath.tilesForView(126.65, 45.75, 10.0, 1080, 1920)
        assertTrue(tiles.isNotEmpty())
        assertTrue(tiles.all { it.first == 10 })
        assertTrue(tiles.all { it.second in 0 until (1 shl 10) && it.third in 0 until (1 shl 10) })
        assertTrue(tiles.size <= 9 * 9)
        // 经度 180 附近应回绕而不是出现越界 x
        val edge = GeoMath.tilesForView(179.9, 0.0, 3.0, 1024, 256)
        assertTrue(edge.all { it.second in 0 until 8 && it.third in 0 until 8 })
    }

    @Test
    fun haversine_knownDistance() {
        val beijing = 39.9042 to 116.4074
        val shanghai = 31.2304 to 121.4737
        val km = GeoMath.haversineKm(beijing.first, beijing.second, shanghai.first, shanghai.second)
        assertTrue("distance=$km", abs(km - 1067.0) < 25.0)
        assertEquals(0.0, GeoMath.haversineKm(45.0, 126.0, 45.0, 126.0), 1e-9)
    }

    @Test
    fun wgs84Gcj02_roundTripWithinMeters() {
        val (gLat, gLng) = GeoMath.wgs84ToGcj02(45.75, 126.65)
        // 中国境内 GCJ-02 相对 WGS-84 有数百米偏移
        assertTrue(abs(gLat - 45.75) > 1e-4 || abs(gLng - 126.65) > 1e-4)
        val (wLat, wLng) = GeoMath.gcj02ToWgs84(gLat, gLng)
        assertEquals(45.75, wLat, 1e-5)
        assertEquals(126.65, wLng, 1e-5)
        // 境外不加偏移
        val (oLat, oLng) = GeoMath.wgs84ToGcj02(48.8566, 2.3522)
        assertEquals(48.8566, oLat, 0.0)
        assertEquals(2.3522, oLng, 0.0)
    }

    @Test
    fun normalizeRegion_stripsSuffixes() {
        assertEquals("黑龙江", GeoMath.normalizeRegion("黑龙江省"))
        assertEquals("哈尔滨", GeoMath.normalizeRegion("哈尔滨市"))
        assertEquals("道里", GeoMath.normalizeRegion("道里区"))
        assertEquals("延边朝鲜族", GeoMath.normalizeRegion("延边朝鲜族自治州"))
        assertEquals("内蒙古", GeoMath.normalizeRegion("内蒙古自治区"))
        assertEquals("", GeoMath.normalizeRegion("  "))
        assertEquals("市", GeoMath.normalizeRegion("市"))
    }

    @Test
    fun stableOffset_isDeterministicAndBounded() {
        val a = GeoMath.stableOffset("office-uid-1")
        val b = GeoMath.stableOffset("office-uid-1")
        assertEquals(a, b)
        val c = GeoMath.stableOffset("office-uid-2")
        assertFalse(a == c)
        assertTrue(abs(a.first) <= 0.012 && abs(a.second) <= 0.012)
    }

    @Test
    fun protocolHmac_matchesKnownVector() {
        // RFC 4231-like sanity: HMAC-SHA256("key", "The quick brown fox jumps over the lazy dog")
        val mac = LanClient.hmacHex("key", "The quick brown fox jumps over the lazy dog".toByteArray())
        assertEquals("f7bc83f430538424b13298e6aa6fb143ef4d59a14946175997479dbc2d1a3cd8", mac)
    }
}