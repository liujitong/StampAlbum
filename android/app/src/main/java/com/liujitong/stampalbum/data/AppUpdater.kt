package com.liujitong.stampalbum.data

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** 安卓端应用更新：从 Gitee / GitHub Release 发现新版本、下载 APK、校验 SHA-256 并调起系统安装。 */
object AppUpdater {
    const val GITEE_API = "https://gitee.com/api/v5/repos/liujitong/StampAlbum/releases?per_page=30"
    const val GITHUB_API = "https://api.github.com/repos/liujitong/StampAlbum/releases?per_page=30"
    const val GITEE_RELEASES = "https://gitee.com/liujitong/StampAlbum/releases"
    const val GITHUB_RELEASES = "https://github.com/liujitong/StampAlbum/releases"
    const val FALLBACK_VERSION = "3.2.8"
    const val MAX_ASSET_BYTES = 300L * 1024 * 1024
    private const val UA = "StampAlbum-Android/3.2 (https://gitee.com/liujitong/StampAlbum)"
    private const val BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    private val VERSION_RE = Regex("(\\d{1,5})(?:\\.(\\d{1,5}))?(?:\\.(\\d{1,5}))?(?:\\.(\\d{1,5}))?")

    data class Asset(val name: String, val url: String, val size: Long)
    data class Release(
        val tag: String, val name: String, val body: String, val draft: Boolean,
        val prerelease: Boolean, val assets: List<Asset>, val source: String,
    )
    data class UpdateInfo(
        val ok: Boolean,
        val current: String,
        val available: Boolean,
        val latest: String = "",
        val releaseName: String = "",
        val notes: String = "",
        val asset: Asset? = null,
        val checksum: Asset? = null,
        val publishedAt: String = "",
        val source: String = "",
        val errors: List<String> = emptyList(),
    )

    fun currentVersion(context: Context): String {
        return try {
            val info = context.packageManager.getPackageInfo(context.packageName, 0)
            info.versionName?.takeIf { it.isNotBlank() } ?: FALLBACK_VERSION
        } catch (_: Exception) {
            FALLBACK_VERSION
        }
    }

    fun parseVersion(text: String?): List<Int> {
        val match = VERSION_RE.find(text.orEmpty()) ?: return listOf(0, 0, 0, 0)
        return listOf(match.groupValues[1], match.groupValues[2], match.groupValues[3], match.groupValues[4])
            .map { it.toIntOrNull() ?: 0 }
    }

    /** 语义版本比较：返回 -1 / 0 / 1。 */
    fun compareVersions(a: String?, b: String?): Int {
        val left = parseVersion(a); val right = parseVersion(b)
        for (i in 0 until 4) {
            if (left[i] != right[i]) return if (left[i] > right[i]) 1 else -1
        }
        return 0
    }

    fun isNewer(latest: String?, current: String?): Boolean = compareVersions(latest, current) > 0

    private fun httpGet(url: String, timeoutMs: Int = 15000): ByteArray {
        val connection = URL(url).openConnection() as HttpURLConnection
        return try {
            connection.connectTimeout = timeoutMs
            connection.readTimeout = timeoutMs
            connection.requestMethod = "GET"
            connection.setRequestProperty("User-Agent", UA)
            connection.setRequestProperty(
                "Accept",
                if (url.startsWith("https://api.github.com/") && url.contains("/releases/assets/"))
                    "application/octet-stream"
                else "application/vnd.github+json, application/json, text/plain, */*",
            )
            if (connection.url.protocol != "https") throw IllegalStateException("仅允许 HTTPS 更新源")
            val code = connection.responseCode
            if (code !in 200..299) throw IllegalStateException("HTTP $code")
            connection.inputStream.use { it.readBytes() }
        } finally {
            connection.disconnect()
        }
    }

    private fun fetchText(url: String, timeoutMs: Int = 15000): String =
        httpGet(url, timeoutMs).toString(Charsets.UTF_8)

