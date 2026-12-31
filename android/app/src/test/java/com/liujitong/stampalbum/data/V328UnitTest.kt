package com.liujitong.stampalbum.data

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class V328UnitTest {
    @Test fun jsonNullDoesNotBecomeLiteralNullText() {
        // Android 运行时（AOSP org.json）对 JSON null 调用 optString 会得到字面量 "null"；
        // 本地 JVM 的 org.json 实现可能返回空串，两种实现下下面的辅助方法都必须给出一致结果。
        val item = JSONObject(
            """{"sitename":"测试支局","sitenameSuffix":null,"zipcode":null,"site_suffix":null,
               "address":"","phone":null,"open_hours":null,"favorite":1}"""
        )
        assertEquals("测试支局", item.textOrEmpty("sitename"))
        assertEquals("", item.textOrEmpty("sitenameSuffix"))
        assertEquals("", item.textOrEmpty("site_suffix"))
        assertNull(item.textOrNull("zipcode"))
        assertNull(item.textOrNull("phone"))
        assertNull(item.textOrNull("open_hours"))
        // 缺失字段也返回空/null，不误变 "null"
        assertEquals("", item.textOrEmpty("missing"))
        assertNull(item.textOrNull("missing"))
    }

    @Test fun cleanNullLiteralOnlyRemovesWholeNullTokens() {
        assertNull(cleanNullLiteral("null"))
        assertNull(cleanNullLiteral(" null "))
        assertNull(cleanNullLiteral("NULL"))
        assertEquals("", cleanNullLiteral(""))
        assertEquals("null支局", cleanNullLiteral("null支局"))
        assertEquals("地址 null 号", cleanNullLiteral("地址 null 号"))
        assertNull(cleanNullLiteral(null))
    }

    @Test fun scheduleHoursIgnoresJsonNull() {
        val item = JSONObject("""{"opentime":null,"todayTime":null,"yytime":"08:30-17:00"}""")
        assertEquals("08:30-17:00", Schedule.pickOfficialHours(item))
    }

    @Test fun releaseAssetNameNeverKeepsNullSuffixOrLiteral() {
        val release = JSONObject(
            """{"tag_name":"v3.2.8","name":"v3.2.8","body":null,"assets":[
                 {"name":"StampAlbum-3.2.8-Android.apk.null","browser_download_url":"https://gitee.com/x/a.apk","size":10},
                 {"name":null,"browser_download_url":"https://gitee.com/x/StampAlbum-3.2.8-PC.exe","size":20}
               ]}"""
        )
        val rel = AppUpdater.normalizeRelease(release, "gitee")
        assertEquals("v3.2.8", rel.tag)
        assertEquals("", rel.body)
        assertEquals("StampAlbum-3.2.8-Android.apk", rel.assets[0].name)
        assertEquals("StampAlbum-3.2.8-PC.exe", rel.assets[1].name)
    }
}
