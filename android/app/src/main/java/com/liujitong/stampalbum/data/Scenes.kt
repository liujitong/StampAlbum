package com.liujitong.stampalbum.data

import org.json.JSONArray
import org.json.JSONObject

data class SceneInfo(val name: String, val qty: Int, val cardName: String = "")

/**
 * 风景戳/文化日戳手动条目：
 * - name：景戳名称（用户手动填写）
 * - imageUid：对应戳卡图片的 Image.UID（空串表示未选择）
 * - legacy：旧版手填的戳卡文字名（迁移提示，可选）
 * - qty：旧版数量标记（迁移提示，默认 1）
 */
data class SceneEntry(
    val name: String = "",
    val imageUid: String = "",
    val legacy: String = "",
    val qty: Int = 1,
)

/**
 * 景戳条目读写与旧数据迁移（与 PC `pc/app/scenes.py` 规则一致）。
 *
 * 旧版按分隔符自动拆分景图；v3.2.3 起改为手动添加/删除并选择对应戳卡图片。
 * 新格式仍存入 Postmark.JingCards 文本列：
 * `{"v":2,"items":[{"name":"...","image":"<Image.UID>"}]}`
 */
object Scenes {
    private val SPLIT_RE = Regex("[、，,。.;；/／\\\\|｜\\r\\n\\t]+")
    private val QTY_RE = Regex("(?:\\s*[*×xX]\\s*(\\d{1,3})|\\s*[（(]\\s*(\\d{1,3})\\s*[枚套张个种]?\\s*[)）])\\s*$")
    private val UID_RE = Regex("^[A-Za-z0-9_-]{1,64}$")
    const val MAX_NAME = 80
    const val MAX_SCENES = 200
    const val MAX_LEGACY = 120
    const val MAX_INFO_LEN = 5000
    const val ENTRY_SCHEMA_VERSION = 2

    private fun cleanName(value: String?): String =
        (value ?: "").trim().replace(Regex("\\s+"), " ").take(MAX_NAME)

    private fun cleanLegacy(value: String?): String =
        (value ?: "").trim().replace(Regex("\\s+"), " ").take(MAX_LEGACY)

    private fun cleanUid(value: String?): String {
        val text = (value ?: "").trim()
        return if (UID_RE.matches(text)) text else ""
    }

    private fun cleanQty(value: Int): Int = value.coerceIn(1, 999)

    /** 旧版兼容：按分隔符拆分景图并解析 *2 / ×2 / （2枚）数量。 */
    fun parseScenes(text: String?): List<SceneInfo> {
        if (text.isNullOrBlank()) return emptyList()
        val merged = LinkedHashMap<String, Int>()
        for (rawPart in SPLIT_RE.split(text)) {
            var part = rawPart.trim()
            if (part.isEmpty()) continue
            var qty = 1
            val match = QTY_RE.find(part)
            if (match != null) {
                qty = (match.groupValues[1].ifBlank { match.groupValues[2] }).toIntOrNull()?.coerceIn(1, 999) ?: 1
                part = part.substring(0, match.range.first).trim()
            }
            val name = part.replace(Regex("\\s+"), " ").take(MAX_NAME)
            if (name.isEmpty()) continue
            if (merged.containsKey(name)) {
                merged[name] = ((merged[name] ?: 1) + qty).coerceAtMost(999)
            } else if (merged.size < MAX_SCENES) {
                merged[name] = qty
            }
        }
        return merged.map { SceneInfo(it.key, it.value) }
    }

    fun sceneStats(text: String?): Pair<Int, Int> {
        val scenes = parseScenes(text)
        return scenes.size to scenes.sumOf { it.qty }
    }

