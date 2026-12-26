package com.liujitong.stampalbum.data

/**
 * 成就引擎（安卓端，与 PC 端 achievements.py 保持同一套 key / 阈值 / 积分）。
 * 分级递进（铜/银/金/铂金/传说）、七大分类、积分等级体系、隐藏彩蛋。
 */
object AchievementEngine {
    val TIER_LABELS = mapOf(1 to "铜", 2 to "银", 3 to "金", 4 to "铂金", 5 to "传说")
    val TIER_POINTS = mapOf(1 to 10, 2 to 30, 3 to 80, 4 to 200, 5 to 500)
    val CATEGORIES = listOf(
        Triple("collection", "收集里程", "📮"),
        Triple("exploration", "地理足迹", "🗺️"),
        Triple("mastery", "集戳造诣", "🏅"),
        Triple("dedication", "坚持打卡", "🔥"),
        Triple("curation", "收藏整理", "📚"),
        Triple("secret", "隐藏彩蛋", "✨"),
        Triple("meta", "终极荣耀", "👑"),
    )
    private val CATEGORY_LABELS = CATEGORIES.associate { it.first to it.second }
    private val CATEGORY_ICONS = CATEGORIES.associate { it.first to it.third }
    private val LEVELS = listOf(
        0 to "初来乍到", 100 to "铜戳学徒", 300 to "银戳行者",
        700 to "金戳藏家", 1500 to "铂金大师", 3000 to "传说宗师",
    )
    private val META_CATEGORIES = listOf("collection", "exploration", "mastery", "dedication", "curation")

    fun levelInfo(points: Int): AchievementLevel {
        var idx = 0
        for (i in LEVELS.indices) if (points >= LEVELS[i].first) idx = i
        val threshold = LEVELS[idx].first
        val title = LEVELS[idx].second
        val nextPoints = if (idx + 1 < LEVELS.size) LEVELS[idx + 1].first else threshold
        val nextTitle = if (idx + 1 < LEVELS.size) LEVELS[idx + 1].second else title
        val span = nextPoints - threshold
        val progress = if (span > 0) ((points - threshold).toFloat() / span).coerceIn(0f, 1f) else 1f
        return AchievementLevel(idx + 1, title, points, threshold, nextPoints, nextTitle, progress)
    }

    private data class Spec(
        val key: String, val category: String, val tier: Int, val title: String, val desc: String,
        val metric: String, val target: Double, val unit: String, val icon: String, val secret: Boolean,
    )

