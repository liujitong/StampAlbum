package com.liujitong.stampalbum.data

/** 全国 31 省网点完整性判定（全新库 / 缺省 / 升级后首次校验）。 */
object CoveragePolicy {
    const val META_NATIONAL_FILL = "national_fill_v1"

    fun missingProvinces(expected: List<String>, active: Set<String>): List<String> =
        expected.filter { it !in active }

    fun shouldAutoFill(
        expected: List<String>, active: Set<String>, totalOffices: Int, hasMarker: Boolean,
    ): Pair<Boolean, String> {
        if (totalOffices <= 0) return true to "全新数据库"
        val missing = missingProvinces(expected, active)
        if (missing.isNotEmpty()) {
            val preview = missing.take(5).joinToString("、") + if (missing.size > 5) "…" else ""
            return true to "缺少 ${missing.size} 个省份（$preview）"
        }
        if (!hasMarker) return true to "首次升级后校验全国网点完整性"
        return false to ""
    }
}