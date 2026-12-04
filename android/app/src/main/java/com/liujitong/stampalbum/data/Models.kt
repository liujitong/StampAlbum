package com.liujitong.stampalbum.data

import android.graphics.Bitmap

data class Office(
    val id: Long,
    val uid: String,
    val province: String?,
    val city: String?,
    val county: String?,
    val sitename: String?,
    val zipcode: String?,
    val jinrong: String?,
    val address: String?,
    val phone: String?,
    val time: String?,
    val suffix: String?,
    val updateTime: String?,
    val updatedAt: String?,
    val deletedAt: String?,
    val statusRi: Int = 0,
    val statusJing: Int = 0,
) {
    val region: String
        get() = listOfNotNull(province, city, county).filter { it.isNotBlank() }.joinToString(" ")
}

data class Postmark(
    val officeId: Long,
    val uid: String?,
    val statusRi: Int,
    val statusJing: Int,
    val note: String?,
    val jingInfo: String?,
    val updatedAt: String?,
    val officeUid: String? = null,
)

data class ImageRecord(
    val id: Long,
    val uid: String?,
    val bytes: ByteArray,
)

data class GalleryImage(
    val id: Long,
    val officeId: Long,
    val province: String?,
    val city: String?,
    val county: String?,
    val sitename: String?,
    val bitmap: Bitmap?,
) {
    val region: String
        get() = listOfNotNull(province, city, county).filter { it.isNotBlank() }.joinToString(" ")
}

data class CompletionRow(
    val id: Long,
    val province: String?,
    val city: String?,
    val county: String?,
    val sitename: String?,
    val statusRi: Int,
    val statusJing: Int,
)

data class CompletionData(
    val rows: List<CompletionRow>,
    val total: Int,
    val completed: Int,
    val partial: Int,
    val notCompleted: Int,
    val rate: Double,
)

data class RiRow(val id: Long, val province: String?, val city: String?, val county: String?, val sitename: String?)
data class JingRow(
    val id: Long, val province: String?, val city: String?, val county: String?,
    val sitename: String?, val jingInfo: String?,
)
data class TodoRow(
    val id: Long, val province: String?, val city: String?, val county: String?,
    val sitename: String?, val riText: String, val jingText: String,
)

data class PostmarkCounts(
    val riDone: Int, val riTodo: Int,
    val jingDone: Int, val jingTodo: Int, val jingNone: Int,
)

data class DbCounts(val offices: Int, val postmarks: Int, val images: Int)