package com.liujitong.stampalbum.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class StampCaptionTest {

    @Test fun standardCaptionIsExactlyThreeLines() {
        val caption = StampCaption.from("日戳", "民德路邮政支局", "江西省", "南昌市", "东湖区")
        assertEquals(listOf("日戳", "民德路邮政支局", "江西省·南昌市·东湖区"), caption.lines)
        assertEquals("日戳 / 民德路邮政支局 / 江西省·南昌市·东湖区", caption.asText())
    }

    @Test fun nameAndOfficeAndRegionFallbacks() {
        val unnamed = StampCaption.from(null, "公园邮政所", "江西省", "南昌市", "东湖区")
        assertEquals("未命名戳卡", unnamed.cardName)
        assertEquals("公园邮政所", unnamed.officeName)
        assertEquals("江西省·南昌市·东湖区", unnamed.region)

        val blanks = StampCaption.from("   ", "   ", " ", null, "")
        assertEquals(listOf("未命名戳卡", "未知网点", "未知地区"), blanks.lines)

        // 缺失的行政区划字段跳过，但仍保留省·市·县顺序；同名列不擅自去重
        val partial = StampCaption.from("风景", "东莞邮政支局", " 广东省 ", "东莞市", "")
        assertEquals("广东省·东莞市", partial.region)
        val same = StampCaption.from("风景", "东莞邮政支局", "广东省", "东莞市", "东莞市")
        assertEquals("广东省·东莞市·东莞市", same.region)
    }

    @Test fun suffixIsAppendedOnceAndTrimmed() {
        val once = StampCaption.from("日戳", " 东华理工邮政所 ", "江西省", "南昌市", "红谷滩区", "（暂停）")
        assertEquals("东华理工邮政所（暂停）", once.officeName)
        val twice = StampCaption.from("日戳", "东华理工邮政所（暂停）", "江西省", "南昌市", "红谷滩区", "（暂停）")
        assertEquals("东华理工邮政所（暂停）", twice.officeName)
        val suffixWithoutOffice = StampCaption.from("日戳", "", "江西省", "南昌市", "红谷滩区", "（暂停）")
        assertEquals("未知网点", suffixWithoutOffice.officeName)
    }

    @Test fun longCaptionIsPreservedWithoutTruncationForEveryWidthBucket() {
        val card = "日戳·首枚纪念戳卡（南昌站特别版）"
        val office = "中国邮政集团有限公司南昌市东湖区分公司民德路邮政支局"
        val province = "新疆维吾尔自治区"
        val city = "博尔塔拉蒙古自治州"
        val county = "温泉县"
        val caption = StampCaption.from(card, office, province, city, county, "（疑似撤销）")
        assertEquals(card, caption.cardName)
        assertEquals(office + "（疑似撤销）", caption.officeName)
        assertEquals("$province·$city·$county", caption.region)
        // 模拟 320px / 360px / 411px / 480px / 768px 等不同宽度下展示：
        // 文案对象本身不携带省略号或截断标记，任何长度都完整交给界面换行。
        val widths = listOf(320, 360, 411, 480, 600, 768, 1080)
        for (width in widths) {
            val lines = caption.lines
            assertEquals(3, lines.size)
            assertTrue("width=$width: 每行必须非空", lines.all { it.isNotBlank() })
            assertTrue("width=$width: 不得省略", lines.none { it.contains("…") || it.contains("...") })
            assertEquals(caption, StampCaption.from(card, office, province, city, county, "（疑似撤销）"))
            assertNotEquals("", caption.asText())
        }
    }

    @Test fun galleryImageCarriesSuffixIntoCaption() {
        val image = GalleryImage(
            id = 9, officeId = 1,
            province = "江西省", city = "南昌市", county = "红谷滩区",
            sitename = "东华理工邮政所", bitmap = null, name = "日戳",
            suffix = "（暂停）",
        )
        assertEquals(listOf("日戳", "东华理工邮政所（暂停）", "江西省·南昌市·红谷滩区"), image.caption.lines)
        val unnamed = image.copy(name = null, suffix = null)
        assertEquals("未命名戳卡", unnamed.caption.cardName)
        assertEquals("东华理工邮政所", unnamed.caption.officeName)
    }
}