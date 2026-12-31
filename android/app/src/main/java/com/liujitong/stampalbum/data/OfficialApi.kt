package com.liujitong.stampalbum.data

import android.content.ContentValues
import android.database.sqlite.SQLiteDatabase
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.time.LocalDate
import java.util.concurrent.atomic.AtomicLong

data class OfficialFields(
    val province: String, val city: String, val county: String, val sitename: String,
    val suffix: String, val zipcode: String, val address: String,
    val jinrong: String, val phone: String, val time: String,
    val openDays: List<Int?>, val openHours: String,
)

data class ImportStats(val imported: Int, val skipped: Int)

data class RegionFetchResult(
    val items: List<JSONObject>, val total: Int, val pages: Int,
    val ok: Boolean = true, val error: String = "",
)

object OfficialApi {
    private const val API = "https://iframe.chinapost.com.cn/api/institutionalsite/findlist.do"
    private const val MISSING_MARK = "（疑似撤销）"
    private val weekdays = listOf("周一", "周二", "周三", "周四", "周五", "周六", "周日")
    private val lastRequest = AtomicLong(0L)

    private fun rateLimit(minIntervalMs: Long = 180L) {
        val now = System.currentTimeMillis()
        val previous = lastRequest.get()
        val wait = minIntervalMs - (now - previous)
        if (wait > 0) Thread.sleep(wait)
        lastRequest.set(System.currentTimeMillis())
    }

