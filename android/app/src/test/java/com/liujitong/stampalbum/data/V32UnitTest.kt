package com.liujitong.stampalbum.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class V32UnitTest {

    @Test fun scheduleParsesExplicitLegacyText() {
        val flags = Schedule.parseFlagsFromText("周一营业；周二营业；周三营业；周六不营业；周日休息")
        assertEquals(listOf(1, 1, 1, null, null, 0, 0), flags)
        assertTrue(Schedule.flagsKnown(flags))
        assertEquals("周一至周三", Schedule.daysLabel(flags))
        assertEquals("未知", Schedule.legacyText(Schedule.emptyFlags()))
        assertFalse(Schedule.flagsKnown(Schedule.emptyFlags()))
        assertFalse(Schedule.flagsKnown(Schedule.parseFlagsFromText("")))
    }

    @Test fun scheduleSummarizesDaysAndTimeWithoutDuplicatingWeekdays() {
        val workdays = listOf<Int?>(1, 1, 1, 1, 1, 0, 0)
        assertEquals("周一至周五", Schedule.summarize(workdays, ""))
        assertEquals("周一至周五 09:00-17:00", Schedule.summarize(workdays, "周一至周五09:00-17:00"))
        assertEquals("每天 08:30-16:30", Schedule.summarize(List<Int?>(7) { 1 }, "08:30-16:30"))
        assertEquals("暂不营业", Schedule.summarize(List<Int?>(7) { 0 }, ""))
        assertEquals("未知", Schedule.summarize(Schedule.emptyFlags(), ""))
        assertEquals("09:00-12:00", Schedule.summarize(Schedule.emptyFlags(), " 09:00-12:00 "))
        assertEquals("官网暂未公布", Schedule.formatHoursNote("  "))
        assertEquals("营业 / 休息 / 未知", Schedule.dayStateLabel(1) + " / " + Schedule.dayStateLabel(0) + " / " + Schedule.dayStateLabel(null))
    }

    @Test fun scheduleNormalizesLegacyTimeTextAsHoursFallback() {
        assertEquals("周一至周六 09:00-17:00", Schedule.normalizeHours("  周一至周六  09:00-17:00  "))
        assertEquals(200, Schedule.normalizeHours("a".repeat(250)).length)
        // 旧版 Time 只有“周一营业；周六不营业”时，解析日程；无法解析的自由文本才当营业时间。
        assertEquals("周一营业；周六不营业", Schedule.legacyText(Schedule.parseFlagsFromText("周一营业；周六不营业")))
    }

    @Test fun scenesSplitByChineseAndWesternSeparatorsAndCountQuantity() {
        val scenes = Scenes.parseScenes("黄山迎客松、迎客松（松）、莲花峰，天都峰。光明顶/鳌鱼峰；始信峰*2｜猴子观海×3\n西海大峡谷（2枚）")
        assertEquals(9, scenes.size)
        assertEquals(1, scenes.first { it.name == "黄山迎客松" }.qty)
        assertEquals(1, scenes.first { it.name == "迎客松（松）" }.qty)
        assertEquals(2, scenes.first { it.name == "始信峰" }.qty)
        assertEquals(3, scenes.first { it.name == "猴子观海" }.qty)
        assertEquals(2, scenes.first { it.name == "西海大峡谷" }.qty)
        assertEquals(13, scenes.sumOf { it.qty })
        val pair = Scenes.sceneStats("甲、乙、甲*2；丙。")
        assertEquals(3, pair.first)
        assertEquals(5, pair.second)
    }

    @Test fun scenesIgnoreBlankAndCapLength() {
        assertTrue(Scenes.parseScenes(null).isEmpty())
        assertTrue(Scenes.parseScenes(" 、 ， 。  ").isEmpty())
        val long = "景".repeat(200)
        assertEquals(80, Scenes.parseScenes(long).first().name.length)
        assertEquals("图片名称", Scenes.defaultImageName("  图片名称  "))
        assertEquals("", Scenes.defaultImageName(null))
    }

    @Test fun appUpdaterVersionComparison() {
        assertEquals(listOf(3, 2, 0, 0), AppUpdater.parseVersion("v3.2.0"))
        assertEquals(listOf(3, 10, 1, 0), AppUpdater.parseVersion("release-3.10.1"))
        assertEquals(listOf(0, 0, 0, 0), AppUpdater.parseVersion("nightly"))
        assertTrue(AppUpdater.isNewer("v3.2.0", "3.1.0"))
        assertTrue(AppUpdater.isNewer("3.10.0", "3.9.9"))
        assertFalse(AppUpdater.isNewer("3.2.0", "3.2.0"))
        assertFalse(AppUpdater.isNewer("3.1.9", "3.2.0"))
        assertEquals(1, AppUpdater.compareVersions("3.2.0.1", "3.2.0"))
        assertEquals(-1, AppUpdater.compareVersions("3.2.0", "3.2.0.1"))
        assertEquals(0, AppUpdater.compareVersions("v3.2", "3.2.0.0"))
    }

    @Test fun appUpdaterChecksumParsingAndSafeName() {
        val hash = "a".repeat(64)
        val sums = "$hash  StampAlbum-3.2.0-Android.apk\n" + "b".repeat(64) + "  StampAlbum-3.2.0-PC.exe\n"
        assertEquals(hash, AppUpdater.expectedHash(sums, "StampAlbum-3.2.0-Android.apk"))
        assertEquals("b".repeat(64), AppUpdater.expectedHash("SHA256 (StampAlbum-3.2.0-Android.apk) = " + "b".repeat(64), "StampAlbum-3.2.0-Android.apk"))
        assertNull(AppUpdater.expectedHash("no checksums here", "x.apk"))
        assertNull(AppUpdater.expectedHash("0".repeat(64) + " other.apk\n" + "1".repeat(64) + " second.apk", "x.apk"))
        assertEquals("StampAlbum-3.2.0-Android.apk", AppUpdater.safeFileName("StampAlbum-3.2.0-Android.apk"))
        assertFalse(AppUpdater.safeFileName("../evil name?.apk").contains("/"))
        assertFalse(AppUpdater.safeFileName("../evil name?.apk").contains(" "))
        assertEquals("StampAlbum-Android.apk", AppUpdater.safeFileName("///"))
    }

    @Test fun lanHotspotDiscoveryCoversLocalSubnetsOnly() {
        assertEquals("192.168.43", LanClient.scanPrefixFor("192.168.43.1"))
        assertEquals("10.181.12", LanClient.scanPrefixFor("10.181.12.32:8765"))
        assertNull(LanClient.scanPrefixFor("127.0.0.1"))
        assertNull(LanClient.scanPrefixFor("not-an-ip"))
        assertEquals(
            listOf("192.168.43", "10.181.12"),
            LanClient.subnetPrefixes(listOf("192.168.43.1", "10.181.12.32", "127.0.0.1", "192.168.43.99")),
        )
    }
}