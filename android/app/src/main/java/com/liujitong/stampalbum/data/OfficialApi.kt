package com.liujitong.stampalbum.data

import android.content.ContentValues
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.time.LocalDate

data class OfficialFields(
    val province: String, val city: String, val county: String, val sitename: String,
    val suffix: String, val zipcode: String, val address: String,
    val jinrong: String, val phone: String, val time: String,
)

data class ImportStats(val imported: Int, val skipped: Int)

object OfficialApi {
    private const val API = "https://iframe.chinapost.com.cn/api/institutionalsite/findlist.do"
    private val weekdays = listOf("周一", "周二", "周三", "周四", "周五", "周六", "周日")

    private fun post(params: Map<String, String>): JSONObject? {
        val connection = URL(API).openConnection() as HttpURLConnection
        return try {
            connection.requestMethod = "POST"
            connection.connectTimeout = 15000
            connection.readTimeout = 20000
            connection.doOutput = true
            connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14)")
            connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
            connection.setRequestProperty(
                "Referer",
                "https://iframe.chinapost.com.cn/jsp/type/institutionalsite/SiteSearchJTApi.jsp?community=ChinaPostJT"
            )
            val body = params.entries.joinToString("&") { (k, v) ->
                URLEncoder.encode(k, "UTF-8") + "=" + URLEncoder.encode(v, "UTF-8")
            }
            connection.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = connection.responseCode
            if (code !in 200..299) return null
            val reader: BufferedReader = connection.inputStream.bufferedReader(Charsets.UTF_8)
            val text = reader.use { it.readText() }
            JSONObject(text)
        } catch (e: Exception) {
            null
        } finally {
            connection.disconnect()
        }
    }

    fun businessHours(flags: JSONArray?): String {
        if (flags == null || flags.length() != 7) return "未知"
        return weekdays.mapIndexed { index, day ->
            day + if (flags.optBoolean(index)) "营业" else "不营业"
        }.joinToString("；")
    }

    fun fetchRegion(
        province: String, city: String, county: String, sitename: String = "",
        log: (String) -> Unit = {}, shouldStop: () -> Boolean = { false },
    ): List<JSONObject> {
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
            val json = post(params)
            if (json == null) { log("  请求失败"); break }
            if (json.optInt("code", -1) != 0 || !json.optBoolean("success")) {
                log("  API错误: " + json.optString("msg", json.toString())); break
            }
            if (total == null) {
                total = json.optInt("total", 0)
                if (total == 0) { log("  该区县无数据"); break }
                log("  共 $total 条记录")
            }
            val pageItems = json.optJSONArray("list") ?: JSONArray()
            for (i in 0 until pageItems.length()) result.add(pageItems.getJSONObject(i))
            log("  第 $page 页: ${pageItems.length()} 条，累计 ${result.size} 条")
            if (result.size >= (total ?: 0) || pageItems.length() < 100) break
            page++
            Thread.sleep(300)
        }
        return result
    }

    fun fetchSingle(province: String, city: String, county: String, sitename: String): JSONObject? {
        val list = fetchRegion(province, city, county, sitename)
        return list.firstOrNull {
            val name = it.optString("sitename")
            name.contains(sitename) || sitename.contains(name)
        }
    }

    fun fields(item: JSONObject): OfficialFields = OfficialFields(
        province = item.optString("province"),
        city = item.optString("cities"),
        county = item.optString("county"),
        sitename = item.optString("sitename"),
        suffix = item.optString("sitenameSuffix"),
        zipcode = item.optString("zipcode"),
        address = item.optString("address"),
        jinrong = item.optString("flagjr").ifBlank { "否" },
        phone = item.optString("phone"),
        time = businessHours(item.optJSONArray("dayFlags")),
    )

    fun importRegions(
        db: android.database.sqlite.SQLiteDatabase,
        regions: List<Triple<String, String, String>>,
        log: (String) -> Unit,
        progress: (Int, Int) -> Unit,
        shouldStop: () -> Boolean,
    ): ImportStats {
        val existing = mutableSetOf<String>()
        db.rawQuery(
            "SELECT DISTINCT County FROM PostOfficeInformation WHERE DeletedAt IS NULL AND County IS NOT NULL AND County != ''",
            null
        ).use { c -> while (c.moveToNext()) c.getString(0)?.let(existing::add) }
        var imported = 0; var skipped = 0
        val today = LocalDate.now().toString()
        for (index in regions.indices) {
            if (shouldStop()) { log("\n已停止导入。"); break }
            val (province, city, county) = regions[index]
            progress(index + 1, regions.size)
            log("\n[${index + 1}/${regions.size}] 查询: $province $city $county")
            if (county.isNotBlank() && county in existing) {
                log("  ⚠ 跳过：县 '$county' 已存在于系统中"); skipped++
                continue
            }
            val data = fetchRegion(province, city, county, log = log, shouldStop = shouldStop)
            if (data.isEmpty()) { log("  未获取到数据"); continue }
            var added = 0
            data.forEach { item ->
                val itemCounty = item.optString("county")
                if (itemCounty.isNotBlank() && itemCounty in existing) {
                    log("  ⚠ 跳过县 '$itemCounty'：已存在"); skipped++
                    return@forEach
                }
                val values = ContentValues().apply {
                    put("Province", item.optString("province").ifBlank { null })
                    put("City", item.optString("cities").ifBlank { null })
                    put("County", itemCounty.ifBlank { null })
                    put("Sitename", item.optString("sitename").ifBlank { null })
                    put("ZipCode", item.optString("zipcode").ifBlank { null })
                    put("Jinrong", item.optString("flagjr").ifBlank { null })
                    put("Address", item.optString("address").ifBlank { null })
                    put("Phone", item.optString("phone").ifBlank { null })
                    put("Time", businessHours(item.optJSONArray("dayFlags")))
                    put("SiteSuffix", item.optString("sitenameSuffix").ifBlank { null })
                    put("Update_time", today); put("UID", StampDb.uuid()); put("UpdatedAt", StampDb.nowIso())
                }
                if (db.insert("PostOfficeInformation", null, values) > 0) {
                    imported++; added++
                    if (itemCounty.isNotBlank()) existing.add(itemCounty)
                }
            }
            if (added > 0) log("  ✓ 成功导入 $added 条网点数据")
            else log("  所有数据均已存在，无需导入")
            Thread.sleep(300)
        }
        log("\n========== 导入完成 ==========")
        log("共导入 $imported 条新网点数据")
        if (skipped > 0) log("跳过 $skipped 条（县已存在）")
        return ImportStats(imported, skipped)
    }
}