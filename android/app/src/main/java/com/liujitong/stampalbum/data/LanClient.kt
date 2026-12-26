package com.liujitong.stampalbum.data

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.InetAddress
import java.net.NetworkInterface
import java.net.URL
import java.net.URLDecoder
import java.net.URLEncoder
import java.time.LocalDate
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

data class LanPeer(val name: String, val ip: String, val port: Int = 8765, val deviceId: String = "")
data class LanSyncReport(
    val remoteName: String, val pulled: Int, val pushed: Int,
    val imagesDown: Int, val imagesUp: Int, val conflicts: Int, val message: String,
)
class LanTrustExpiredException(message: String) : IllegalStateException(message)

/** 局域网直传 v2 客户端：UDP 发现、PIN 配对、HMAC 签名、ETag 快照、LWW 智能双向合并与戳图传输。 */
object LanClient {
    private const val MAGIC = "STAMPALBUM_DISCOVER_V2"
    private const val PROTOCOL = 2
    private const val TRUST_PREFS = "stampalbum_lan_trust"
    private const val MAX_SCAN_PREFIXES = 3

    fun hmacHex(token: String, body: ByteArray): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(token.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        return mac.doFinal(body).joinToString("") { "%02x".format(it) }
    }

    // ------------------------------------------------------------ 长期信任（免配对码）
    private fun trustPrefs(context: Context) =
        context.getSharedPreferences(TRUST_PREFS, Context.MODE_PRIVATE)

    fun trustedRecords(context: Context): List<JSONObject> {
        val all = trustPrefs(context).all
        return all.values.mapNotNull { value ->
            val raw = value as? String ?: return@mapNotNull null
            runCatching { JSONObject(raw) }.getOrNull()?.takeIf { it.optString("secret").isNotBlank() }
        }
    }

    fun trustedIds(context: Context): Set<String> =
        trustedRecords(context).map { it.optString("device_id") }.filter { it.isNotBlank() }.toSet()

    fun loadTrustSecret(context: Context, pcDeviceId: String): String? {
        if (pcDeviceId.isBlank()) return null
        return runCatching {
            val raw = trustPrefs(context).getString("trust_$pcDeviceId", null)
            if (raw.isNullOrBlank()) null else JSONObject(raw).optString("secret").takeIf { it.isNotBlank() }
        }.getOrNull()
    }

    fun saveTrust(context: Context, pcDeviceId: String, secret: String, name: String, host: String, port: Int) {
        if (pcDeviceId.isBlank() || secret.isBlank()) return
        val json = JSONObject().apply {
            put("device_id", pcDeviceId)
            put("secret", secret)
            put("name", name)
            put("host", host)
            put("port", port)
            put("saved_at", System.currentTimeMillis())
        }
        trustPrefs(context).edit().putString("trust_$pcDeviceId", json.toString()).apply()
    }

    fun removeTrust(context: Context, pcDeviceId: String) {
        if (pcDeviceId.isBlank()) return
        trustPrefs(context).edit().remove("trust_$pcDeviceId").apply()
    }

    fun clearAllTrust(context: Context) {
        trustPrefs(context).edit().clear().apply()
    }

    // ------------------------------------------------------------ 热点/局域网地址扫描
    internal fun scanPrefixFor(ip: String): String? {
        val clean = ip.trim().substringBefore("/").substringBefore(":")
        val parts = clean.split(".")
        if (parts.size != 4) return null
        val nums = parts.map { it.toIntOrNull() ?: return null }
        if (nums.any { it !in 0..255 }) return null
        if (nums[0] == 127 || (nums[0] == 169 && nums[1] == 254)) return null
        return "${nums[0]}.${nums[1]}.${nums[2]}"
    }

    internal fun subnetPrefixes(addresses: List<String>): List<String> =
        addresses.mapNotNull { scanPrefixFor(it) }.distinct().take(MAX_SCAN_PREFIXES)

    private fun localIpv4Addresses(): List<String> {
        val result = mutableListOf<String>()
        try {
            val interfaces = NetworkInterface.getNetworkInterfaces() ?: return result
            while (interfaces.hasMoreElements()) {
                val nif = interfaces.nextElement()
                if (!nif.isUp || nif.isLoopback) continue
                val name = nif.name.lowercase()
                if (name.startsWith("rmnet") || name.startsWith("ccmni") || name.startsWith("tun") ||
                    name.startsWith("ppp") || name.startsWith("dummy")) continue
                for (address in nif.inetAddresses) {
                    val ipv4 = address as? Inet4Address ?: continue
                    val host = ipv4.hostAddress
                    if (ipv4.isLoopbackAddress || host.isNullOrBlank()) continue
                    result.add(host)
                }
            }
        } catch (_: Exception) {
        }
        return result
    }

