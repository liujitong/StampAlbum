package com.liujitong.stampalbum.data

import org.json.JSONObject

/**
 * Android / org.json 的 `optString(key)` 在遇到 JSON `null` 时会返回字面量 `"null"`，
 * 而不是空字符串。所有来自电脑快照、同步包、官网接口和更新接口的文本字段都应通过
 * 下面的辅助方法读取，避免把 "null" 写进数据库或界面。
 */
fun JSONObject.textOrNull(key: String): String? =
    if (!has(key) || isNull(key)) null else optString(key)

fun JSONObject.textOrEmpty(key: String): String = textOrNull(key) ?: ""

/** 清理旧版本因 `optString(null)` 误写进数据库的字面量 "null"（仅匹配整个字段值）。 */
fun cleanNullLiteral(value: String?): String? {
    if (value == null) return null
    return if (value.trim().equals("null", ignoreCase = true)) null else value
}