    private val SPECS = listOf(
        Spec("first", "collection", 1, "第一枚邮戳", "集到第一枚日戳或景戳", "total_collected", 1.0, "枚", "📮", false),
        Spec("ri10", "collection", 1, "十戳入门", "收集 10 枚日戳", "ri_done", 10.0, "枚", "🔟", false),
        Spec("ri50", "collection", 2, "跑戳达人", "收集 50 枚日戳", "ri_done", 50.0, "枚", "🏃", false),
        Spec("ri100", "collection", 3, "百戳成册", "收集 100 枚日戳", "ri_done", 100.0, "枚", "💯", false),
        Spec("ri250", "collection", 3, "日戳行家", "收集 250 枚日戳", "ri_done", 250.0, "枚", "📖", false),
        Spec("ri500", "collection", 4, "日戳大师", "收集 500 枚日戳", "ri_done", 500.0, "枚", "🏆", false),
        Spec("ri1000", "collection", 5, "千戳不倦", "收集 1000 枚日戳", "ri_done", 1000.0, "枚", "👑", false),
        Spec("jing5", "collection", 1, "初遇风景", "收集 5 枚风景戳", "jing_done", 5.0, "枚", "🌄", false),
        Spec("jing10", "collection", 2, "寻景十枚", "收集 10 枚风景戳", "jing_done", 10.0, "枚", "🏞️", false),
        Spec("jing50", "collection", 3, "景戳猎手", "收集 50 枚风景戳", "jing_done", 50.0, "枚", "🎯", false),
        Spec("jing100", "collection", 4, "百景图", "收集 100 枚风景戳", "jing_done", 100.0, "枚", "🖼️", false),
        Spec("jing250", "collection", 5, "风景收藏家", "收集 250 枚风景戳", "jing_done", 250.0, "枚", "🗻", false),
        Spec("total50", "collection", 1, "半百收藏", "日戳与景戳合计 50 枚", "total_collected", 50.0, "枚", "📦", false),
        Spec("total200", "collection", 2, "两百戳藏", "日戳与景戳合计 200 枚", "total_collected", 200.0, "枚", "🎁", false),
        Spec("total500", "collection", 3, "五百戳藏", "日戳与景戳合计 500 枚", "total_collected", 500.0, "枚", "🧰", false),
        Spec("total1000", "collection", 4, "千戳藏家", "日戳与景戳合计 1000 枚", "total_collected", 1000.0, "枚", "💎", false),
        Spec("total2000", "collection", 5, "两千戳藏", "日戳与景戳合计 2000 枚", "total_collected", 2000.0, "枚", "🌌", false),
        Spec("province3", "exploration", 1, "点亮三省", "在 3 个省级行政区留下邮戳", "province_lit", 3.0, "省", "📍", false),
        Spec("province10", "exploration", 2, "十省足迹", "点亮 10 个省级行政区", "province_lit", 10.0, "省", "🧭", false),
        Spec("province20", "exploration", 3, "二十省", "点亮 20 个省级行政区", "province_lit", 20.0, "省", "🗺️", false),
        Spec("province30", "exploration", 4, "三十省", "点亮 30 个省级行政区", "province_lit", 30.0, "省", "🌏", false),
        Spec("province31", "exploration", 5, "走遍神州", "点亮中国大陆全部 31 个省级行政区", "province_lit", 31.0, "省", "🇨🇳", false),
        Spec("city5", "exploration", 1, "五城印记", "在 5 个城市盖过戳", "cities", 5.0, "城", "🏙️", false),
        Spec("city20", "exploration", 2, "二十城", "在 20 个城市盖过戳", "cities", 20.0, "城", "🌆", false),
        Spec("city50", "exploration", 3, "五十城", "在 50 个城市盖过戳", "cities", 50.0, "城", "🌃", false),
        Spec("city100", "exploration", 4, "百城巡礼", "在 100 个城市盖过戳", "cities", 100.0, "城", "🚆", false),
        Spec("city200", "exploration", 5, "两百城", "在 200 个城市盖过戳", "cities", 200.0, "城", "✈️", false),
        Spec("county5", "exploration", 1, "五县足迹", "在 5 个不同区县盖过戳", "counties", 5.0, "县", "📌", false),
        Spec("county20", "exploration", 2, "二十县", "在 20 个不同区县盖过戳", "counties", 20.0, "县", "📎", false),
        Spec("county50", "exploration", 3, "五十县", "在 50 个不同区县盖过戳", "counties", 50.0, "县", "🧷", false),
        Spec("county100", "exploration", 4, "百县", "在 100 个不同区县盖过戳", "counties", 100.0, "县", "🗂️", false),
        Spec("county300", "exploration", 5, "三百县", "在 300 个不同区县盖过戳", "counties", 300.0, "县", "🏛️", false),
        Spec("county500", "exploration", 5, "五百县", "在 500 个不同区县盖过戳", "counties", 500.0, "县", "🧱", false),
        Spec("province_max10", "exploration", 1, "一省十戳", "在同一个省份集到 10 个网点", "province_max_collected", 10.0, "个", "🏔️", false),
        Spec("province_max50", "exploration", 2, "一省五十戳", "在同一个省份集到 50 个网点", "province_max_collected", 50.0, "个", "🌲", false),
        Spec("province_max200", "exploration", 4, "一省两百戳", "在同一个省份集到 200 个网点", "province_max_collected", 200.0, "个", "🏞️", false),
        Spec("city_max10", "exploration", 2, "同城十戳", "在同一个城市集到 10 个网点", "city_max_collected", 10.0, "个", "🏘️", false),
        Spec("city_max50", "exploration", 3, "同城五十戳", "在同一个城市集到 50 个网点", "city_max_collected", 50.0, "个", "🏙️", false),
        Spec("clear1", "exploration", 2, "省域大满贯", "完整集齐任意一个省的日戳与景戳", "province_clear", 1.0, "省", "🎖️", false),
        Spec("clear3", "exploration", 3, "三省通关", "完整集齐 3 个省份", "province_clear", 3.0, "省", "🥉", false),
        Spec("clear5", "exploration", 4, "五省通关", "完整集齐 5 个省份", "province_clear", 5.0, "省", "🥈", false),
        Spec("clear10", "exploration", 5, "十省通关", "完整集齐 10 个省份", "province_clear", 10.0, "省", "🥇", false),
        Spec("double10", "mastery", 1, "双戳十局", "10 个网点日戳+景戳（或本局无景戳）均已完成", "completed", 10.0, "局", "✌️", false),
        Spec("double50", "mastery", 2, "双戳五十", "完成 50 个网点", "completed", 50.0, "局", "🤝", false),
        Spec("double100", "mastery", 3, "百局双戳", "完成 100 个网点", "completed", 100.0, "局", "🏅", false),
        Spec("double300", "mastery", 4, "双戳三百", "完成 300 个网点", "completed", 300.0, "局", "🎽", false),
        Spec("double500", "mastery", 5, "双戳五百", "完成 500 个网点", "completed", 500.0, "局", "🏆", false),
        Spec("rate10", "mastery", 1, "初成规模", "综合完成率达到 10%", "rate", 10.0, "%", "🌱", false),
        Spec("rate25", "mastery", 2, "四分之一版图", "综合完成率达到 25%", "rate", 25.0, "%", "🌿", false),
        Spec("rate50", "mastery", 3, "半壁江山", "综合完成率达到 50%", "rate", 50.0, "%", "🌳", false),
        Spec("rate75", "mastery", 4, "功成大半", "综合完成率达到 75%", "rate", 75.0, "%", "🌲", false),
        Spec("rate90", "mastery", 5, "九成圆满", "综合完成率达到 90%", "rate", 90.0, "%", "🌟", false),
        Spec("rate100", "mastery", 5, "完美收官", "综合完成率达到 100%", "rate", 100.0, "%", "💫", false),
        Spec("days7", "dedication", 1, "一周不辍", "累计 7 天有跑戳或操作记录", "active_days", 7.0, "天", "📅", false),
        Spec("days30", "dedication", 2, "满月坚持", "累计 30 天有记录", "active_days", 30.0, "天", "🗓️", false),
        Spec("days100", "dedication", 3, "百日集戳", "累计 100 天有记录", "active_days", 100.0, "天", "📆", false),
        Spec("days365", "dedication", 4, "一年之约", "累计 365 天有记录", "active_days", 365.0, "天", "🎆", false),
        Spec("streak3", "dedication", 1, "三日连击", "连续 3 天有记录", "streak_longest", 3.0, "天", "⚡", false),
        Spec("streak7", "dedication", 2, "七日连击", "连续 7 天有记录", "streak_longest", 7.0, "天", "🔥", false),
        Spec("streak30", "dedication", 3, "月度全勤", "连续 30 天有记录", "streak_longest", 30.0, "天", "🌠", false),
        Spec("streak100", "dedication", 4, "百日连击", "连续 100 天有记录", "streak_longest", 100.0, "天", "☄️", false),
        Spec("fav5", "curation", 1, "心头好", "收藏 5 个想去的网点", "favorites", 5.0, "个", "⭐", false),
        Spec("fav20", "curation", 2, "心之所向", "收藏 20 个网点", "favorites", 20.0, "个", "💛", false),
        Spec("fav50", "curation", 3, "愿望清单", "收藏 50 个网点", "favorites", 50.0, "个", "📝", false),
        Spec("gallery10", "curation", 1, "戳卡收藏家", "上传 10 张戳卡图片", "images", 10.0, "张", "📷", false),
        Spec("gallery50", "curation", 2, "影像五十", "上传 50 张戳卡图片", "images", 50.0, "张", "🎞️", false),
        Spec("gallery100", "curation", 3, "百图藏册", "上传 100 张戳卡图片", "images", 100.0, "张", "🖼️", false),
        Spec("gallery300", "curation", 4, "影像博物馆", "上传 300 张戳卡图片", "images", 300.0, "张", "🏛️", false),
        Spec("note10", "curation", 1, "注解十枚", "为 10 个邮戳写下备注", "notes", 10.0, "枚", "✍️", false),
        Spec("note50", "curation", 2, "笔墨五十", "为 50 个邮戳写下备注", "notes", 50.0, "枚", "🖋️", false),
        Spec("note100", "curation", 3, "邮戳手记", "为 100 个邮戳写下备注", "notes", 100.0, "枚", "📔", false),
        Spec("jinginfo10", "curation", 1, "景戳有记", "记录 10 枚风景戳的图案信息", "jing_notes", 10.0, "枚", "🏞️", false),
        Spec("jinginfo50", "curation", 2, "景戳图鉴", "记录 50 枚风景戳的图案信息", "jing_notes", 50.0, "枚", "📗", false),
        Spec("jingscene25", "curation", 2, "景图图鉴", "累计记录 25 种风景戳图案", "jing_scenes", 25.0, "种", "🏞️", false),
        Spec("jingscene100", "curation", 3, "百景入册", "累计记录 100 种风景戳图案", "jing_scenes", 100.0, "种", "🌄", false),
        Spec("cardname10", "curation", 3, "戳卡有名", "为 10 种景图选择对应戳卡图片", "jing_cards", 10.0, "种", "🏷️", false),
        Spec("namedimg20", "curation", 4, "名归其位", "为 20 张上传图片设置自定义名称", "named_images", 20.0, "张", "📝", false),
        Spec("backup1", "curation", 1, "未雨绸缪", "完成 1 次数据库备份", "backup_logs", 1.0, "次", "💾", false),
        Spec("backup5", "curation", 2, "备份习惯", "完成 5 次数据库备份", "backup_logs", 5.0, "次", "🧳", false),
        Spec("sync5", "curation", 1, "同步达人", "完成 5 次多端同步或局域网互传", "sync_logs", 5.0, "次", "🔄", false),
        Spec("sync20", "curation", 2, "多端协同", "完成 20 次多端同步或局域网互传", "sync_logs", 20.0, "次", "📡", false),
        Spec("triple1", "curation", 2, "三全其美", "同一网点同时集齐日戳、景戳与戳卡图片", "triple", 1.0, "局", "🎨", false),
        Spec("secret_night", "secret", 2, "深夜邮差", "在凌晨 0 点到 6 点之间留下过操作记录", "night_events", 1.0, "次", "🌙", true),
        Spec("secret_years", "secret", 3, "时光收藏家", "在至少 2 个不同年份留下过记录", "years_active", 2.0, "年", "⏳", true),
        Spec("secret_streak7_end", "secret", 2, "收官不辍", "当前连续打卡达到 7 天", "streak_current", 7.0, "天", "🏁", true),
    )