    private fun parseHostPort(text: String, defaultPort: Int = 8765): Pair<String, Int> {
        val raw = text.trim().removePrefix("http://").substringBefore("/")
        val host = raw.substringBefore(":")
        val port = if (raw.count { it == ':' } == 1) raw.substringAfter(":").toIntOrNull() ?: defaultPort else defaultPort
        return host to port
    }

    private fun probePeer(host: String, port: Int = 8765, timeoutMs: Int = 350): LanPeer? {
        if (host.isBlank()) return null
        return runCatching {
            val (code, bytes, _) = request(
                "GET", "http://$host:$port/api/info", null, emptyMap(),
                connectTimeout = timeoutMs, readTimeout = timeoutMs + 120,
            )
            if (code !in 200..299) return null
            val json = JSONObject(String(bytes, Charsets.UTF_8))
            if (json.optString("app") != "StampAlbum") return null
            LanPeer(
                json.optString("name").ifBlank { host }, host, port,
                json.optString("device_id"),
            )
        }.getOrNull()
    }

    /**
     * 自动发现：
     * 1) 先探测已信任/上次连接的电脑 IP（最快，无需广播）；
     * 2) UDP 广播 + 各网卡 /24 定向广播；
     * 3) 未发现时并发 TCP 扫描本机各网卡所在 /24（覆盖手机开热点给电脑的场景）。
     */
    fun discover(context: Context? = null, timeoutMs: Int = 1600): List<LanPeer> {
        val found = linkedMapOf<String, LanPeer>()
        val savedHosts = mutableListOf<Pair<String, Int>>()

        if (context != null) {
            trustedRecords(context).forEach { rec ->
                val host = rec.optString("host")
                val port = rec.optInt("port", 8765)
                if (host.isNotBlank()) savedHosts.add(host to port)
            }
            val last = context.getSharedPreferences("stampalbum", Context.MODE_PRIVATE)
                .getString("lan_ip", "") ?: ""
            if (last.isNotBlank()) savedHosts.add(parseHostPort(last))
        }
        savedHosts.distinct().take(4).forEach { (host, port) ->
            probePeer(host, port, 300)?.let { found["${it.ip}:${it.port}"] = it }
        }

        // UDP 广播（同一 Wi-Fi 下秒级发现）
        runCatching {
            DatagramSocket().use { socket ->
                socket.broadcast = true
                val data = MAGIC.toByteArray(Charsets.UTF_8)
                val targets = mutableSetOf("255.255.255.255")
                localIpv4Addresses().forEach { ip ->
                    scanPrefixFor(ip)?.let { targets.add("$it.255") }
                }
                runCatching {
                    val local = socket.localAddress?.hostAddress ?: ""
                    scanPrefixFor(local)?.let { targets.add("$it.255") }
                }
                targets.forEach { target ->
                    runCatching {
                        socket.send(DatagramPacket(data, data.size, InetAddress.getByName(target), 8766))
                    }
                }
                val deadline = System.currentTimeMillis() + timeoutMs
                while (System.currentTimeMillis() < deadline) {
                    val remaining = (deadline - System.currentTimeMillis()).toInt()
                    if (remaining <= 0) break
                    socket.soTimeout = remaining.coerceAtMost(280)
                    val buffer = ByteArray(1024)
                    val packet = DatagramPacket(buffer, buffer.size)
                    try {
                        socket.receive(packet)
                    } catch (_: java.net.SocketTimeoutException) {
                        if (found.isNotEmpty()) break
                        continue
                    } catch (_: Exception) {
                        break
                    }
                    val text = String(packet.data, 0, packet.length, Charsets.UTF_8)
                    val json = runCatching { JSONObject(text) }.getOrNull() ?: continue
                    if (json.optString("app") != "StampAlbum") continue
                    val ip = packet.address.hostAddress ?: continue
                    val peer = LanPeer(
                        json.optString("name").ifBlank { ip }, ip, json.optInt("port", 8765),
                        json.optString("device_id"),
                    )
                    found["$ip:${peer.port}"] = peer
                }
            }
        }

        // UDP 被热点/系统拦截时，扫描本机所在网段（覆盖手机热点 192.168.43.x 等）
        if (found.isEmpty()) {
            val ips = localIpv4Addresses()
            val prefixes = linkedSetOf<String>()
            savedHosts.forEach { (host, _) -> scanPrefixFor(host)?.let { prefixes.add(it) } }
            prefixes.addAll(subnetPrefixes(ips))
            if (prefixes.isEmpty()) prefixes.addAll(listOf("192.168.43", "192.168.44", "192.168.137"))
            val scanList = prefixes.distinct().take(MAX_SCAN_PREFIXES)
            val executor = Executors.newFixedThreadPool(48)
            try {
                val futures = scanList.flatMap { p -> (1..254).map { "$p.$it" } }.map { host ->
                    executor.submit<LanPeer?> { probePeer(host, 8765, 220) }
                }
                val deadline = System.currentTimeMillis() + 4000
                for (future in futures) {
                    val remaining = deadline - System.currentTimeMillis()
                    if (remaining <= 0) break
                    val peer = runCatching { future.get(remaining, TimeUnit.MILLISECONDS) }.getOrNull() ?: continue
                    found["${peer.ip}:${peer.port}"] = peer
                }
            } finally {
                executor.shutdownNow()
            }
        }
        return found.values.toList()
    }

