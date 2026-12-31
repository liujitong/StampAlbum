package com.liujitong.stampalbum.data

import org.json.JSONArray
import org.json.JSONObject

/** 营业日程：周一到周日营业标记（1 营业 / 0 休息 / null 未知）与营业时间解析。 */
object Schedule {
    val DAY_LABELS = listOf("周一", "周二", "周三", "周四", "周五", "周六", "周日")
    val DAY_COLUMNS = listOf("OpenMon", "OpenTue", "OpenWed", "OpenThu", "OpenFri", "OpenSat", "OpenSun")
    private val DAY_CHAR = mapOf(
        '一' to 0, '二' to 1, '三' to 2, '四' to 3, '五' to 4, '六' to 5, '日' to 6, '天' to 6,
    )
    private val EXPLICIT_RE = Regex("周([一二三四五六日天])\\s*(营业|不营业|休息|开放|关闭)")
    private val TIME_RE = Regex("\\d{1,2}[:：]\\d{2}.*")

    fun emptyFlags(): List<Int?> = List(7) { null }

    fun normalizeFlags(raw: List<*>?): List<Int?> {
        if (raw == null) return emptyFlags()
        val result = MutableList<Int?>(7) { null }
        for (i in 0 until minOf(7, raw.size)) {
            val value = raw[i] ?: continue
            result[i] = when (value) {
                is Boolean -> if (value) 1 else 0
                is Number -> if (value.toInt() != 0) 1 else 0
                is String -> when (value.trim().lowercase()) {
                    "1", "true", "yes", "营业", "开放" -> 1
                    "0", "false", "no", "不营业", "休息", "关闭" -> 0
                    else -> null
                }
                else -> null
            }
        }
        return result
    }

    fun parseFlagsFromJson(array: JSONArray?): List<Int?> {
        if (array == null) return emptyFlags()
        val list = mutableListOf<Any?>()
        for (i in 0 until minOf(7, array.length())) list.add(array.opt(i))
        return normalizeFlags(list)
    }

    fun parseFlagsFromText(text: String?): List<Int?> {
        val flags = MutableList<Int?>(7) { null }
        if (text.isNullOrBlank()) return flags
        EXPLICIT_RE.findAll(text).forEach { match ->
            val index = DAY_CHAR[match.groupValues[1][0]] ?: return@forEach
            val action = match.groupValues[2]
            flags[index] = if (action in listOf("不营业", "休息", "关闭")) 0 else 1
        }
        return flags
    }

    fun flagsKnown(flags: List<Int?>): Boolean = flags.any { it != null }

    fun legacyText(flags: List<Int?>): String {
        if (!flagsKnown(flags)) return "未知"
        return DAY_LABELS.indices.mapNotNull { i ->
            flags.getOrNull(i)?.let { DAY_LABELS[i] + if (it == 1) "营业" else "不营业" }
        }.joinToString("；").ifBlank { "未知" }
    }

    fun daysLabel(flags: List<Int?>): String {
        val opened = flags.indices.filter { flags[it] == 1 }
        if (opened.size == 7) return "每天"
        if (opened.isEmpty()) return "暂不营业"
        val ranges = mutableListOf<String>()
        var start = opened[0]
        var prev = opened[0]
        for (index in opened.drop(1) + listOf(-1)) {
            if (index >= 0 && index == prev + 1) {
                prev = index
                continue
            }
            when {
                prev - start >= 2 -> ranges.add("${DAY_LABELS[start]}至${DAY_LABELS[prev]}")
                prev == start -> ranges.add(DAY_LABELS[start])
                else -> { ranges.add(DAY_LABELS[start]); ranges.add(DAY_LABELS[prev]) }
            }
            if (index >= 0) {
                start = index
                prev = index
            }
        }
        return ranges.joinToString("、")
    }

    fun normalizeHours(text: String?): String = (text ?: "").trim().replace(Regex("\\s+"), " ").take(200)

    private fun timePart(hours: String): String = TIME_RE.find(hours)?.value?.trim() ?: hours

    fun summarize(flags: List<Int?>, hours: String = ""): String {
        val cleanHours = normalizeHours(hours)
        return if (flagsKnown(flags)) {
            val label = daysLabel(flags)
            if (cleanHours.isBlank()) label else "$label ${timePart(cleanHours)}".trim()
        } else cleanHours.ifBlank { "未知" }
    }

    fun pickOfficialHours(item: JSONObject): String {
        val open = normalizeHours(item.textOrEmpty("opentime"))
        if (open.isNotBlank()) return open
        val today = normalizeHours(item.textOrEmpty("todayTime"))
        if (today.isNotBlank()) return today
        val legacy = normalizeHours(item.textOrEmpty("yytime"))
        return if (legacy.isNotBlank() && legacy !in listOf("00:00", "00:00-00:00")) legacy else ""
    }

    fun formatHoursNote(hours: String?): String = normalizeHours(hours).ifBlank { "官网暂未公布" }

    fun dayStateLabel(flag: Int?): String = when (flag) {
        1 -> "营业"
        0 -> "休息"
        else -> "未知"
    }
}