    private fun cleanAssetName(raw: String): String {
        var name = raw.trim()
        if (name.equals("null", ignoreCase = true)) return ""
        if (name.endsWith(".null", ignoreCase = true)) name = name.dropLast(5)
        return name.trim()
    }

    fun normalizeRelease(obj: JSONObject, source: String): Release {
        val assets = mutableListOf<Asset>()
        val rawAssets = obj.optJSONArray("assets") ?: JSONArray()
        for (i in 0 until rawAssets.length()) {
            val item = rawAssets.optJSONObject(i) ?: continue
            val browserUrl = item.textOrEmpty("browser_download_url").trim()
            val apiUrl = item.textOrEmpty("url").trim()
            // GitHub 的 API 资产地址在 github.com 下载域名受限的网络仍可用（需 Accept: octet-stream）
            val url = if (source == "github" && apiUrl.startsWith("https://api.github.com/") &&
                apiUrl.contains("/releases/assets/")) apiUrl else browserUrl
            val name = cleanAssetName(item.textOrEmpty("name")).ifBlank { cleanAssetName(browserUrl.substringAfterLast('/')) }
            if (!url.startsWith("https://", ignoreCase = true) || name.isBlank()) continue
            assets.add(Asset(name, url, item.optLong("size", 0L)))
        }
        return Release(
            tag = obj.textOrEmpty("tag_name").trim().ifBlank { obj.textOrEmpty("name").trim() },
            name = obj.textOrEmpty("name").trim(),
            body = obj.textOrEmpty("body").take(8000),
            draft = obj.optBoolean("draft", false),
            prerelease = obj.optBoolean("prerelease", false),
            assets = assets,
            source = source,
        )
    }

    fun parseReleases(text: String, source: String): List<Release> {
        val array = JSONArray(text)
        val out = mutableListOf<Release>()
        for (i in 0 until array.length()) array.optJSONObject(i)?.let { out.add(normalizeRelease(it, source)) }
        return out
    }

    private fun isApkAsset(asset: Asset): Boolean {
        val n = asset.name.lowercase()
        return n.endsWith(".apk") && !n.contains("debug") && !n.contains("unsigned")
    }

    private fun isChecksumAsset(asset: Asset): Boolean {
        val n = asset.name.lowercase()
        return (n.contains("sha256") || n == "checksum.txt") && (n.endsWith(".txt") || n.endsWith(".sha256"))
    }

    private fun assetScore(asset: Asset, version: String): Int {
        val n = asset.name.lowercase()
        var score = 0
        if (n.contains("android") || n.contains("apk")) score += 30
        if (version.isNotBlank() && n.contains(version.lowercase())) score += 30
        if (n.contains("stampalbum")) score += 10
        score -= (asset.name.length / 8)
        return score
    }

    fun pickApkAsset(release: Release, version: String? = release.tag): Asset? =
        release.assets.filter(::isApkAsset).maxByOrNull { assetScore(it, version.orEmpty()) }

    fun pickChecksumAsset(release: Release): Asset? =
        release.assets.filter(::isChecksumAsset).minByOrNull { it.name.length }

    private fun httpGetPage(url: String, timeoutMs: Int = 12000): String {
        val connection = URL(url).openConnection() as HttpURLConnection
        return try {
            connection.connectTimeout = timeoutMs
            connection.readTimeout = timeoutMs
            connection.requestMethod = "GET"
            connection.setRequestProperty("User-Agent", BROWSER_UA)
            // 注意：不显式发送 Accept: text/html，Gitee 会返回内嵌发行版 JSON 的轻量页面
            if (connection.url.protocol != "https") throw IllegalStateException("仅允许 HTTPS 更新源")
            val code = connection.responseCode
            if (code !in 200..299) throw IllegalStateException("HTTP $code")
            connection.inputStream.use { it.readBytes().toString(Charsets.UTF_8) }
        } finally {
            connection.disconnect()
        }
    }