    /** 解析旧版「景图 -> 戳卡文字名」映射；新格式返回空映射。 */
    fun parseCards(raw: String?): Map<String, String> {
        if (raw.isNullOrBlank()) return emptyMap()
        return try {
            val obj = JSONObject(raw)
            if (obj.opt("v")?.toString() == ENTRY_SCHEMA_VERSION.toString() && obj.has("items")) {
                return emptyMap()
            }
            val result = LinkedHashMap<String, String>()
            val keys = obj.keys()
            while (keys.hasNext()) {
                val key = keys.next().trim().take(MAX_NAME)
                val value = obj.opt(key)
                if (key.isEmpty() || value !is String) continue
                val text = value.trim().replace(Regex("\\s+"), " ").take(MAX_LEGACY)
                if (text.isNotEmpty()) result[key] = text
            }
            result
        } catch (_: Exception) {
            emptyMap()
        }
    }

    /** 旧版映射写出（兼容旧调用与迁移测试）。 */
    fun dumpCards(cards: Map<String, String>): String {
        val obj = JSONObject()
        cards.forEach { (key, value) ->
            val k = key.trim().take(MAX_NAME)
            val v = value.trim().replace(Regex("\\s+"), " ").take(MAX_LEGACY)
            if (k.isNotEmpty() && v.isNotEmpty()) obj.put(k, v)
        }
        return obj.toString()
    }

    fun mergeCards(existingRaw: String?, text: String?, submitted: Map<String, String>): Map<String, String> {
        val old = parseCards(existingRaw)
        val merged = LinkedHashMap<String, String>()
        for (scene in parseScenes(text)) {
            val value = (submitted[scene.name] ?: old[scene.name] ?: "").trim()
                .replace(Regex("\\s+"), " ").take(MAX_LEGACY)
            if (value.isNotEmpty()) merged[scene.name] = value
        }
        return merged
    }

    fun scenesWithCards(text: String?, cardsRaw: String?): List<SceneInfo> {
        val cards = parseCards(cardsRaw)
        return parseScenes(text).map { it.copy(cardName = cards[it.name] ?: "") }
    }

    private fun parseV2Entries(raw: String?): List<SceneEntry>? {
        if (raw.isNullOrBlank()) return null
        return try {
            val obj = JSONObject(raw)
            if (obj.opt("v")?.toString() != ENTRY_SCHEMA_VERSION.toString()) return null
            val arr = obj.optJSONArray("items") ?: return emptyList()
            val entries = ArrayList<SceneEntry>()
            for (i in 0 until arr.length()) {
                val item = arr.optJSONObject(i) ?: continue
                val name = cleanName(item.optString("name", ""))
                val image = cleanUid(item.optString("image", ""))
                val legacy = cleanLegacy(item.optString("legacy", ""))
                val qty = cleanQty(item.optInt("qty", 1))
                if (name.isEmpty() && image.isEmpty() && legacy.isEmpty()) continue
                entries.add(SceneEntry(name, image, legacy, qty))
                if (entries.size >= MAX_SCENES) break
            }
            entries
        } catch (_: Exception) {
            null
        }
    }

    /** JingCards 是否已是新版手动条目 JSON（用于判断是否需要执行旧数据图片匹配）。 */
    fun isStructured(raw: String?): Boolean = parseV2Entries(raw) != null

    /** 读取条目；旧版数据转换为可编辑的新版条目，旧戳卡文字名保存在 legacy。 */
    fun loadEntries(jingInfo: String?, jingCards: String?): List<SceneEntry> {
        val v2 = parseV2Entries(jingCards)
        if (v2 != null) return v2
        val oldCards = parseCards(jingCards)
        val entries = ArrayList<SceneEntry>()
        val seen = HashSet<String>()
        for (scene in parseScenes(jingInfo)) {
            entries.add(SceneEntry(scene.name, "", oldCards[scene.name] ?: "", scene.qty))
            seen.add(scene.name)
            if (entries.size >= MAX_SCENES) break
        }
        for ((name, legacy) in oldCards) {
            if (name !in seen && entries.size < MAX_SCENES) entries.add(SceneEntry(name, "", legacy, 1))
        }
        return entries
    }

