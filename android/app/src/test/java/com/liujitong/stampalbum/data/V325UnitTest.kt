package com.liujitong.stampalbum.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class V325UnitTest {

    @Test fun excludedProvinceNamesCoverFullAndShortForms() {
        listOf("台湾省", "台湾", "香港特别行政区", "香港", "澳门特别行政区", "澳门", " 香港 ").forEach {
            assertTrue(it, Regions.isExcludedProvince(it))
        }
        listOf("北京市", "江西省", "新疆维吾尔自治区", "台湾路街道", "").forEach {
            assertFalse(it, Regions.isExcludedProvince(it))
        }
    }

    @Test fun coverageRequiresAllMainlandProvincesAndMarker() {
        val expected = listOf("北京市", "江西省", "新疆维吾尔自治区")
        val fresh = CoveragePolicy.shouldAutoFill(expected, emptySet(), 0, false)
        assertTrue(fresh.first)
        assertEquals("全新数据库", fresh.second)

        val partial = CoveragePolicy.shouldAutoFill(expected, setOf("北京市", "江西省"), 10, true)
        assertTrue(partial.first)
        assertTrue(partial.second.contains("缺少 1 个省份"))
        assertTrue(partial.second.contains("新疆维吾尔自治区"))
        assertEquals(listOf("新疆维吾尔自治区"), CoveragePolicy.missingProvinces(expected, setOf("北京市", "江西省")))

        val upgraded = CoveragePolicy.shouldAutoFill(expected, expected.toSet(), 10, false)
        assertTrue(upgraded.first)
        assertTrue(upgraded.second.contains("首次升级"))

        val complete = CoveragePolicy.shouldAutoFill(expected, expected.toSet(), 10, true)
        assertFalse(complete.first)
        assertEquals("", complete.second)
    }

    @Test fun updateStateRoundTripsAutoFillFields() {
        val original = UpdateState(
            id = "abc123", status = "done", mode = "add", totalJobs = 31, doneJobs = 31,
            autoFill = true, autoFillReason = "缺少 26 个省份",
        )
        val restored = UpdateState.fromJson(original.toJson())
        assertEquals("abc123", restored.id)
        assertEquals("add", restored.mode)
        assertTrue(restored.autoFill)
        assertEquals("缺少 26 个省份", restored.autoFillReason)
    }
}