    /** 提取 marker 之后的平衡 JSON 对象（忽略字符串中的括号）。 */
    private fun extractJsonAfter(text: String, marker: String): String? {
        val idx = text.indexOf(marker)
        if (idx < 0) return null
        val start = idx + marker.length
        var depth = 0
        var inString = false
        var escaped = false
        for (i in start until text.length) {
            val c = text[i]
            if (inString) {
                when {
                    escaped -> escaped = false
                    c == '\\' -> escaped = true
                    c == '"' -> inString = false
                }
            } else {
                when (c) {
                    '"' -> inString = true
                    '{' -> depth++
                    '}' -> {
                        depth--
                        if (depth == 0) return text.substring(start, i + 1)
                    }
                }
            }
        }
        return null
    }

    private fun parseGiteeReleasePage(html: String, fallbackTag: String): Release? {
        val json = extractJsonAfter(html, "\"release\":") ?: return null
        val obj = JSONObject(json)
        val rel = obj.optJSONObject("release") ?: return null
        val tagObj = obj.optJSONObject("tag")
        val tagName = tagObj?.textOrEmpty("name").orEmpty().trim().ifBlank { fallbackTag }
        val assets = mutableListOf<Asset>()
        val files = rel.optJSONArray("attach_files") ?: JSONArray()
        for (i in 0 until files.length()) {
            val item = files.optJSONObject(i) ?: continue
            if (item.optBoolean("censor_failed", false)) continue
            val name = cleanAssetName(item.textOrEmpty("name"))
            var url = item.textOrEmpty("cli_download_url").trim()
            if (url.startsWith("/")) url = "https://gitee.com$url"
            if (name.isNotBlank() && url.startsWith("https://", ignoreCase = true)) {
                assets.add(Asset(name, url, item.optLong("size", 0L)))
            }
        }
        if (tagName.isBlank()) return null
        return Release(
            tag = tagName,
            name = rel.textOrEmpty("title").trim().ifBlank { tagName },
            body = rel.textOrEmpty("description").take(8000),
            draft = false,
            prerelease = rel.optBoolean("is_prerelease", false),
            assets = assets,
            source = "gitee",
        )
    }

    /** Gitee API 返回 403/限流时，从公开发布页与标签页内嵌 JSON 解析发行版。 */
    private fun fetchGiteeHtml(): List<Release> {
        val page = httpGetPage(GITEE_RELEASES)
        val tags = Regex("/releases/tag/([^\"'#?<>\\s]+)").findAll(page)
            .map { it.groupValues[1].trim('/') }
            .filter { it.isNotBlank() }
            .distinct()
            .take(5)
            .toList()
        val out = mutableListOf<Release>()
        for (tag in tags) {
            try {
                val detail = httpGetPage("$GITEE_RELEASES/tag/${Uri.encode(tag)}")
                parseGiteeReleasePage(detail, tag)?.let { out.add(it) }
            } catch (_: Exception) {
            }
        }
        if (out.isEmpty()) throw IllegalStateException("Gitee 页面未解析到发行版")
        return out
    }

    private fun fetchSource(source: String): Pair<List<Release>, String?> {
        val (url, key) = when (source) {
            "gitee" -> GITEE_API to "gitee"
            "github" -> GITHUB_API to "github"
            else -> return emptyList<Release>() to "未知更新源"
        }
        return try {
            parseReleases(fetchText(url), key) to null
        } catch (e: Exception) {
            if (key == "gitee") {
                try {
                    fetchGiteeHtml() to null
                } catch (e2: Exception) {
                    emptyList<Release>() to "$key：${e2.message ?: e.message ?: "请求失败"}"
                }
            } else {
                emptyList<Release>() to "$key：${e.message ?: "请求失败"}"
            }
        }
    }