    private fun postOnce(params: Map<String, String>): JSONObject {
        val connection = URL(API).openConnection() as HttpURLConnection
        return try {
            connection.requestMethod = "POST"
            connection.connectTimeout = 12000
            connection.readTimeout = 20000
            connection.doOutput = true
            connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14) StampAlbum/3.2")
            connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
            connection.setRequestProperty(
                "Referer",
                "https://iframe.chinapost.com.cn/jsp/type/institutionalsite/SiteSearchJTApi.jsp?community=ChinaPostJT"
            )
            val body = params.entries.joinToString("&") { (k, v) ->
                URLEncoder.encode(k, "UTF-8") + "=" + URLEncoder.encode(v, "UTF-8")
            }
            connection.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = connection.responseCode
            if (code !in 200..299) throw IllegalStateException("HTTP $code")
            val text = connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            JSONObject(text)
        } finally {
            connection.disconnect()
        }
    }

    /** 带重试与退避的单页请求（网络抖动/限流时最多尝试 retries 次）。 */
    private fun post(params: Map<String, String>, retries: Int = 2, log: (String) -> Unit = {}): JSONObject? {
        var attempt = 0
        var lastError = ""
        while (attempt <= retries) {
            val json = try {
                rateLimit()
                postOnce(params)
            } catch (e: Exception) {
                lastError = e.message ?: "网络错误"
                null
            }
            if (json != null) {
                if (json.optInt("code", -1) == 0 && json.optBoolean("success")) return json
                lastError = "API 返回异常：" + json.optString("msg", json.toString().take(120))
                break
            }
            attempt++
            if (attempt <= retries) {
                log("  请求失败（$lastError），第 $attempt 次重试…")
                try { Thread.sleep(400L * attempt) } catch (_: InterruptedException) { break }
            }
        }
        if (lastError.isNotBlank()) log("  请求失败：$lastError")
        return null
    }

    fun businessHours(flags: JSONArray?): String {
        if (flags == null || flags.length() != 7) return "未知"
        return weekdays.mapIndexed { index, day ->
            day + if (flags.optBoolean(index)) "营业" else "不营业"
        }.joinToString("；")
    }

    /** 抓取整个区域（自动翻页）。任何一页失败会标记 ok=false 并保留已取到的数据。 */
    fun fetchRegionResult(
        province: String, city: String = "", county: String = "", sitename: String = "",
        log: (String) -> Unit = {}, shouldStop: () -> Boolean = { false }, retries: Int = 2,
    ): RegionFetchResult {
        if (Regions.isExcludedProvince(province)) {
            log("  港澳台不属于中国邮政网点范围，已跳过")
            return RegionFetchResult(emptyList(), 0, 0, ok = true)
        }
        val result = mutableListOf<JSONObject>()
        var page = 1
        var total: Int? = null
        while (true) {
            if (shouldStop()) break
            val params = linkedMapOf(
                "list" to "", "community" to "ChinaPostJT", "province" to province,
                "cities" to city, "county" to county, "size" to "100", "page" to page.toString(),
            )
            if (sitename.isNotBlank()) params["sitename"] = sitename
            val json = post(params, retries, log)
                ?: return RegionFetchResult(result, total ?: 0, maxOf(0, page - 1), ok = false, error = "请求失败")
            if (total == null) {
                total = json.optInt("total", 0)
                if (total == 0) { log("  该区域无数据"); break }
                log("  共 $total 条记录")
            }
            val pageItems = json.optJSONArray("list") ?: JSONArray()
            for (i in 0 until pageItems.length()) result.add(pageItems.getJSONObject(i))
            log("  第 $page 页：${pageItems.length()} 条，累计 ${result.size} 条")
            if (result.size >= (total ?: 0) || pageItems.length() < 100) break
            page++
        }
        return RegionFetchResult(result, total ?: result.size, page, ok = true)
    }

    /** 兼容旧调用：返回列表（失败时返回已取到的部分）。 */
    fun fetchRegion(
        province: String, city: String, county: String, sitename: String = "",
        log: (String) -> Unit = {}, shouldStop: () -> Boolean = { false },
    ): List<JSONObject> = fetchRegionResult(province, city, county, sitename, log, shouldStop).items

    fun fetchSingle(province: String, city: String, county: String, sitename: String): JSONObject? {
        val list = fetchRegion(province, city, county, sitename)
        return list.firstOrNull { it.textOrEmpty("sitename").contains(sitename) }
            ?: list.firstOrNull { val n = it.textOrEmpty("sitename"); n.isNotBlank() && (sitename.contains(n) || n.contains(sitename)) }
            ?: list.firstOrNull()
    }

    fun fields(item: JSONObject): OfficialFields {
        val flags = Schedule.parseFlagsFromJson(item.optJSONArray("dayFlags"))
        val hours = Schedule.pickOfficialHours(item)
        return OfficialFields(
            province = item.textOrEmpty("province").trim(),
            city = item.textOrEmpty("cities").trim(),
            county = item.textOrEmpty("county").trim(),
            sitename = item.textOrEmpty("sitename").trim(),
            suffix = item.textOrEmpty("sitenameSuffix").trim(),
            zipcode = item.textOrEmpty("zipcode").trim(),
            address = item.textOrEmpty("address").trim(),
            jinrong = item.textOrEmpty("flagjr").ifBlank { "否" },
            phone = item.textOrEmpty("phone").trim(),
            time = Schedule.summarize(flags, hours),
            openDays = flags,
            openHours = hours,
        )
    }

    fun naturalKey(p: String?, c: String?, co: String?, name: String?): String =
        listOf(p, c, co, name).joinToString("|") { (it ?: "").trim() }

    data class ApplyStats(
        var total: Int = 0, var added: Int = 0, var updated: Int = 0,
        var unchanged: Int = 0, var missing: Int = 0,
    )

    /**
     * 将一次抓取结果写入数据库（单事务）。mode:
     *  - add：只补新增，不修改已有
     *  - smart：新增 + 仅更新有变化的字段（推荐）
     *  - full：smart + 把本区域本次未返回的存量网点标记“（疑似撤销）”（不删除，便于人工复核）
     * dryRun=true 时完整演练后回滚，不落库。
     */
    @Synchronized
    fun applyItems(
        db: SQLiteDatabase, items: List<JSONObject>, mode: String, dryRun: Boolean,
        scopeProvince: String, scopeCity: String = "", scopeCounty: String = "",
    ): ApplyStats {
        val stats = ApplyStats(total = items.size)
        if (items.isEmpty() || mode !in setOf("add", "smart", "full") ||
            Regions.isExcludedProvince(scopeProvince)) return stats
        val now = StampDb.nowIso()
        val today = LocalDate.now().toString()
        db.beginTransaction()
        try {
            val byKey = mutableMapOf<String, Long>()
            val byShort = mutableMapOf<String, Long>()
            val rows = mutableListOf<Pair<Long, Map<String, Any?>>>()
            val flagSelect = Schedule.DAY_COLUMNS.joinToString(", ")
            val sql = StringBuilder(
                "SELECT ID, Province, City, County, Sitename, ZipCode, Jinrong, Address, Phone, Time, SiteSuffix, " +
                    "UpdatedAt, OpenHours, $flagSelect FROM PostOfficeInformation WHERE DeletedAt IS NULL AND Province=?"
            )
            val args = mutableListOf(scopeProvince)
            if (scopeCity.isNotBlank()) { sql.append(" AND City=?"); args.add(scopeCity) }
            if (scopeCounty.isNotBlank()) { sql.append(" AND County=?"); args.add(scopeCounty) }
            db.rawQuery(sql.toString(), args.toTypedArray()).use { c ->
                while (c.moveToNext()) {
                    val id = c.getLong(0)
                    val p = c.getString(1); val ci = c.getString(2); val co = c.getString(3); val sn = c.getString(4)
                    val key = naturalKey(p, ci, co, sn)
                    byKey.putIfAbsent(key, id)
                    byShort.putIfAbsent("${(co ?: "").trim()}|${(sn ?: "").trim()}", id)
                    val flagValues: List<Int?> = Schedule.DAY_COLUMNS.indices.map { i ->
                        if (c.isNull(13 + i)) null else c.getInt(13 + i)
                    }
                    rows.add(id to mapOf(
                        "zipcode" to c.getString(5), "jinrong" to c.getString(6), "address" to c.getString(7),
                        "phone" to c.getString(8), "time" to c.getString(9), "site_suffix" to c.getString(10),
                        "updated_at" to c.getString(11), "open_hours" to c.getString(12),
                        "open_days" to flagValues,
                    ))
                }
            }
            val known = byKey.values.toSet()
            val columns = mapOf(
                "zipcode" to "ZipCode", "jinrong" to "Jinrong", "address" to "Address",
                "phone" to "Phone", "site_suffix" to "SiteSuffix",
            )
            for (item in items) {
                val f = fields(item)
                if (f.sitename.isBlank() || Regions.isExcludedProvince(f.province)) continue
                val key = naturalKey(f.province, f.city, f.county, f.sitename)
                var existingId = byKey[key]
                if (existingId == null) existingId = byShort["${f.county}|${f.sitename}"]
                if (existingId != null) {
                    if (mode == "add") { stats.unchanged++; continue }
                    val current = rows.firstOrNull { it.first == existingId }?.second ?: emptyMap()
                    val incoming = mapOf(
                        "zipcode" to f.zipcode, "jinrong" to f.jinrong, "address" to f.address,
                        "phone" to f.phone, "site_suffix" to f.suffix,
                    )
                    val cv = ContentValues()
                    var changed = false
                    incoming.forEach { (k, v) ->
                        val old = (current[k] as? String ?: "").trim()
                        if (v.isNotBlank() && v != old) {
                            cv.put(columns[k]!!, v); changed = true
                        }
                    }
                    val currentHours = (current["open_hours"] as? String ?: "").trim()
                    val effectiveHours = if (f.openHours.isNotBlank()) f.openHours else currentHours
                    if (f.openHours.isNotBlank() && f.openHours != currentHours) {
                        cv.put("OpenHours", f.openHours); changed = true
                    }
                    val oldTime = (current["time"] as? String ?: "").trim()
                    val currentFlags = current["open_days"] as? List<Int?> ?: Schedule.emptyFlags()
                    if (Schedule.flagsKnown(f.openDays)) {
                        if (f.openDays != currentFlags) {
                            f.openDays.forEachIndexed { i, flag ->
                                if (flag == null) cv.putNull(Schedule.DAY_COLUMNS[i]) else cv.put(Schedule.DAY_COLUMNS[i], flag)
                            }
                            changed = true
                        }
                        val summary = Schedule.summarize(f.openDays, effectiveHours)
                        if (summary.isNotBlank() && summary != oldTime) { cv.put("Time", summary); changed = true }
                    } else if (f.time.isNotBlank() && f.time != "未知" && f.time != oldTime) {
                        cv.put("Time", f.time); changed = true
                    }
                    if (changed) {
                        stats.updated++
                        if (!dryRun) {
                            cv.put("Update_time", today); cv.put("UpdatedAt", now)
                            db.update("PostOfficeInformation", cv, "ID=?", arrayOf(existingId.toString()))
                        }
                    } else stats.unchanged++
                } else {
                    stats.added++
                    if (dryRun) continue
                    val uid = StampDb.stableOfficeUid(f.province, f.city, f.county, f.sitename)
                    val cv = ContentValues().apply {
                        put("Province", f.province); put("City", f.city); put("County", f.county)
                        put("Sitename", f.sitename); put("ZipCode", f.zipcode.ifBlank { null })
                        put("Jinrong", f.jinrong.ifBlank { null }); put("Address", f.address.ifBlank { null })
                        put("Phone", f.phone.ifBlank { null }); put("Time", f.time)
                        put("SiteSuffix", f.suffix.ifBlank { null }); put("Update_time", today)
                        put("UID", uid); put("UpdatedAt", now); put("Favorite", 0)
                        if (f.openHours.isNotBlank()) put("OpenHours", f.openHours) else putNull("OpenHours")
                        f.openDays.forEachIndexed { i, flag ->
                            if (flag == null) putNull(Schedule.DAY_COLUMNS[i]) else put(Schedule.DAY_COLUMNS[i], flag)
                        }
                    }
                    val newId = db.insert("PostOfficeInformation", null, cv)
                    val pm = ContentValues().apply {
                        put("PostOfficeID", newId); put("Status_ri", 0); put("Status_jing", 0)
                        put("Update_time", today); put("UID", StampDb.stablePostmarkUid(uid)); put("PostOfficeUID", uid); put("UpdatedAt", now)
                    }
                    db.insertWithOnConflict("Postmark", null, pm, SQLiteDatabase.CONFLICT_REPLACE)
                }
            }
            if (mode == "full") {
                for (row in rows) {
                    if (row.first in known) continue
                    val suffix = ((row.second["site_suffix"] as? String) ?: "").trim()
                    if (suffix.contains(MISSING_MARK)) continue
                    stats.missing++
                    if (!dryRun) {
                        val newSuffix = if (suffix.isEmpty()) MISSING_MARK else suffix + MISSING_MARK
                        db.execSQL(
                            "UPDATE PostOfficeInformation SET SiteSuffix=?, Update_time=?, UpdatedAt=? WHERE ID=?",
                            arrayOf(newSuffix, today, now, row.first)
                        )
                    }
                }
            }
            if (!dryRun) db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
        return stats
    }

    /** 保留旧接口给“从官网导入新网点”对话框使用。 */
    fun importRegions(
        db: SQLiteDatabase, regions: List<Triple<String, String, String>>,
        log: (String) -> Unit, progress: (Int, Int) -> Unit, shouldStop: () -> Boolean,
    ): ImportStats {
        var imported = 0; var skipped = 0
        regions.forEachIndexed { index, (province, city, county) ->
            if (shouldStop()) { log("已停止导入。"); return@forEachIndexed }
            progress(index + 1, regions.size)
            log("[${index + 1}/${regions.size}] 查询：$province $city $county")
            val fetch = fetchRegionResult(province, city, county, log = log, shouldStop = shouldStop)
            if (!fetch.ok) { log("  抓取失败，已跳过"); skipped++; return@forEachIndexed }
            if (fetch.items.isEmpty()) { log("  未获取到数据"); return@forEachIndexed }
            val stats = applyItems(db, fetch.items, "add", false, province, city, county)
            imported += stats.added
            skipped += stats.unchanged
            log("  ✓ 新增 ${stats.added} 条，已存在 ${stats.unchanged} 条")
        }
        log("导入完成：新增 $imported 条，跳过 $skipped 条")
        return ImportStats(imported, skipped)
    }
}