package com.liujitong.stampalbum.data

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ScenesEntriesTest {

    @Test fun legacyTextAndCardsMigrateToManualEntries() {
        val cards = JSONObject().put("滕王阁", "滕王阁纪念卡").put("已删除景图", "某卡").toString()
        val entries = Scenes.loadEntries("滕王阁、八一纪念馆，大塘*2", cards)
        assertEquals(
            listOf(
                SceneEntry("滕王阁", "", "滕王阁纪念卡", 1),
                SceneEntry("八一纪念馆", "", "", 1),
                SceneEntry("大塘", "", "", 2),
                SceneEntry("已删除景图", "", "某卡", 1),
            ),
            entries,
        )
        assertEquals(setOf("滕王阁", "八一纪念馆", "大塘", "已删除景图"),
            Scenes.sceneNames("滕王阁、八一纪念馆，大塘*2", cards))
        // 旧版戳卡文字名保持成就口径，不因升级倒退
        assertEquals(2, Scenes.namedCardCount("滕王阁、八一纪念馆，大塘*2", cards))
    }

    @Test fun dumpAndLoadRoundtripPreservesOrderAndManualNames() {
        val entries = listOf(
            SceneEntry(" 朱德旧居 ", "img-uid-1", "旧卡名", 1),
            SceneEntry("朱德军官教育团", "", "", 2),
            SceneEntry("", "", "", 1),
            SceneEntry("名称里带/斜杠、顿号", "img-uid-2", "", 1),
        )
        val raw = Scenes.dumpEntries(entries)
        val json = JSONObject(raw)
        assertEquals(2, json.getInt("v"))
        assertEquals(3, json.getJSONArray("items").length())
        val restored = Scenes.loadEntries("ignored", raw)
        assertEquals(listOf("朱德旧居", "朱德军官教育团", "名称里带/斜杠、顿号"), restored.map { it.name })
        assertEquals(listOf("img-uid-1", "", "img-uid-2"), restored.map { it.imageUid })
        assertEquals("朱德旧居、朱德军官教育团、名称里带/斜杠、顿号", Scenes.entriesInfo(entries))
        assertEquals(2, Scenes.namedCardCount("ignored", raw))
        assertEquals(setOf("朱德旧居", "朱德军官教育团", "名称里带/斜杠、顿号"), Scenes.sceneNames("", raw))
    }

    @Test fun v2EmptyIsAuthoritativeAndManualNameIsNotSplit() {
        val empty = Scenes.dumpEntries(emptyList())
        assertTrue(Scenes.loadEntries("旧文本、残留", empty).isEmpty())
        val manual = Scenes.dumpEntries(listOf(SceneEntry("甲/乙、丙")))
        val entries = Scenes.loadEntries("", manual)
        assertEquals(1, entries.size)
        assertEquals("甲/乙、丙", entries[0].name)
        assertEquals(setOf("甲/乙、丙"), Scenes.sceneNames("", manual))
    }

    @Test fun validUidFilteringAndBlankRowDropping() {
        val rows = listOf(
            SceneEntry("景一", "uid-ok"),
            SceneEntry("景二", "uid-deleted"),
            SceneEntry("景三", "bad uid"),
            SceneEntry("景" + "长".repeat(120)),
            SceneEntry("", "", "", 1),
        )
        val clean = Scenes.normalizeEntries(rows, setOf("uid-ok"))
        assertEquals(4, clean.size)
        assertEquals("uid-ok", clean[0].imageUid)
        assertEquals("", clean[1].imageUid)
        assertEquals("", clean[2].imageUid)
        assertEquals(Scenes.MAX_NAME, clean[3].name.length)
    }

    @Test fun legacyImagesResolveExactThenUniqueContains() {
        val rows = listOf(
            SceneEntry("滕王阁", legacy = "滕王阁"),
            SceneEntry("佑民寺", legacy = "佑民寺"),
            SceneEntry("重复", legacy = "风景"),
            SceneEntry("已选", "uid-existing"),
            SceneEntry("叶挺指挥部旧址"),
            SceneEntry("大塘"),
            SceneEntry("东北林业大学", legacy = "东北林业大学"),
        )
        val images = listOf(
            ImageRecord(1, "uid-teng", ByteArray(0), "滕王阁纪念戳卡"),
            ImageRecord(2, "uid-you1", ByteArray(0), "佑民寺"),
            ImageRecord(3, "uid-you2", ByteArray(0), "佑民寺风景戳"),
            ImageRecord(4, "uid-a", ByteArray(0), "风景戳A"),
            ImageRecord(5, "uid-b", ByteArray(0), "风景戳B"),
            ImageRecord(6, "uid-yeting", ByteArray(0), "叶挺指挥部旧址风景戳"),
            ImageRecord(7, "uid-datang-ri", ByteArray(0), "大塘日戳"),
            ImageRecord(8, "uid-nefu", ByteArray(0), "东北林业大学风景戳"),
        )
        val resolved = Scenes.resolveLegacyImages(rows, images)
        assertEquals("uid-teng", resolved[0].imageUid)
        assertEquals("uid-you1", resolved[1].imageUid)
        assertEquals("", resolved[2].imageUid)
        assertEquals("uid-existing", resolved[3].imageUid)
        assertEquals("uid-yeting", resolved[4].imageUid)
        assertEquals("", resolved[5].imageUid)
        assertEquals("uid-nefu", resolved[6].imageUid)
        assertTrue(Scenes.isStructured(Scenes.dumpEntries(emptyList())))
        assertTrue(!Scenes.isStructured(null))
        assertTrue(!Scenes.isStructured(JSONObject().put("滕王阁", "卡").toString()))
    }

    @Test fun imageLabelFallsBackToUnnamedCard() {
        assertEquals("日戳", Scenes.imageLabel(ImageRecord(1, "uid", ByteArray(0), " 日戳 ")))
        assertEquals(StampCaption.UNNAMED_CARD, Scenes.imageLabel(ImageRecord(2, "uid", ByteArray(0), null)))
        assertEquals(StampCaption.UNNAMED_CARD, Scenes.imageLabel(ImageRecord(3, "uid", ByteArray(0), "  ")))
    }
}