    private fun fetchAll(source: String): Pair<List<Release>, List<String>> {
        val wanted = when (source) {
            "gitee" -> listOf("gitee")
            "github" -> listOf("github")
            else -> listOf("gitee", "github")
        }
        val releases = mutableListOf<Release>()
        val errors = mutableListOf<String>()
        val pool = Executors.newFixedThreadPool(wanted.size)
        try {
            val futures = wanted.map { key -> pool.submit(Callable { fetchSource(key) }) }
            futures.forEach { future ->
                try {
                    val (list, error) = future.get(22, TimeUnit.SECONDS)
                    releases.addAll(list)
                    if (error != null) errors.add(error)
                } catch (e: Exception) {
                    errors.add(e.message ?: "更新源请求超时")
                }
            }
        } finally {
            pool.shutdownNow()
        }
        return releases to errors
    }

    fun checkForUpdate(context: Context, source: String = "auto"): UpdateInfo {
        val current = currentVersion(context)
        return checkForUpdateVersion(current, source)
    }

    fun checkForUpdateVersion(current: String, source: String = "auto", timeoutMs: Int = 15000): UpdateInfo {
        val (releases, errors) = fetchAll(source)
        if (releases.isEmpty()) {
            return UpdateInfo(ok = false, current = current, available = false,
                errors = errors.ifEmpty { listOf("未获取到 Release 数据") })
        }
        val candidates = releases.filter { !it.draft && !it.prerelease && isApkAsset(pickApkAsset(it) ?: return@filter false) }
            .filter { it.tag.isNotBlank() }
        val latest = candidates.maxWithOrNull(compareBy<Release> { parseVersion(it.tag).joinToString(".") { n -> "%05d".format(n) } }
            .thenBy { if (it.source == "gitee") 1 else 0 }
            .thenBy { it.tag })
        if (latest == null) {
            return UpdateInfo(ok = true, current = current, available = false, errors = errors)
        }
        val asset = pickApkAsset(latest, latest.tag) ?: return UpdateInfo(ok = true, current = current, available = false, errors = errors)
        return UpdateInfo(
            ok = true,
            current = current,
            available = isNewer(latest.tag, current),
            latest = latest.tag.trim().removePrefix("v").removePrefix("V"),
            releaseName = latest.name,
            notes = latest.body.trim(),
            asset = asset,
            checksum = pickChecksumAsset(latest),
            source = latest.source,
            errors = errors,
        )
    }

