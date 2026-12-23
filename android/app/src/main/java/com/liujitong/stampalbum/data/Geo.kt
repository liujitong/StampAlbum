package com.liujitong.stampalbum.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

data class GeoHit(val latitude: Double, val longitude: Double, val precision: String)
data class RegionCity(val name: String, val center: Pair<Double, Double>, val counties: List<RegionArea>)
data class RegionProvince(val name: String, val center: Pair<Double, Double>, val cities: List<RegionArea>)

/**
 * 离线行政区划中心点 + 高德免 Key 瓦片 / 可选 Web 服务地理编码。
 * 数据来自 assets/china_regions.json（GCJ-02；34 省 / 369 市 / 2840 区县）。
 */
object Geo {
    private const val AMAP_GEOCODE = "https://restapi.amap.com/v3/geocode/geo"

    @Volatile
    private var loaded = false
    private val provinceCenters = mutableMapOf<String, Pair<Double, Double>>()
    private val cityCenters = mutableMapOf<String, Pair<Double, Double>>()
    private val countyCenters = mutableMapOf<String, Pair<Double, Double>>()
    private val provinceTree = mutableListOf<RegionProvince>()

    @Synchronized
    fun ensureLoaded(context: Context) {
        if (loaded) return
        try {
            val text = context.assets.open("china_regions.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
            val root = JSONObject(text)
            val provinces = root.optJSONArray("provinces") ?: return
            for (i in 0 until provinces.length()) {
                val p = provinces.getJSONObject(i)
                val pName = p.optString("name")
                val pCenter = center(p) ?: continue
                val pNorm = GeoMath.normalizeRegion(pName)
                provinceCenters.putIfAbsent(pNorm, pCenter)
                val cities = mutableListOf<RegionArea>()
                val cityArr = p.optJSONArray("cities") ?: continue
                for (j in 0 until cityArr.length()) {
                    val c = cityArr.getJSONObject(j)
                    val cName = c.optString("name")
                    val cCenter = center(c) ?: pCenter
                    val cNorm = GeoMath.normalizeRegion(cName)
                    cityCenters.putIfAbsent("$pNorm|$cNorm", cCenter)
                    val counties = mutableListOf<RegionArea>()
                    val countyArr = c.optJSONArray("counties") ?: continue
                    for (k in 0 until countyArr.length()) {
                        val co = countyArr.getJSONObject(k)
                        val coName = co.optString("name")
                        val coCenter = center(co) ?: cCenter
                        countyCenters.putIfAbsent("$pNorm|$cNorm|${GeoMath.normalizeRegion(coName)}", coCenter)
                        counties.add(RegionArea(coName, coCenter))
                    }
                    cities.add(RegionArea(cName, cCenter, counties))
                }
                provinceTree.add(RegionProvince(pName, pCenter, cities))
            }
        } catch (_: Exception) {
        } finally {
            loaded = true
        }
    }

    private fun center(obj: JSONObject): Pair<Double, Double>? {
        val arr = obj.optJSONArray("center") ?: return null
        if (arr.length() < 2) return null
        val lng = arr.optDouble(0, Double.NaN)
        val lat = arr.optDouble(1, Double.NaN)
        if (lng.isNaN() || lat.isNaN()) return null
        return lng to lat   // (lng, lat)
    }

    fun provinces(context: Context): List<RegionProvince> {
        ensureLoaded(context)
        return provinceTree.toList()
    }

    /** 离线近似定位：区县 > 市 > 省，同一 UID 使用确定性微偏移避免完全重叠。返回 GCJ-02。 */
    fun lookup(context: Context, province: String?, city: String?, county: String?, uid: String): GeoHit? {
        ensureLoaded(context)
        val p = GeoMath.normalizeRegion(province)
        val c = GeoMath.normalizeRegion(city)
        val co = GeoMath.normalizeRegion(county)
        var base: Pair<Double, Double>? = null
        var precision = ""
        if (p.isNotEmpty() && c.isNotEmpty() && co.isNotEmpty()) {
            countyCenters["$p|$c|$co"]?.let { base = it; precision = "county" }
        }
        if (base == null && p.isNotEmpty() && c.isNotEmpty()) {
            // 直辖市 / 省直辖县级市：city 可能与 province 同名，或区县直接挂在省级
            cityCenters["$p|$c"]?.let { base = it; precision = "city" }
            if (base == null) cityCenters["$p|$p"]?.let { base = it; precision = "city" }
        }
        if (base == null && p.isNotEmpty()) {
            provinceCenters[p]?.let { base = it; precision = "province" }
        }
        val center = base ?: return null
        val (dx, dy) = GeoMath.stableOffset(uid, if (precision == "county") 0.010 else 0.06)
        return GeoHit(center.second + dy, center.first + dx, precision)
    }

    /** 高德 Web 服务地理编码（用户自备可选 Key，精确到门牌附近）。 */
    fun geocodeOnline(key: String, province: String?, city: String?, county: String?, address: String?): GeoHit? {
        if (key.isBlank()) return null
        val full = listOfNotNull(province, city, county, address).filter { !it.isNullOrBlank() }.joinToString("")
        if (full.isBlank()) return null
        var conn: HttpURLConnection? = null
        try {
            val query = URLEncoder.encode(full, "UTF-8")
            val url = "$AMAP_GEOCODE?key=${URLEncoder.encode(key, "UTF-8")}&address=$query&output=JSON"
            conn = URL(url).openConnection() as HttpURLConnection
            conn.connectTimeout = 8000
            conn.readTimeout = 10000
            if (conn.responseCode !in 200..299) return null
            val text = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            val json = JSONObject(text)
            if (json.optString("status") != "1") return null
            val geocodes = json.optJSONArray("geocodes") ?: return null
            if (geocodes.length() == 0) return null
            val location = geocodes.getJSONObject(0).optString("location")
            val parts = location.split(",")
            if (parts.size != 2) return null
            val lng = parts[0].toDoubleOrNull() ?: return null
            val lat = parts[1].toDoubleOrNull() ?: return null
            return GeoHit(lat, lng, "exact")
        } catch (_: Exception) {
            return null
        } finally {
            conn?.disconnect()
        }
    }

    /** 批量定位本库中尚未定位的网点；offline 瞬时完成，在线模式对离线结果补充精确校准。 */
    fun geocodeMissing(
        context: Context,
        repo: Repository,
        onlyMissing: Boolean = true,
        amapKey: String = "",
        progress: (Int, Int) -> Unit = { _, _ -> },
        shouldStop: () -> Boolean = { false },
    ): Int {
        val rows = repo.unlocatedRows(onlyMissing)
        var changed = 0
        rows.forEachIndexed { index, row ->
            if (shouldStop()) return@forEachIndexed
            progress(index + 1, rows.size)
            var hit = if (amapKey.isNotBlank()) {
                geocodeOnline(amapKey, row.province, row.city, row.county, row.address)
            } else null
            if (hit == null || hit.precision != "exact") {
                hit = lookup(context, row.province, row.city, row.county, row.uid)
            }
            if (hit != null) {
                repo.setOfficeGeo(row.id, hit.latitude, hit.longitude, hit.precision)
                changed++
            }
        }
        return changed
    }

    private val tileMemory = object : android.util.LruCache<String, Bitmap>(48) {
        override fun sizeOf(key: String, value: Bitmap): Int = 1
    }

    /** 读取或下载高德瓦片（磁盘 + 内存缓存）；离线时回退缓存。 */
    fun tileBitmap(context: Context, style: String, z: Int, x: Int, y: Int): Bitmap? {
        val key = "${style}_${z}_${x}_$y"
        tileMemory.get(key)?.let { return it }
        val dir = File(context.cacheDir, "tiles/$style/$z")
        val file = File(dir, "${x}_$y.png")
        if (!file.exists() || file.length() == 0L) {
            var conn: HttpURLConnection? = null
            try {
                dir.mkdirs()
                val tmp = File(dir, "${x}_$y.tmp")
                conn = URL(GeoMath.tileUrl(style, z, x, y)).openConnection() as HttpURLConnection
                conn.connectTimeout = 5000
                conn.readTimeout = 8000
                conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14) StampAlbum/3.0")
                if (conn.responseCode !in 200..299) return null
                conn.inputStream.use { input -> tmp.outputStream().use { input.copyTo(it) } }
                if (!tmp.renameTo(file)) { tmp.delete(); return null }
            } catch (_: Exception) {
                return null
            } finally {
                conn?.disconnect()
            }
        }
        val bitmap = BitmapFactory.decodeFile(file.absolutePath) ?: return null
        tileMemory.put(key, bitmap)
        return bitmap
    }
}