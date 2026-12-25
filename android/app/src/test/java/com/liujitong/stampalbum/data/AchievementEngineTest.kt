package com.liujitong.stampalbum.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AchievementEngineTest {

    @Test fun defaultMetricsProduceFullCatalog() {
        val summary = AchievementEngine.compute(AchievementMetrics())
        assertEquals(92, summary.total)
        assertEquals(0, summary.unlocked)
        assertEquals(7, summary.categories.size)
        assertEquals(5, summary.tiers.size)
        assertEquals(summary.total, summary.categories.sumOf { it.total })
        assertEquals(summary.total, summary.tiers.sumOf { it.total })
        assertTrue(summary.items.any { it.key == "first" })
        assertTrue(summary.items.any { it.key == "meta_all" })
        assertEquals(0, summary.points)
        assertEquals(1, summary.level.level)
        assertEquals(6, summary.upcoming.size)
        assertTrue(summary.items.first { it.key == "secret_night" }.secret)
        assertFalse(summary.items.first { it.key == "first" }.secret)
    }

    @Test fun richMetricsUnlockTieredAchievementsAndMeta() {
        val metrics = AchievementMetrics(
            offices = 200, riDone = 60, jingDone = 12, completed = 55, partial = 20,
            totalCollected = 72, rate = 27.5,
            provinceLit = 4, provinceClear = 1, provinceMaxCollected = 20,
            cities = 8, counties = 15, cityMaxCollected = 6,
            namedImages = 5, jingScenes = 10, jingCards = 2, favorites = 6, images = 12, notes = 11, jingNotes = 10, triple = 1,
            activeDays = 31, nightEvents = 2, yearsActive = 2, backupLogs = 2, syncLogs = 6,
            streakLongest = 7, streakCurrent = 3,
        )
        val summary = AchievementEngine.compute(metrics)
        val items = summary.items.associateBy { it.key }
        assertTrue(items["first"]!!.unlocked)
        assertTrue(items["ri50"]!!.unlocked)
        assertFalse(items["ri100"]!!.unlocked)
        assertEquals(60.0, items["ri50"]!!.current, 0.001)
        assertTrue(items["province3"]!!.unlocked)
        assertTrue(items["clear1"]!!.unlocked)
        assertTrue(items["county5"]!!.unlocked)
        assertFalse(items["county20"]!!.unlocked)
        assertTrue(items["streak7"]!!.unlocked)
        assertTrue(items["days30"]!!.unlocked)
        assertTrue(items["triple1"]!!.unlocked)
        assertTrue(items["secret_night"]!!.unlocked)
        assertTrue(items["secret_years"]!!.unlocked)
        assertTrue(items["meta_allround"]!!.unlocked)
        assertEquals(summary.unlocked, summary.items.count { it.unlocked })
        assertEquals(summary.unlocked, summary.categories.sumOf { it.unlocked })
        assertEquals(summary.unlocked, summary.tiers.sumOf { it.unlocked })
        assertEquals(summary.items.sumOf { it.points }, summary.points + summary.items.filter { !it.unlocked }.sumOf { it.points })
        assertEquals(summary.items.sumOf { it.points }, summary.maxPoints)
        assertEquals(summary.points, summary.items.filter { it.unlocked }.sumOf { it.points })
        assertTrue(summary.upcoming.all { !it.unlocked })
        assertTrue(summary.upcoming.size <= 6)
        assertTrue(items.values.all { it.progress in 0f..1f })
        assertTrue(summary.level.points == summary.points)
        assertTrue(items["rate25"]!!.unlocked)
        assertFalse(items["rate50"]!!.unlocked)
    }

    @Test fun levelThresholdsAndProgress() {
        assertEquals("初来乍到", AchievementEngine.levelInfo(0).title)
        assertEquals("铜戳学徒", AchievementEngine.levelInfo(100).title)
        assertEquals("银戳行者", AchievementEngine.levelInfo(300).title)
        assertEquals("金戳藏家", AchievementEngine.levelInfo(700).title)
        assertEquals("铂金大师", AchievementEngine.levelInfo(1500).title)
        assertEquals("传说宗师", AchievementEngine.levelInfo(3000).title)
        assertEquals(6, AchievementEngine.levelInfo(99999).level)
        assertEquals(1f, AchievementEngine.levelInfo(5000).progress, 0f)
        val mid = AchievementEngine.levelInfo(200)
        assertEquals(2, mid.level)
        assertEquals(300, mid.nextPoints)
        assertEquals(0.5f, mid.progress, 0.01f)
        assertEquals(10, AchievementEngine.TIER_POINTS[1])
        assertEquals(500, AchievementEngine.TIER_POINTS[5])
    }
}