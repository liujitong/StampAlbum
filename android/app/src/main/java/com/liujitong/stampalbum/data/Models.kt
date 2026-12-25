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
    val note: String? = null,
    val jingInfo: String? = null,
    val jingCards: String? = null,
    val openDays: List<Int?> = Schedule.emptyFlags(),
    val openHours: String? = null,
    val favorite: Boolean = false,
) {
    val region: String
        get() = listOfNotNull(province, city, county).filter { it.isNotBlank() }.joinToString(" ")

    val isCompleted: Boolean get() = statusRi == 1 && (statusJing == 1 || statusJing == 2)
    val isPartial: Boolean get() = !isCompleted && (statusRi == 1 || statusJing == 1)
    val openHoursText: String get() = Schedule.normalizeHours(openHours)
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
    val jingCards: String? = null,
)

data class ImageRecord(
    val id: Long,
    val uid: String?,
    val bytes: ByteArray,
    val name: String? = null,
)

data class GalleryImage(
    val id: Long,
    val officeId: Long,
    val province: String?,
    val city: String?,
    val county: String?,
    val sitename: String?,
    val bitmap: Bitmap?,
    val name: String? = null,
    val suffix: String? = null,
) {
    val region: String
        get() = listOfNotNull(province, city, county).filter { it.isNotBlank() }.joinToString(" ")

    /** 统一三行戳卡文案：戳卡名称 / 网点全称 / 省·市·县。 */
    val caption: StampCaption
        get() = StampCaption.from(name, sitename, province, city, county, suffix)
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

data class ProvinceProgress(
    val province: String,
    val total: Int,
    val completed: Int,
    val partial: Int,
    val rate: Double,
)

data class Achievement(
    val key: String,
    val title: String,
    val description: String,
    val unlocked: Boolean,
    val icon: String,
    val category: String = "",
    val categoryLabel: String = "",
    val tier: Int = 1,
    val tierLabel: String = "铜",
    val points: Int = 10,
    val current: Double = 0.0,
    val target: Int = 1,
    val unit: String = "",
    val progress: Float = 0f,
    val secret: Boolean = false,
)

data class AchievementCategory(
    val key: String,
    val label: String,
    val icon: String,
    val total: Int,
    val unlocked: Int,
    val points: Int,
    val maxPoints: Int,
)

data class AchievementTier(val tier: Int, val label: String, val total: Int, val unlocked: Int)

data class AchievementLevel(
    val level: Int,
    val title: String,
    val points: Int,
    val threshold: Int,
    val nextPoints: Int,
    val nextTitle: String,
    val progress: Float,
)

data class AchievementSummary(
    val items: List<Achievement>,
    val total: Int,
    val unlocked: Int,
    val points: Int,
    val maxPoints: Int,
    val completion: Double,
    val level: AchievementLevel,
    val categories: List<AchievementCategory>,
    val tiers: List<AchievementTier>,
    val upcoming: List<Achievement>,
)

data class AchievementMetrics(
    val offices: Int = 0,
    val riDone: Int = 0,
    val jingDone: Int = 0,
    val completed: Int = 0,
    val partial: Int = 0,
    val totalCollected: Int = 0,
    val rate: Double = 0.0,
    val provinceLit: Int = 0,
    val provinceClear: Int = 0,
    val provinceMaxCollected: Int = 0,
    val cities: Int = 0,
    val counties: Int = 0,
    val cityMaxCollected: Int = 0,
    val namedImages: Int = 0,
    val jingScenes: Int = 0,
    val jingCards: Int = 0,
    val favorites: Int = 0,
    val images: Int = 0,
    val notes: Int = 0,
    val jingNotes: Int = 0,
    val triple: Int = 0,
    val activeDays: Int = 0,
    val nightEvents: Int = 0,
    val yearsActive: Int = 0,
    val backupLogs: Int = 0,
    val syncLogs: Int = 0,
    val streakLongest: Int = 0,
    val streakCurrent: Int = 0,
)

data class MonthActivity(val label: String, val days: Int, val events: Int)
data class DayActivity(val date: String, val count: Int)
data class CityRank(val province: String?, val city: String, val collected: Int, val total: Int)
data class ProvinceBucket(val label: String, val count: Int)

data class Coverage(
    val provincesTotal: Int,
    val provincesLit: Int,
    val provincesCleared: Int,
    val citiesTotal: Int,
    val citiesCollected: Int,
    val countiesTotal: Int,
    val countiesCollected: Int,
    val hoursKnown: Int,
    val scheduleKnown: Int,
    val offices: Int,
    val notes: Int,
    val favorites: Int,
)

data class StatsOverview(
    val completion: CompletionData,
    val postmark: PostmarkCounts,
    val provinces: List<ProvinceProgress>,
    val topCities: List<CityRank>,
    val provinceBuckets: List<ProvinceBucket>,
    val months: List<MonthActivity>,
    val heatmap: List<DayActivity>,
    val streakCurrent: Int,
    val streakLongest: Int,
    val activeDays: Int,
    val eventsTotal: Int,
    val achievements: AchievementSummary,
    val coverage: Coverage,
)

data class LogEntry(
    val id: Long,
    val category: String,
    val summary: String,
    val createdAt: String,
)

data class DashboardData(
    val counts: DbCounts,
    val completion: CompletionData,
    val postmark: PostmarkCounts,
    val provinces: List<ProvinceProgress>,
    val achievements: List<Achievement>,
    val logs: List<LogEntry>,
    val favorites: Int,
    val scheduleKnown: Int,
    val hoursKnown: Int,
    val achievementSummary: AchievementSummary? = null,
    val streakCurrent: Int = 0,
    val activeDays: Int = 0,
)
