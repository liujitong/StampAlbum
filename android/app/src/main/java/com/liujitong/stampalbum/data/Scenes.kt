package com.liujitong.stampalbum.data

import org.json.JSONObject

data class SceneInfo(val name: String, val qty: Int, val cardName: String = "")

/** 景图拆分：顿号、逗号、句号、分号、斜杠、竖线、换行等分隔多个景图，支持 *2 / ×2 / （2枚）数量。 */
object Scenes {
    private val SPLIT_RE = Regex("[、，,。.;；/／\\\\|｜\\r\\n\\t]+")
    private val QTY_RE = Regex("(?:\\s*[*×xX]\\s*(\\d{1,3})|\\s*[（(]\\s*(\\d{1,3})\\s*[枚套张个种]?\\s*[)）])\\s*$")
    const val MAX_NAME = 80
    const val MAX_SCENES = 200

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

    fun parseCards(raw: String?): Map<String, String> {
        if (raw.isNullOrBlank()) return emptyMap()
        return try {
            val obj = JSONObject(raw)
            val result = LinkedHashMap<String, String>()
            val keys = obj.keys()
            while (keys.hasNext()) {
                val key = keys.next().trim().take(MAX_NAME)
                val value = obj.optString(key, "").trim().replace(Regex("\\s+"), " ").take(120)
                if (key.isNotEmpty() && value.isNotEmpty()) result[key] = value
            }
            result
        } catch (_: Exception) {
            emptyMap()
        }
    }

    fun dumpCards(cards: Map<String, String>): String {
        val obj = JSONObject()
        cards.forEach { (key, value) ->
            val k = key.trim().take(MAX_NAME)
            val v = value.trim().replace(Regex("\\s+"), " ").take(120)
            if (k.isNotEmpty() && v.isNotEmpty()) obj.put(k, v)
        }
        return obj.toString()
    }

    fun mergeCards(existingRaw: String?, text: String?, submitted: Map<String, String>): Map<String, String> {
        val old = parseCards(existingRaw)
        val merged = LinkedHashMap<String, String>()
        for (scene in parseScenes(text)) {
            val value = (submitted[scene.name] ?: old[scene.name] ?: "").trim()
                .replace(Regex("\\s+"), " ").take(120)
            if (value.isNotEmpty()) merged[scene.name] = value
        }
        return merged
    }

    fun scenesWithCards(text: String?, cardsRaw: String?): List<SceneInfo> {
        val cards = parseCards(cardsRaw)
        return parseScenes(text).map { it.copy(cardName = cards[it.name] ?: "") }
    }

    fun defaultImageName(name: String?): String =
        (name ?: "").trim().replace(Regex("\\s+"), " ").take(80)
}