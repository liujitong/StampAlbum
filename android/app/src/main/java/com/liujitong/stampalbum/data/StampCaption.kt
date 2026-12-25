package com.liujitong.stampalbum.data

/**
 * 戳卡展示的统一三行文案，PC 与安卓保持一致：
 * 1. 戳卡名称（图片自定义名称，未命名时为「未命名戳卡」）
 * 2. 网点全称（Sitename，非空时附带 SiteSuffix，如「（暂停）」）
 * 3. 省·市·县（保留全部非空行政区划，用「·」连接）
 *
 * 界面层不得对任何一行做省略号截断，应按可用宽度自动换行并撑高。
 */
data class StampCaption(
    val cardName: String,
    val officeName: String,
    val region: String,
) {
    val lines: List<String> get() = listOf(cardName, officeName, region)

    fun asText(): String = lines.joinToString(" / ")

    companion object {
        const val UNNAMED_CARD = "未命名戳卡"
        const val UNKNOWN_OFFICE = "未知网点"
        const val UNKNOWN_REGION = "未知地区"
        const val REGION_SEPARATOR = "·"

        private fun clean(value: String?): String = value?.trim().orEmpty()

        fun formatRegion(province: String?, city: String?, county: String?): String {
            val parts = listOf(province, city, county).map(::clean).filter { it.isNotEmpty() }
            return if (parts.isEmpty()) UNKNOWN_REGION else parts.joinToString(REGION_SEPARATOR)
        }

        fun formatOfficeName(sitename: String?, suffix: String? = null): String {
            val site = clean(sitename)
            if (site.isEmpty()) return UNKNOWN_OFFICE
            val tail = clean(suffix)
            return if (tail.isNotEmpty() && !site.contains(tail)) site + tail else site
        }

        fun from(
            name: String? = null,
            sitename: String? = null,
            province: String? = null,
            city: String? = null,
            county: String? = null,
            suffix: String? = null,
        ): StampCaption = StampCaption(
            cardName = clean(name).ifEmpty { UNNAMED_CARD },
            officeName = formatOfficeName(sitename, suffix),
            region = formatRegion(province, city, county),
        )
    }
}