    private fun metricValue(m: AchievementMetrics, name: String): Double = when (name) {
        "total_collected" -> m.totalCollected.toDouble()
        "ri_done" -> m.riDone.toDouble()
        "jing_done" -> m.jingDone.toDouble()
        "completed" -> m.completed.toDouble()
        "rate" -> m.rate
        "province_lit" -> m.provinceLit.toDouble()
        "province_clear" -> m.provinceClear.toDouble()
        "province_max_collected" -> m.provinceMaxCollected.toDouble()
        "cities" -> m.cities.toDouble()
        "counties" -> m.counties.toDouble()
        "city_max_collected" -> m.cityMaxCollected.toDouble()
        "favorites" -> m.favorites.toDouble()
        "images" -> m.images.toDouble()
        "notes" -> m.notes.toDouble()
        "jing_notes" -> m.jingNotes.toDouble()
        "jing_scenes" -> m.jingScenes.toDouble()
        "jing_cards" -> m.jingCards.toDouble()
        "named_images" -> m.namedImages.toDouble()
        "triple" -> m.triple.toDouble()
        "active_days" -> m.activeDays.toDouble()
        "streak_longest" -> m.streakLongest.toDouble()
        "streak_current" -> m.streakCurrent.toDouble()
        "night_events" -> m.nightEvents.toDouble()
        "years_active" -> m.yearsActive.toDouble()
        "backup_logs" -> m.backupLogs.toDouble()
        "sync_logs" -> m.syncLogs.toDouble()
        else -> 0.0
    }

