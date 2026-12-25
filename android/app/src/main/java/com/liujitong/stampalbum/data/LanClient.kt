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
import java.net.InetAddress
import java.net.URL
import java.net.URLDecoder
import java.net.URLEncoder
import java.time.LocalDate
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

data class LanPeer(val name: String, val ip: String, val port: Int = 8765, val deviceId: String = "")
data class LanSyncReport(
    val remoteName: String, val pulled: Int, val pushed: Int,
    val imagesDown: Int, val imagesUp: Int, val conflicts: Int, val message: String,
)

/** 局域网直传 v2 客户端：UDP 发现、PIN 配对、HMAC 签名、ETag 快照、LWW 智能双向合并与戳图传输。 */
object LanClient {
    private const val MAGIC = "STAMPALBUM_DISCOVER_V2"
    private const val PROTOCOL = 2

    fun hmacHex(token: String, body: ByteArray): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(token.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        return mac.doFinal(body).joinToString("") { "%02x".format(it) }
    }

    fun discover(timeoutMs: Int = 1600): List<LanPeer> {
        val found = linkedMapOf<String, LanPeer>()
        try {
            DatagramSocket().use { socket ->
                socket.broadcast = true
                socket.soTimeout = 400
                val data = MAGIC.toByteArray(Charsets.UTF_8)
                val targets = mutableSetOf("255.255.255.255")
                runCatching {
                    val local = socket.localAddress?.hostAddress ?: ""
                    val parts = local.split(".")
                    if (parts.size == 4) targets.add(parts[0] + "." + parts[1] + "." + parts[2] + ".255")
                }
                targets.forEach { target ->
                    runCatching { socket.send(DatagramPacket(data, data.size, InetAddress.getByName(target), 8766)) }
                }
                val deadline = System.currentTimeMillis() + timeoutMs
                while (System.currentTimeMillis() < deadline) {
                    val buffer = ByteArray(1024)
                    val packet = DatagramPacket(buffer, buffer.size)
                    try { socket.receive(packet) } catch (_: Exception) { break }
                    val text = String(packet.data, 0, packet.length, Charsets.UTF_8)
                    val json = runCatching { JSONObject(text) }.getOrNull() ?: continue
                    if (json.optString("app") != "StampAlbum") continue
                    val ip = packet.address.hostAddress ?: continue
                    val peer = LanPeer(json.optString("name").ifBlank { ip }, ip, json.optInt("port", 8765), json.optString("device_id"))
                    found["$ip:${peer.port}"] = peer
                }
            }
        } catch (_: Exception) {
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

    fun handshake(host: String, port: Int, pin: String, deviceId: String, deviceName: String): JSONObject {
        val body = JSONObject().put("pin", pin).put("device_id", deviceId).put("device_name", deviceName)
            .toString().toByteArray(Charsets.UTF_8)
        val (code, bytes, _) = request("POST", "http://$host:$port/api/handshake", body,
            mapOf("Content-Type" to "application/json; charset=utf-8"))
        if (code !in 200..299) throw IllegalStateException(errorMessage(bytes, code))
        val json = JSONObject(String(bytes, Charsets.UTF_8))
        if (json.optInt("protocol", 1) < PROTOCOL) throw IllegalStateException("电脑端版本过旧，请升级到 v3.0 及以上")
        return json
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
        progress("正在配对…")
        val handshake = handshake(host, port, pin, localDevice, android.os.Build.MODEL ?: "Android")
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