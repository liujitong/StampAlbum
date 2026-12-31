package com.liujitong.stampalbum.data

import android.content.Context
import org.json.JSONObject

/** 仅用于省/市下拉与官网更新任务的静态行政区划名称。 */
data class RegionCity(val name: String)
data class RegionProvince(val name: String, val cities: List<RegionCity>)

object Regions {
    @Volatile private var cached: List<RegionProvince>? = null
    private val excludedKeys = setOf("台湾", "香港", "澳门")

    /** 港澳台（含简称/全称）不属于中国邮政网点范围。 */
    fun isExcludedProvince(name: String?): Boolean {
        val text = name?.replace(Regex("\\s+"), "")?.trim().orEmpty()
        if (text.isEmpty()) return false
        var key = text
        for (suffix in listOf("特别行政区", "自治区", "省", "市")) {
            if (text.endsWith(suffix) && text.length > suffix.length) {
                key = text.dropLast(suffix.length)
                break
            }
        }
        return key in excludedKeys
    }

    fun provinces(context: Context): List<RegionProvince> {
        cached?.let { return it }
        val text = runCatching {
            context.applicationContext.assets.open("china_regions.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
        }.getOrNull() ?: return emptyList()
        val list = runCatching {
            val root = JSONObject(text)
            val arr = root.optJSONArray("provinces") ?: return@runCatching emptyList()
            val out = mutableListOf<RegionProvince>()
            for (i in 0 until arr.length()) {
                val p = arr.optJSONObject(i) ?: continue
                val name = p.textOrEmpty("name").trim()
                if (name.isBlank() || isExcludedProvince(name)) continue
                val cities = mutableListOf<RegionCity>()
                val cityArr = p.optJSONArray("cities")
                if (cityArr != null) for (j in 0 until cityArr.length()) {
                    val c = cityArr.optJSONObject(j) ?: continue
                    val cityName = c.textOrEmpty("name").trim()
                    if (cityName.isNotBlank()) cities.add(RegionCity(cityName))
                }
                out.add(RegionProvince(name, cities))
            }
            out
        }.getOrElse { emptyList() }
        cached = list
        return list
    }
}