    private fun make(
        key: String, category: String, tier: Int, title: String, desc: String,
        currentRaw: Double, targetRaw: Double, unit: String, icon: String, secret: Boolean,
    ): Achievement {
        val current = if (unit == "%") (Math.round(currentRaw * 10.0) / 10.0) else currentRaw.toInt().toDouble()
        val target = targetRaw.toInt()
        val unlocked = current >= target
        return Achievement(
            key = key, title = title, description = desc, unlocked = unlocked, icon = icon,
            category = category, categoryLabel = CATEGORY_LABELS[category] ?: category,
            tier = tier, tierLabel = TIER_LABELS[tier] ?: "铜", points = TIER_POINTS[tier] ?: 10,
            current = current, target = target, unit = unit,
            progress = if (target > 0) (current / target).coerceIn(0.0, 1.0).toFloat() else 0f,
            secret = secret,
        )
    }

    fun compute(m: AchievementMetrics): AchievementSummary {
        val items = mutableListOf<Achievement>()
        for (s in SPECS) {
            items.add(make(s.key, s.category, s.tier, s.title, s.desc, metricValue(m, s.metric), s.target, s.unit, s.icon, s.secret))
        }
        val base = items.toList()
        val unlockedBase = base.count { it.unlocked }
        val byCategory = base.groupBy { it.category }
        fun catUnlocked(key: String) = byCategory[key]?.count { it.unlocked } ?: 0

        items.add(make("meta10", "meta", 2, "小有成就", "累计解锁 10 项成就", unlockedBase.toDouble(), 10.0, "项", "🎖️", false))
        items.add(make("meta25", "meta", 3, "成就猎人", "累计解锁 25 项成就", unlockedBase.toDouble(), 25.0, "项", "🏹", false))
        items.add(make("meta40", "meta", 4, "荣誉满墙", "累计解锁 40 项成就", unlockedBase.toDouble(), 40.0, "项", "🏛️", false))
        items.add(make("meta55", "meta", 5, "成就大师", "累计解锁 55 项成就", unlockedBase.toDouble(), 55.0, "项", "💠", false))
        val allRound = META_CATEGORIES.count { catUnlocked(it) > 0 }
        items.add(make("meta_allround", "meta", 3, "全能藏家", "五个核心分类各至少解锁 1 项成就", allRound.toDouble(), 5.0, "类", "🧩", false))
        val balanced = META_CATEGORIES.count { c ->
            val group = byCategory[c]
            group != null && group.isNotEmpty() && group.count { it.unlocked }.toDouble() / group.size >= 0.5
        }
        items.add(make("meta_balanced", "meta", 5, "六边形藏家", "五个核心分类的成就完成率均达到 50%", balanced.toDouble(), 5.0, "类", "🛡️", false))
        items.add(make("meta_all", "meta", 5, "全成就达成", "解锁全部基础成就", unlockedBase.toDouble(), base.size.toDouble(), "项", "👑", false))

        val total = items.size
        val unlocked = items.count { it.unlocked }
        val points = items.filter { it.unlocked }.sumOf { it.points }
        val maxPoints = items.sumOf { it.points }
        val categories = CATEGORIES.mapNotNull { (ckey, label, icon) ->
            val group = items.filter { it.category == ckey }
            if (group.isEmpty()) null else AchievementCategory(
                ckey, label, icon, group.size, group.count { it.unlocked },
                group.filter { it.unlocked }.sumOf { it.points }, group.sumOf { it.points },
            )
        }
        val tiers = (1..5).map { tier ->
            val group = items.filter { it.tier == tier }
            AchievementTier(tier, TIER_LABELS[tier] ?: "", group.size, group.count { it.unlocked })
        }
        val upcoming = items.filter { !it.unlocked }
            .sortedWith(compareByDescending<Achievement> { it.progress }.thenBy { it.tier })
            .take(6)
        return AchievementSummary(
            items = items, total = total, unlocked = unlocked, points = points, maxPoints = maxPoints,
            completion = if (total > 0) unlocked * 100.0 / total else 0.0,
            level = levelInfo(points), categories = categories, tiers = tiers, upcoming = upcoming,
        )
    }
}