    private fun request(
        method: String, url: String, body: ByteArray?, headers: Map<String, String>,
        connectTimeout: Int = 5000, readTimeout: Int = 60000,
    ): Triple<Int, ByteArray, Map<String, String>> {
        val conn = URL(url).openConnection() as HttpURLConnection
        return try {
            conn.requestMethod = method
            conn.connectTimeout = connectTimeout
            conn.readTimeout = readTimeout
            headers.forEach { (k, v) -> conn.setRequestProperty(k, v) }
            if (body != null) {
                conn.doOutput = true
                conn.outputStream.use { it.write(body) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val bytes = stream?.use { it.readBytes() } ?: ByteArray(0)
            val responseHeaders = conn.headerFields.mapValues { (_, v) -> v.joinToString(",") }
            Triple(code, bytes, responseHeaders)
        } finally {
            conn.disconnect()
        }
    }

    private fun errorMessage(bytes: ByteArray, code: Int): String {
        val text = runCatching { String(bytes, Charsets.UTF_8) }.getOrDefault("")
        val json = runCatching { JSONObject(text) }.getOrNull()
        return json?.optString("error")?.takeIf { it.isNotBlank() } ?: "HTTP $code"
    }

    fun handshake(
        host: String, port: Int, pin: String, deviceId: String, deviceName: String,
        trustSecret: String? = null,
    ): JSONObject {
        val body = JSONObject().apply {
            put("pin", pin)
            put("device_id", deviceId)
            put("device_name", deviceName)
            if (!trustSecret.isNullOrBlank()) put("trust_secret", trustSecret)
        }.toString().toByteArray(Charsets.UTF_8)
        val (code, bytes, _) = request("POST", "http://$host:$port/api/handshake", body,
            mapOf("Content-Type" to "application/json; charset=utf-8"))
        if (code !in 200..299) {
            val json = runCatching { JSONObject(String(bytes, Charsets.UTF_8)) }.getOrNull()
            val message = json?.optString("error")?.takeIf { it.isNotBlank() } ?: errorMessage(bytes, code)
            if (json?.optBoolean("trust_failed") == true) throw LanTrustExpiredException(message)
            throw IllegalStateException(message)
        }
        val json = JSONObject(String(bytes, Charsets.UTF_8))
        if (json.optInt("protocol", 1) < PROTOCOL) throw IllegalStateException("电脑端版本过旧，请升级到 v3.0 及以上")
        return json
    }

    private fun fetchInfo(host: String, port: Int): JSONObject {
        val (code, bytes, _) = request(
            "GET", "http://$host:$port/api/info", null, emptyMap(),
            connectTimeout = 2500, readTimeout = 4000,
        )
        if (code !in 200..299) return JSONObject()
        return runCatching { JSONObject(String(bytes, Charsets.UTF_8)) }.getOrDefault(JSONObject())
    }

    private fun fetchSnapshot(host: String, port: Int, token: String): JSONObject {
        val (code, bytes, _) = request("GET", "http://$host:$port/api/snapshot", null, mapOf("X-Auth" to token))
        if (code !in 200..299) throw IllegalStateException(errorMessage(bytes, code))
        return JSONObject(String(bytes, Charsets.UTF_8))
    }

    private fun applyPayload(host: String, port: Int, token: String, payload: JSONObject): JSONObject {
        val body = payload.toString().toByteArray(Charsets.UTF_8)
        val (code, bytes, _) = request("POST", "http://$host:$port/api/apply", body, mapOf(
            "Content-Type" to "application/json; charset=utf-8",
            "X-Auth" to token, "X-Sign" to hmacHex(token, body),
        ))
        if (code !in 200..299) throw IllegalStateException(errorMessage(bytes, code))
        return JSONObject(String(bytes, Charsets.UTF_8))
    }

    private fun header(headers: Map<String, String>, name: String): String =
        headers.entries.firstOrNull { it.key.equals(name, true) }?.value?.trim() ?: ""

    private fun downloadImage(host: String, port: Int, token: String, uid: String): Triple<ByteArray, String, String> {
        val (code, bytes, headers) = request("GET", "http://$host:$port/api/image/$uid", null,
            mapOf("X-Auth" to token), readTimeout = 120000)
        if (code !in 200..299) throw IllegalStateException(errorMessage(bytes, code))
        val sha = header(headers, "X-Sha256")
        val rawName = header(headers, "X-Image-Name")
        val name = runCatching { URLDecoder.decode(rawName, "UTF-8") }.getOrDefault(rawName)
        return Triple(bytes, sha, name)
    }

    private fun uploadImage(
        host: String, port: Int, token: String, uid: String, officeUid: String,
        sha: String, updatedAt: String, name: String, bytes: ByteArray,
    ): String {
        val headers = mutableMapOf(
            "Content-Type" to "application/octet-stream",
            "X-Auth" to token, "X-Sign" to hmacHex(token, bytes),
            "X-Image-Uid" to uid, "X-Office-Uid" to officeUid,
            "X-Sha256" to sha, "X-Updated-At" to updatedAt,
        )
        if (name.isNotBlank()) headers["X-Image-Name"] = URLEncoder.encode(name, "UTF-8")
        val (code, response, _) = request("POST", "http://$host:$port/api/image", bytes, headers, readTimeout = 120000)
        if (code !in 200..299) throw IllegalStateException(errorMessage(response, code))
        return runCatching { JSONObject(String(response, Charsets.UTF_8)).optString("result") }.getOrDefault("added")
    }

    private fun Cursor.text(column: String): String? {
        val index = getColumnIndex(column)
        return if (index < 0 || isNull(index)) null else getString(index)
    }

    private fun Cursor.intOr(column: String, fallback: Int): Int {
        val index = getColumnIndex(column)
        return if (index < 0 || isNull(index)) fallback else getInt(index)
    }

    private fun ts(value: String?): String = value ?: "0000-01-01T00:00:00.000Z"

    /**
     * 一键智能同步：
     * 1) 拉取快照，按 LWW（同毫秒按 device_id 字典序）合并到手机；
     * 2) 将手机端更新/新增（含软删除墓碑）签名提交到电脑；
     * 3) 双向补齐戳图（下载校验 SHA-256，上传校验 SHA-256）。
     */
    fun syncAll(context: Context, repo: Repository, host: String, port: Int, pin: String, progress: (String) -> Unit): LanSyncReport {
        val db = repo.sqlite()
        val localDevice = repo.deviceId()
        val modelName = android.os.Build.MODEL ?: "Android"
        // 先读取电脑端公开信息，用 device_id 查找本机保存的信任密钥（不传输 PIN）
        val pcInfo = fetchInfo(host, port)
        val pcId = pcInfo.optString("device_id")
        val pcName = pcInfo.optString("device_name").ifBlank { pcInfo.optString("name").ifBlank { host } }
        val savedSecret = loadTrustSecret(context, pcId)
        var handshake: JSONObject
        if (!savedSecret.isNullOrBlank()) {
            progress("已信任电脑，免配对码连接中…")
            try {
                handshake = handshake(host, port, "", localDevice, modelName, savedSecret)
            } catch (_: LanTrustExpiredException) {
                removeTrust(context, pcId)
                if (pin.length != 6) {
                    throw IllegalStateException("电脑端已清除信任，请重新输入 6 位配对码")
                }
                progress("信任已失效，使用配对码重新配对…")
                handshake = handshake(host, port, pin, localDevice, modelName, null)
            }
        } else {
            if (pin.length != 6) throw IllegalStateException("首次连接请输入电脑端显示的 6 位配对码")
            progress("首次配对中…")
            handshake = handshake(host, port, pin, localDevice, modelName, null)
        }
        val freshSecret = handshake.optString("device_secret")
        if (freshSecret.isNotBlank() && pcId.isNotBlank()) {
            saveTrust(context, pcId, freshSecret, pcName, host, port)
        }
        val token = handshake.getString("token")
        progress("正在获取电脑端快照…")
        val snapshot = fetchSnapshot(host, port, token)
        val remoteDevice = snapshot.optString("device_id")
        val remoteName = snapshot.optString("device_name").ifBlank { host }
        val remoteOffices = mutableMapOf<String, JSONObject>()
        snapshot.optJSONArray("offices")?.let { arr ->
            for (i in 0 until arr.length()) arr.optJSONObject(i)?.let { o -> remoteOffices[o.optString("uid")] = o }
        }
        val remotePms = mutableMapOf<String, JSONObject>()
        snapshot.optJSONArray("postmarks")?.let { arr ->
            for (i in 0 until arr.length()) arr.optJSONObject(i)?.let { o -> remotePms[o.optString("office_uid")] = o }
        }
        val remoteImages = mutableMapOf<String, JSONObject>()
        snapshot.optJSONArray("images")?.let { arr ->
            for (i in 0 until arr.length()) arr.optJSONObject(i)?.let { o -> remoteImages[o.optString("uid")] = o }
        }

        var pulled = 0; var pushed = 0; var conflicts = 0; var imagesDown = 0; var imagesUp = 0
        val today = LocalDate.now().toString()
        data class LocalImg(val id: Long, val ts: String, val hasBlob: Boolean, val deletedAt: String?)
        val localImages = mutableMapOf<String, LocalImg>()
        val downloadList = mutableListOf<String>()

        db.beginTransaction()
        try {
            // ---------- 1) 合并网点 ----------
            progress("正在合并网点…")
            data class LocalOffice(val id: Long, val uid: String, val ts: String, val deletedAt: String?)
            val localByUid = mutableMapOf<String, LocalOffice>()
            val natural = mutableMapOf<String, String>()
            db.rawQuery("SELECT ID, UID, Province, City, County, Sitename, UpdatedAt, DeletedAt FROM PostOfficeInformation", null).use { c ->
                while (c.moveToNext()) {
                    val uid = c.getString(1) ?: continue
                    localByUid[uid] = LocalOffice(c.getLong(0), uid, ts(c.getString(6)), c.getString(7))
                    if (c.getString(7) == null) natural[listOf(c.getString(2), c.getString(3), c.getString(4), c.getString(5)).joinToString("|")] = uid
                }
            }
            remoteOffices.forEach { (uid, item) ->
                val incomingTs = ts(item.optString("updated_at").takeIf { it.isNotBlank() })
                val deleted = item.optString("deleted_at").takeIf { it.isNotBlank() && !item.isNull("deleted_at") }
                if (deleted == null && Regions.isExcludedProvince(item.optString("province"))) return@forEach
                var local = localByUid[uid]
                if (local == null && uid.isBlank()) return@forEach
                val values = ContentValues().apply {
                    put("Province", item.optString("province")); put("City", item.optString("city"))
                    put("County", item.optString("county")); put("Sitename", item.optString("sitename"))
                    put("ZipCode", item.optString("zipcode")); put("Jinrong", item.optString("jinrong"))
                    put("Address", item.optString("address")); put("Phone", item.optString("phone"))
                    put("Time", item.optString("time")); put("SiteSuffix", item.optString("site_suffix"))
                    put("Update_time", item.optString("update_time").ifBlank { today })
                    put("UpdatedAt", incomingTs)
                    if (deleted == null) putNull("DeletedAt") else put("DeletedAt", deleted)
                    put("Favorite", item.optInt("favorite", 0))
                    if (item.has("open_hours")) put("OpenHours", item.optString("open_hours")) else if (local == null) putNull("OpenHours")
                    if (item.has("open_days")) {
                        val arr = item.optJSONArray("open_days")
                        val flags = Schedule.emptyFlags().toMutableList()
                        if (arr != null) for (i in 0 until minOf(7, arr.length())) {
                            flags[i] = if (arr.isNull(i)) null else arr.optInt(i, -1).takeIf { it == 0 || it == 1 }
                        }
                        flags.forEachIndexed { i, flag ->
                            if (flag == null) putNull(Schedule.DAY_COLUMNS[i]) else put(Schedule.DAY_COLUMNS[i], flag)
                        }
                    } else if (local == null) {
                        Schedule.DAY_COLUMNS.forEach { putNull(it) }
                    }
                }
                if (local == null) {
                    if (deleted == null && uid.isNotBlank()) {
                        values.put("UID", uid)
                        db.insert("PostOfficeInformation", null, values)
                        localByUid[uid] = LocalOffice(-1, uid, incomingTs, null)
                        pulled++
                    }
                } else {
                    val localTs = local.ts
                    var wins = incomingTs > localTs
                    if (incomingTs == localTs && remoteDevice.isNotBlank() && localDevice.isNotBlank() && remoteDevice > localDevice) {
                        wins = true
                        conflicts++
                    }
                    if (wins) {
                        db.update("PostOfficeInformation", values, "ID=?", arrayOf(local.id.toString()))
                        localByUid[uid] = local.copy(ts = incomingTs, deletedAt = deleted)
                        pulled++
                    }
                }
            }

            // ---------- 2) 合并跑戳 ----------
            progress("正在合并跑戳记录…")
            data class LocalPm(val officeId: Long, val ts: String)
            val officeIdByUid = mutableMapOf<String, Long>()
            db.rawQuery("SELECT ID, UID FROM PostOfficeInformation", null).use { c ->
                while (c.moveToNext()) c.getString(1)?.let { officeIdByUid[it] = c.getLong(0) }
            }
            val pmByOffice = mutableMapOf<Long, LocalPm>()
            db.rawQuery("SELECT PostOfficeID, UpdatedAt FROM Postmark", null).use { c ->
                while (c.moveToNext()) pmByOffice[c.getLong(0)] = LocalPm(c.getLong(0), ts(c.getString(1)))
            }
            remotePms.forEach { (officeUid, item) ->
                val officeId = officeIdByUid[officeUid] ?: return@forEach
                val incomingTs = ts(item.optString("updated_at"))
                val local = pmByOffice[officeId]
                var wins = local == null || incomingTs > local.ts ||
                    (incomingTs == local.ts && remoteDevice.isNotBlank() && localDevice.isNotBlank() && remoteDevice > localDevice)
                if (local != null && incomingTs == local.ts) conflicts += 0
                if (!wins) return@forEach
                val values = ContentValues().apply {
                    put("PostOfficeID", officeId)
                    put("Status_ri", item.optInt("status_ri")); put("Status_jing", item.optInt("status_jing"))
                    put("Note", item.optString("note")); put("JingInformation", item.optString("jing_information"))
                    if (item.has("jing_cards")) put("JingCards", item.optString("jing_cards")) else if (local == null) put("JingCards", "")
                    put("Update_time", item.optString("update_time").ifBlank { today })
                    put("UpdatedAt", incomingTs); put("PostOfficeUID", officeUid)
                    if (item.optString("deleted_at").isNotBlank() && !item.isNull("deleted_at")) put("DeletedAt", item.optString("deleted_at")) else putNull("DeletedAt")
                    if (item.optString("uid").isNotBlank()) put("UID", item.optString("uid"))
                    else if (local == null) put("UID", StampDb.uuid())
                }
                if (local == null) {
                    values.put("PostOfficeID", officeId)
                    db.insertWithOnConflict("Postmark", null, values, SQLiteDatabase.CONFLICT_REPLACE)
                    pmByOffice[officeId] = LocalPm(officeId, incomingTs)
                } else {
                    db.update("Postmark", values, "PostOfficeID=?", arrayOf(officeId.toString()))
                    pmByOffice[officeId] = local.copy(ts = incomingTs)
                }
                pulled++
            }

            // ---------- 3) 戳图元数据与下载 ----------
            progress("正在对比戳图…")
            db.rawQuery("SELECT ID, UID, UpdatedAt, DeletedAt, length(img) FROM Image", null).use { c ->
                while (c.moveToNext()) {
                    val uid = c.getString(1) ?: continue
                    localImages[uid] = LocalImg(c.getLong(0), ts(c.getString(2)), c.getLong(4) > 0 && c.getString(3) == null, c.getString(3))
                }
            }
            remoteImages.forEach { (uid, item) ->
                val local = localImages[uid]
                val remoteTs = ts(item.optString("updated_at"))
                val remoteDeleted = item.optString("deleted_at").takeIf { !item.isNull("deleted_at") && it.isNotBlank() }
                val remoteName = item.optString("name").trim().take(80)
                when {
                    local == null && remoteDeleted == null && item.optBoolean("has_blob") -> downloadList.add(uid)
                    local != null && remoteDeleted != null && remoteTs > local.ts -> {
                        db.execSQL("UPDATE Image SET DeletedAt=?, UpdatedAt=?, img=NULL WHERE ID=?", arrayOf(remoteDeleted, remoteTs, local.id))
                    }
                    local != null && remoteDeleted == null && item.optBoolean("has_blob") &&
                        (!local.hasBlob || remoteTs > local.ts) -> downloadList.add(uid)
                    local != null && remoteDeleted == null && item.has("name") && remoteTs > local.ts -> {
                        val values = ContentValues().apply {
                            if (remoteName.isBlank()) putNull("Name") else put("Name", remoteName)
                            put("UpdatedAt", remoteTs)
                        }
                        db.update("Image", values, "ID=?", arrayOf(local.id.toString()))
                        pulled++
                    }
                }
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }

        // 下载图片（不在事务中，避免长时间持锁）
        for (uid in downloadList) {
            val item = remoteImages[uid] ?: continue
            progress("正在下载戳图 ${imagesDown + 1}/${downloadList.size}…")
            val (bytes, headerSha, headerName) = downloadImage(host, port, token, uid)
            val expected = item.optString("sha256")
            val actual = StampDb.sha256(bytes)
            if ((expected.isNotBlank() && expected != actual) || (headerSha.isNotBlank() && headerSha != actual)) continue
            val officeUid = item.optString("office_uid")
            val officeId = db.rawQuery("SELECT ID FROM PostOfficeInformation WHERE UID=?", arrayOf(officeUid)).use {
                if (it.moveToFirst()) it.getLong(0) else null
            } ?: continue
            val existing = localImages[uid]
            val imageName = (headerName.ifBlank { item.optString("name") }).trim().take(80)
            val values = ContentValues().apply {
                put("PostOfficeID", officeId); put("PostOfficeUID", officeUid); put("img", bytes)
                put("SHA256", actual); put("UpdatedAt", ts(item.optString("updated_at"))); putNull("DeletedAt")
                if (imageName.isBlank()) putNull("Name") else put("Name", imageName)
            }
            if (existing == null && !uid.isBlank()) {
                values.put("UID", uid)
                db.insert("Image", null, values)
            } else if (existing != null) {
                db.update("Image", values, "ID=?", arrayOf(existing.id.toString()))
            }
            imagesDown++
        }

        // ---------- 4) 推送本地更新到电脑 ----------
        progress("正在上传手机端变更…")
        val pushOffices = JSONArray()
        val pushPms = JSONArray()
        val pushImages = JSONArray()
        val liveImages = mutableListOf<JSONObject>()
        db.rawQuery("SELECT * FROM PostOfficeInformation ORDER BY ID", null).use { c ->
            while (c.moveToNext()) {
                val uid = c.text("UID") ?: continue
                val localTs = ts(c.text("UpdatedAt"))
                val remote = remoteOffices[uid]
                val need = remote == null || localTs > ts(remote.optString("updated_at")) ||
                    (localTs == ts(remote.optString("updated_at")) && localDevice > remoteDevice)
                if (!need) continue
                pushOffices.put(JSONObject().apply {
                    put("uid", uid); put("province", c.text("Province")); put("city", c.text("City"))
                    put("county", c.text("County")); put("sitename", c.text("Sitename"))
                    put("zipcode", c.text("ZipCode")); put("jinrong", c.text("Jinrong"))
                    put("address", c.text("Address")); put("phone", c.text("Phone")); put("time", c.text("Time"))
                    put("site_suffix", c.text("SiteSuffix")); put("update_time", c.text("Update_time"))
                    put("updated_at", localTs); put("deleted_at", c.text("DeletedAt"))
                    val days = JSONArray()
                    Schedule.DAY_COLUMNS.forEach { col ->
                        val idx = c.getColumnIndex(col)
                        val flag = if (idx < 0 || c.isNull(idx)) null else c.getInt(idx)
                        days.put(flag ?: JSONObject.NULL)
                    }
                    put("open_days", days); put("open_hours", c.text("OpenHours") ?: "")
                    put("favorite", c.intOr("Favorite", 0))
                })
            }
        }
        val officeUidById = mutableMapOf<Long, String>()
        db.rawQuery("SELECT ID, UID FROM PostOfficeInformation", null).use { c ->
            while (c.moveToNext()) c.getString(1)?.let { officeUidById[c.getLong(0)] = it }
        }
        db.rawQuery("SELECT * FROM Postmark ORDER BY PostOfficeID", null).use { c ->
            while (c.moveToNext()) {
                val officeUid = c.text("PostOfficeUID") ?: officeUidById[c.getLong(c.getColumnIndexOrThrow("PostOfficeID"))] ?: continue
                val localTs = ts(c.text("UpdatedAt"))
                val remote = remotePms[officeUid]
                val need = remote == null || localTs > ts(remote.optString("updated_at")) ||
                    (localTs == ts(remote.optString("updated_at")) && localDevice > remoteDevice)
                if (!need) continue
                pushPms.put(JSONObject().apply {
                    put("uid", c.text("UID") ?: StampDb.uuid()); put("office_uid", officeUid)
                    put("status_ri", c.intOr("Status_ri", 0)); put("status_jing", c.intOr("Status_jing", 0))
                    put("note", c.text("Note") ?: ""); put("jing_information", c.text("JingInformation") ?: "")
                    put("jing_cards", c.text("JingCards") ?: "")
                    put("update_time", c.text("Update_time")); put("updated_at", localTs)
                    put("deleted_at", c.text("DeletedAt"))
                })
            }
        }
        db.rawQuery("SELECT ID, UID, PostOfficeUID, SHA256, UpdatedAt, DeletedAt, length(img), Name FROM Image ORDER BY ID", null).use { c ->
            while (c.moveToNext()) {
                val uid = c.getString(1) ?: continue
                val localTs = ts(c.getString(4))
                val deleted = c.getString(5)
                val hasBlob = (c.getLong(6) > 0) && deleted == null
                val localName = (c.getString(7) ?: "").trim()
                val remote = remoteImages[uid]
                val remoteTs = ts(remote?.optString("updated_at"))
                val remoteHasBlob = remote?.optBoolean("has_blob") == true
                val remoteMissingBlob = hasBlob && (remote == null || !remoteHasBlob ||
                    localTs > remoteTs || (localTs == remoteTs && localDevice > remoteDevice))
                val needMeta = remote == null || localTs > remoteTs ||
                    (localTs == remoteTs && (remoteHasBlob != hasBlob || remote.optString("name") != localName)) ||
                    remoteMissingBlob
                if (needMeta) {
                    pushImages.put(JSONObject().apply {
                        put("uid", uid); put("office_uid", c.getString(2) ?: JSONObject.NULL)
                        put("sha256", c.getString(3) ?: ""); put("updated_at", localTs)
                        put("deleted_at", deleted ?: JSONObject.NULL); put("name", localName)
                    })
                }
                if (remoteMissingBlob) {
                    liveImages.add(JSONObject().apply {
                        put("uid", uid); put("office_uid", c.getString(2) ?: ""); put("sha", c.getString(3) ?: "")
                        put("updated_at", localTs); put("row_id", c.getLong(0)); put("name", localName)
                    })
                }
            }
        }
        if (pushOffices.length() > 0 || pushPms.length() > 0 || pushImages.length() > 0) {
            val payload = JSONObject().apply {
                put("device_id", localDevice); put("offices", pushOffices); put("postmarks", pushPms); put("images", pushImages)
            }
            applyPayload(host, port, token, payload)
            pushed = pushOffices.length() + pushPms.length()
        }
        // 上传戳图（先应用元数据，确保电脑端已存在网点）
        val uploadTotal = liveImages.size
        var uploadIndex = 0
        for (entry in liveImages) {
            uploadIndex++
            val uid = entry.optString("uid")
            val bytes = repo.imageBytes(entry.optLong("row_id")) ?: continue
            val sha = StampDb.sha256(bytes)
            progress("正在上传戳图 $uploadIndex/$uploadTotal…")
            val result = uploadImage(host, port, token, uid, entry.optString("office_uid"), sha,
                entry.optString("updated_at"), entry.optString("name"), bytes)
            if (result == "added" || result == "updated") imagesUp++
        }
        runCatching { repo.addLog("lan", "局域网同步：从 $remoteName 拉取 $pulled 条，推送 $pushed 条，戳图下载 $imagesDown / 上传 $imagesUp") }
        return LanSyncReport(remoteName, pulled, pushed, imagesDown, imagesUp, conflicts,
            "同步完成：拉取 $pulled 条，推送 $pushed 条，戳图 下载 $imagesDown / 上传 $imagesUp")
    }
}