    fun normalizeEntries(entries: Iterable<SceneEntry>?, validUids: Set<String>? = null): List<SceneEntry> {
        val result = ArrayList<SceneEntry>()
        for (raw in entries ?: emptyList()) {
            val name = cleanName(raw.name)
            var image = cleanUid(raw.imageUid)
            val legacy = cleanLegacy(raw.legacy)
            val qty = cleanQty(raw.qty)
            if (validUids != null && image.isNotEmpty() && image !in validUids) image = ""
            if (name.isEmpty() && image.isEmpty() && legacy.isEmpty()) continue
            result.add(SceneEntry(name, image, legacy, qty))
            if (result.size >= MAX_SCENES) break
        }
        return result
    }

    fun dumpEntries(entries: Iterable<SceneEntry>?, validUids: Set<String>? = null): String {
        val arr = JSONArray()
        for (entry in normalizeEntries(entries, validUids)) {
            val item = JSONObject()
            item.put("name", entry.name)
            item.put("image", entry.imageUid)
            if (entry.legacy.isNotEmpty()) item.put("legacy", entry.legacy)
            if (entry.qty > 1) item.put("qty", entry.qty)
            arr.put(item)
        }
        return JSONObject().put("v", ENTRY_SCHEMA_VERSION).put("items", arr).toString()
    }

    /** 回写 JingInformation：条目名称用「、」连接。 */
    fun entriesInfo(entries: Iterable<SceneEntry>?): String =
        normalizeEntries(entries).map { it.name }.filter { it.isNotEmpty() }
            .joinToString("、").take(MAX_INFO_LEN)

    /**
     * 为旧版条目自动匹配唯一图片（仅旧数据首次升级时调用，新版手动条目不会自动关联）：
     * 关键词优先用旧戳卡文字名，否则用景图名称；先精确匹配图片名，再匹配互相包含；
     * 由景图名称匹配时排除日戳/营业类图片，避免把「大塘」误关联到「大塘日戳」；
     * 仅唯一候选时关联，多候选或无候选保持未选，由用户手动选择。
     */
    fun resolveLegacyImages(entries: Iterable<SceneEntry>?, images: List<ImageRecord>): List<SceneEntry> {
        val normalized = normalizeEntries(entries)
        val candidates = images.mapNotNull { image ->
            val uid = cleanUid(image.uid)
            val name = cleanName(image.name)
            if (uid.isNotEmpty() && name.isNotEmpty()) uid to name else null
        }
        return normalized.map { entry ->
            val keyword = entry.legacy.ifEmpty { entry.name }
            if (entry.imageUid.isNotEmpty() || keyword.isEmpty()) {
                entry
            } else {
                val exact = candidates.filter { it.second == keyword }.map { it.first }.toSet()
                val matches = if (exact.isNotEmpty()) {
                    exact
                } else if (entry.legacy.isNotEmpty()) {
                    candidates.filter { keyword in it.second || it.second in keyword }.map { it.first }.toSet()
                } else {
                    candidates.filter {
                        (keyword in it.second || it.second in keyword) &&
                            !(("日戳" in it.second || "营业" in it.second) && "日戳" !in keyword)
                    }.map { it.first }.toSet()
                }
                if (matches.size == 1) entry.copy(imageUid = matches.first()) else entry
            }
        }
    }

    /** 当前记录包含的景图名称集合（新旧格式统一口径）。 */
    fun sceneNames(jingInfo: String?, jingCards: String?): Set<String> =
        loadEntries(jingInfo, jingCards).map { it.name }.filter { it.isNotEmpty() }.toSet()

    /** 已关联戳卡图片（或保留旧版戳卡文字名）的景图种类数，供成就统计。 */
    fun namedCardCount(jingInfo: String?, jingCards: String?): Int =
        loadEntries(jingInfo, jingCards)
            .filter { it.name.isNotEmpty() && (it.imageUid.isNotEmpty() || it.legacy.isNotEmpty()) }
            .map { it.name }.toSet().size

    fun imageLabel(image: ImageRecord): String =
        image.name?.trim()?.takeIf { it.isNotEmpty() } ?: StampCaption.UNNAMED_CARD

    fun defaultImageName(name: String?): String =
        (name ?: "").trim().replace(Regex("\\s+"), " ").take(80)
}