    fun sha256Hex(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(bytes)
        .joinToString("") { "%02x".format(it) }

    fun sha256Hex(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(256 * 1024)
            while (true) {
                val read = input.read(buffer)
                if (read <= 0) break
                digest.update(buffer, 0, read)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    /** 解析 SHA256SUMS.txt：支持“hash  文件名”和“SHA256 (文件名) = hash”两种格式。 */
    fun expectedHash(text: String, assetName: String): String? {
        val lines = text.lines().map { it.trim() }.filter { it.isNotEmpty() && !it.startsWith("#") }
        for (line in lines) {
            val hashes = Regex("[A-Fa-f0-9]{64}").findAll(line).map { it.value.lowercase() }.toList()
            if (hashes.isEmpty()) continue
            val lower = line.lowercase()
            val mentions = lower.contains(assetName.lowercase())
            val paren = Regex("sha256\\s*\\(([^)]+)\\)").find(lower)?.groupValues?.getOrNull(1)?.trim()
            if (mentions || (paren != null && assetName.lowercase().endsWith(paren))) return hashes.first()
        }
        if (lines.size == 1) {
            return Regex("[A-Fa-f0-9]{64}").find(lines[0])?.value?.lowercase()
        }
        return null
    }

    fun safeFileName(name: String): String {
        val clean = name.replace(Regex("[^A-Za-z0-9._-]"), "_").trim('_', '.')
        return clean.ifBlank { "StampAlbum-Android.apk" }.take(120)
    }

    fun updatesDir(context: Context): File = File(context.cacheDir, "updates")

    /**
     * 下载 APK 到应用缓存目录下的 updates/，先写 .part 再原子改名。
     * 若 Release 提供 SHA-256 校验文件，则强制比对；不匹配会删除临时文件并抛错。
     */
    fun downloadUpdate(
        info: UpdateInfo, destDir: File,
        progress: (downloaded: Long, total: Long) -> Unit = { _, _ -> },
    ): File {
        val asset = info.asset ?: throw IllegalArgumentException("该版本没有可用的安卓安装包")
        if (!asset.url.startsWith("https://", ignoreCase = true)) throw IllegalArgumentException("仅允许 HTTPS 下载")
        if (asset.size > MAX_ASSET_BYTES) throw IllegalArgumentException("安装包体积超出安全上限")
        destDir.mkdirs()
        val target = File(destDir, safeFileName(asset.name))
        val part = File(destDir, target.name + ".part")
        if (part.exists()) part.delete()

        val connection = URL(asset.url).openConnection() as HttpURLConnection
        try {
            connection.connectTimeout = 15000
            connection.readTimeout = 60000
            connection.instanceFollowRedirects = true
            connection.setRequestProperty("User-Agent", UA)
            connection.setRequestProperty(
                "Accept",
                if (asset.url.startsWith("https://api.github.com/") && asset.url.contains("/releases/assets/"))
                    "application/octet-stream"
                else "*/*",
            )
            val code = connection.responseCode
            if (code !in 200..299) throw IllegalStateException("下载失败：HTTP $code")
            if (connection.url.protocol != "https") throw IllegalStateException("重定向到了非 HTTPS 地址")
            val total = connection.contentLengthLong.takeIf { it > 0 } ?: asset.size
            if (total > MAX_ASSET_BYTES) throw IllegalArgumentException("安装包体积超出安全上限")
            var downloaded = 0L
            connection.inputStream.use { input ->
                part.outputStream().use { output ->
                    val buffer = ByteArray(128 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read <= 0) break
                        downloaded += read
                        if (downloaded > MAX_ASSET_BYTES) throw IllegalArgumentException("安装包体积超出安全上限")
                        output.write(buffer, 0, read)
                        progress(downloaded, maxOf(total, downloaded))
                    }
                }
            }
            if (downloaded <= 0L) throw IllegalStateException("下载内容为空")
            val head = ByteArray(2)
            part.inputStream().use { it.read(head) }
            if (!(head[0] == 'P'.code.toByte() && head[1] == 'K'.code.toByte())) {
                throw IllegalStateException("下载文件不是有效的 APK（ZIP 校验失败）")
            }
            val checksumAsset = info.checksum
            if (checksumAsset != null) {
                val expected = expectedHash(fetchText(checksumAsset.url), asset.name)
                    ?: throw IllegalStateException("校验文件中未找到 ${asset.name} 的 SHA-256，已中止安装")
                val actual = sha256Hex(part)
                if (!actual.equals(expected, ignoreCase = true)) {
                    throw IllegalStateException("安装包 SHA-256 校验失败，已删除下载文件")
                }
            }
            if (target.exists()) target.delete()
            if (!part.renameTo(target)) {
                part.copyTo(target, overwrite = true); part.delete()
            }
            return target
        } catch (e: Exception) {
            if (part.exists()) part.delete()
            throw e
        } finally {
            connection.disconnect()
        }
    }

    fun canInstallPackages(context: Context): Boolean {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.O || context.packageManager.canRequestPackageInstalls()
    }

    /** 调起系统安装界面；若尚未授予“安装未知应用”权限，先跳到授权页并返回 false。 */
    fun installApk(context: Context, apk: File): Boolean {
        if (!apk.exists()) throw IllegalArgumentException("安装包不存在，请重新下载")
        if (!canInstallPackages(context)) {
            val intent = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(intent)
            return false
        }
        val uri: Uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", apk)
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(intent)
        return true
    }

    fun releasePage(source: String): String = if (source == "github") GITHUB_RELEASES else GITEE_RELEASES
}