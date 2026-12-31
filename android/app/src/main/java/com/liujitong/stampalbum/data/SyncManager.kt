package com.liujitong.stampalbum.data

import android.content.ContentValues
import android.database.Cursor
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.zip.CRC32
import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipOutputStream

data class SyncCounts(val offices: Int, val postmarks: Int, val images: Int, val imageFiles: Int)
data class ExportResult(val file: File, val size: Long, val counts: SyncCounts, val imageMode: String)
data class MergeCounts(var added: Int = 0, var updated: Int = 0, var deleted: Int = 0, var skipped: Int = 0)
data class MergeReport(
    val exportedAt: String,
    val deviceName: String,
    val imageMode: String,
    val packCounts: SyncCounts,
    val offices: MergeCounts,
    val postmarks: MergeCounts,
    val images: MergeCounts,
    var conflicts: Int = 0,
    val backup: String = "",
    val incrementalSince: String = "",
)

/**
 * 同步包 v2（与 PC 端 sync.py 完全互通）：
 * manifest.json（含 device_id 与逐文件 SHA-256 校验）+ data 目录的 jsonl 文件 + images/<uid>.<ext>（ZIP_STORED）。
 * 合并规则：按 UID 匹配；UpdatedAt 新者胜；同毫秒冲突按 device_id 字典序确定性裁决（两端收敛到同一结果）。
 * 导入前校验成员白名单、大小与校验和，任何异常整体回滚。
 */
class SyncManager(private val helper: StampDb, private val repo: Repository) {

    companion object {
        private const val FORMAT = "stamp-album-sync"
        private const val VERSION = 2
        private const val MAX_MEMBERS = 5000
        private const val MAX_IMAGE_BYTES = 80L * 1024 * 1024
        private const val MAX_TOTAL_BYTES = 1500L * 1024 * 1024
        private val IMAGE_NAME = Regex("^images/[A-Za-z0-9_-]{1,80}\\.(png|jpg|jpeg|webp|gif)$")
        private val ALLOWED = setOf("manifest.json", "data/offices.jsonl", "data/postmarks.jsonl", "data/images.jsonl")
    }

    private val db get() = helper.writableDatabase

    private fun ts(value: String?): String = value ?: "0000-01-01T00:00:00.000Z"

    private fun extOf(bytes: ByteArray): String = when {
        bytes.size > 8 && bytes[0] == 0x89.toByte() && bytes[1] == 0x50.toByte() -> "png"
        bytes.size > 3 && bytes[0] == 0xFF.toByte() && bytes[1] == 0xD8.toByte() -> "jpg"
        bytes.size > 12 && String(bytes, 0, 4, Charsets.US_ASCII) == "RIFF" &&
            String(bytes, 8, 4, Charsets.US_ASCII) == "WEBP" -> "webp"
        else -> "jpg"
    }

    private fun compress(bytes: ByteArray): Pair<ByteArray, String> {
        return try {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            var sample = 1
            while (bounds.outWidth / sample > 3200 || bounds.outHeight / sample > 3200) sample *= 2
            val bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size,
                BitmapFactory.Options().apply { inSampleSize = sample }) ?: return bytes to extOf(bytes)
            val max = maxOf(bitmap.width, bitmap.height)
            val scaled = if (max > 1600) {
                val ratio = 1600f / max
                Bitmap.createScaledBitmap(bitmap, (bitmap.width * ratio).toInt(), (bitmap.height * ratio).toInt(), true)
            } else bitmap
            val out = ByteArrayOutputStream()
            scaled.compress(Bitmap.CompressFormat.JPEG, 85, out)
            val result = out.toByteArray()
            if (result.size < bytes.size) result to "jpg" else bytes to extOf(bytes)
        } catch (_: Exception) {
            bytes to extOf(bytes)
        }
    }

    private fun writeStored(zos: ZipOutputStream, name: String, data: ByteArray) {
        val entry = ZipEntry(name)
        entry.method = ZipEntry.STORED
        entry.size = data.size.toLong()
        entry.compressedSize = data.size.toLong()
        val crc = CRC32(); crc.update(data)
        entry.crc = crc.value
        zos.putNextEntry(entry)
        zos.write(data)
        zos.closeEntry()
    }

    private fun sha256(bytes: ByteArray): String = StampDb.sha256(bytes)

    fun export(
        file: File, compressImages: Boolean,
        incrementalSince: String = "",
        progress: (String, Int, Int) -> Unit,
    ): ExportResult {
        val since = incrementalSince.trim()
        val offices = mutableListOf<JSONObject>()
        val postmarks = mutableListOf<JSONObject>()
        val images = mutableListOf<JSONObject>()
        val imageFiles = mutableListOf<Triple<String, ByteArray, JSONObject>>()
        val officeWhere = if (since.isNotEmpty()) "WHERE COALESCE(UpdatedAt, Update_time) > ?" else ""
        val officeArgs = if (since.isNotEmpty()) arrayOf(since) else null
        db.rawQuery("SELECT * FROM PostOfficeInformation $officeWhere ORDER BY ID", officeArgs).use { c ->
            while (c.moveToNext()) {
                offices.add(JSONObject().apply {
                    put("uid", c.text("UID")); put("province", c.text("Province"))
                    put("city", c.text("City")); put("county", c.text("County"))
                    put("sitename", c.text("Sitename")); put("zipcode", c.text("ZipCode"))
                    put("jinrong", c.text("Jinrong")); put("address", c.text("Address"))
                    put("phone", c.text("Phone")); put("time", c.text("Time"))
                    put("site_suffix", c.text("SiteSuffix")); put("update_time", c.text("Update_time"))
                    put("updated_at", c.text("UpdatedAt") ?: ts(c.text("Update_time")))
                    put("deleted_at", c.text("DeletedAt"))
                    val days = JSONArray()
                    Schedule.DAY_COLUMNS.forEach { col ->
                        val idx = c.getColumnIndex(col)
                        val flag = if (idx < 0 || c.isNull(idx)) null else c.getInt(idx)
                        days.put(flag ?: JSONObject.NULL)
                    }
                    put("open_days", days); put("open_hours", c.text("OpenHours") ?: "")
                    put("favorite", c.getIntOr("Favorite", 0))
                })
            }
        }
        val pmWhere = if (since.isNotEmpty()) "WHERE COALESCE(UpdatedAt, Update_time) > ?" else ""
        db.rawQuery("SELECT * FROM Postmark $pmWhere ORDER BY PostOfficeID", if (since.isNotEmpty()) arrayOf(since) else null).use { c ->
            while (c.moveToNext()) {
                val officeUid = c.text("PostOfficeUID") ?: continue
                postmarks.add(JSONObject().apply {
                    put("uid", c.text("UID")); put("office_uid", officeUid)
                    put("status_ri", c.getInt(c.getColumnIndexOrThrow("Status_ri")))
                    put("note", c.text("Note"))
                    put("status_jing", c.getInt(c.getColumnIndexOrThrow("Status_jing")))
                    put("jing_information", c.text("JingInformation"))
                    put("jing_cards", c.text("JingCards") ?: "")
                    put("update_time", c.text("Update_time"))
                    put("updated_at", c.text("UpdatedAt") ?: ts(c.text("Update_time")))
                    put("deleted_at", c.text("DeletedAt"))
                })
            }
        }
        val imageRows = mutableListOf<ImageRow>()
        db.rawQuery("SELECT ID, UID, PostOfficeUID, SHA256, UpdatedAt, DeletedAt, Name FROM Image " +
            (if (since.isNotEmpty()) "WHERE COALESCE(UpdatedAt,'') > ? " else "") + "ORDER BY ID",
            if (since.isNotEmpty()) arrayOf(since) else null).use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(0)
                val deleted = c.text("DeletedAt")
                imageRows.add(ImageRow(
                    uid = c.text("UID") ?: StampDb.uuid(),
                    officeUid = c.text("PostOfficeUID"),
                    sha = c.text("SHA256"),
                    updatedAt = c.text("UpdatedAt"),
                    deletedAt = deleted,
                    bytes = if (deleted == null) repo.imageBytes(id) else null,
                    name = (c.getString(6) ?: "").trim(),
                ))
            }
        }
        val totalImageBytes = imageRows.sumOf { (it.bytes?.size ?: 0).toLong() }
        var doneBytes = 0L
        imageRows.forEachIndexed { index, row ->
            val entry = JSONObject().apply {
                put("uid", row.uid); put("office_uid", row.officeUid)
                put("sha256", row.sha); put("size", 0); put("ext", "")
                put("updated_at", row.updatedAt); put("deleted_at", row.deletedAt)
                put("name", row.name); put("file", JSONObject.NULL)
            }
            if (row.bytes != null && row.deletedAt == null) {
                val (data, ext) = if (compressImages) compress(row.bytes) else row.bytes to extOf(row.bytes)
                val name = "images/${row.uid}.$ext"
                entry.put("sha256", sha256(data)); entry.put("size", data.size)
                entry.put("ext", ext); entry.put("file", name)
                imageFiles.add(Triple(name, data, entry))
                doneBytes += row.bytes.size
                if (index % 5 == 0 || index == imageRows.lastIndex) {
                    progress("正在导出戳图", doneBytes.toInt(), maxOf(totalImageBytes, 1L).toInt())
                }
            }
            images.add(entry)
        }

        val officesBlob = offices.joinToString("") { it.toString() + "\n" }.toByteArray(Charsets.UTF_8)
        val postmarksBlob = postmarks.joinToString("") { it.toString() + "\n" }.toByteArray(Charsets.UTF_8)
        val imagesBlob = images.joinToString("") { it.toString() + "\n" }.toByteArray(Charsets.UTF_8)

        val tmp = File(file.parentFile, file.name + ".tmp")
        tmp.parentFile?.mkdirs()
        ZipOutputStream(FileOutputStream(tmp)).use { zos ->
            val manifest = JSONObject().apply {
                put("format", FORMAT); put("version", VERSION); put("app", "StampAlbum")
                put("app_version", "3.2.7")
                put("exported_at", StampDb.nowIso()); put("device_id", helper.deviceId())
                put("device_name", helper.deviceName())
                put("image_mode", if (compressImages) "compressed" else "original")
                put("incremental_since", if (since.isEmpty()) JSONObject.NULL else since)
                put("counts", JSONObject().apply {
                    put("offices", offices.size); put("postmarks", postmarks.size)
                    put("images", imageRows.size); put("image_files", imageFiles.size)
                })
                put("checksums", JSONObject().apply {
                    put("data/offices.jsonl", JSONObject().put("sha256", sha256(officesBlob)).put("size", officesBlob.size))
                    put("data/postmarks.jsonl", JSONObject().put("sha256", sha256(postmarksBlob)).put("size", postmarksBlob.size))
                    put("data/images.jsonl", JSONObject().put("sha256", sha256(imagesBlob)).put("size", imagesBlob.size))
                })
            }
            zos.putNextEntry(ZipEntry("manifest.json"))
            zos.write(manifest.toString(2).toByteArray(Charsets.UTF_8))
            zos.closeEntry()

            zos.putNextEntry(ZipEntry("data/offices.jsonl")); zos.write(officesBlob); zos.closeEntry()
            zos.putNextEntry(ZipEntry("data/postmarks.jsonl")); zos.write(postmarksBlob); zos.closeEntry()
            imageFiles.forEach { (name, data, _) -> writeStored(zos, name, data) }
            zos.putNextEntry(ZipEntry("data/images.jsonl")); zos.write(imagesBlob); zos.closeEntry()
        }
        if (file.exists()) file.delete()
        if (!tmp.renameTo(file)) {
            tmp.copyTo(file, overwrite = true); tmp.delete()
        }
        return ExportResult(file, file.length(), SyncCounts(offices.size, postmarks.size, imageRows.size, imageFiles.size),
            if (compressImages) "compressed" else "original")
    }

    private data class ImageRow(
        val uid: String, val officeUid: String?, val sha: String?,
        val updatedAt: String?, val deletedAt: String?, val bytes: ByteArray?, val name: String,
    )

    fun merge(file: File, backupDir: File?, apply: Boolean, progress: (String, Int, Int) -> Unit): MergeReport {
        val zip = try { ZipFile(file) } catch (e: Exception) { throw IllegalArgumentException("无法打开同步包：${e.message}") }
        try {
            val manifestEntry = zip.getEntry("manifest.json") ?: throw IllegalArgumentException("同步包缺少清单文件")
            val manifestText = zip.getInputStream(manifestEntry).bufferedReader(Charsets.UTF_8).use { it.readText() }
            val manifest = try { JSONObject(manifestText) } catch (e: Exception) { throw IllegalArgumentException("同步包清单损坏") }
            if (manifest.optString("format") != FORMAT) throw IllegalArgumentException("不是“邮戳集邮册”同步包")
            val version = manifest.optInt("version", 0)
            if (version > VERSION) throw IllegalArgumentException("同步包版本高于当前应用，请先升级")
            if (version < 1) throw IllegalArgumentException("同步包版本无效")

            // 1) 成员白名单、体积与路径安全校验（Zip Slip / 压缩炸弹 / 可疑扩展名）
            val infos = zip.entries().toList()
            if (infos.size > MAX_MEMBERS) throw IllegalArgumentException("同步包文件数量异常，已拒绝导入")
            var total = 0L
            val names = mutableSetOf<String>()
            for (info in infos) {
                val name = info.name
                when {
                    name in ALLOWED -> {}
                    IMAGE_NAME.matches(name) -> if (info.size > MAX_IMAGE_BYTES) throw IllegalArgumentException("图片过大：$name")
                    else -> throw IllegalArgumentException("同步包包含不允许的文件：$name")
                }
                if (!names.add(name)) throw IllegalArgumentException("同步包包含重复条目：$name")
                total += maxOf(0L, info.size)
                if (total > MAX_TOTAL_BYTES) throw IllegalArgumentException("同步包解压体积过大，已拒绝导入")
            }
            // 2) 清单校验和（v2 起）
            val checksums = manifest.optJSONObject("checksums")
            for (name in listOf("data/offices.jsonl", "data/postmarks.jsonl", "data/images.jsonl")) {
                val entry = zip.getEntry(name) ?: continue
                val raw = zip.getInputStream(entry).use { it.readBytes() }
                if (raw.size > 300L * 1024 * 1024) throw IllegalArgumentException("同步包数据文件过大")
                val expected = checksums?.optJSONObject(name)?.optString("sha256") ?: ""
                if (expected.isNotBlank() && sha256(raw) != expected) {
                    throw IllegalArgumentException("同步包校验失败：$name 内容与清单不一致")
                }
            }
            val packCountsJson = manifest.optJSONObject("counts") ?: JSONObject()
            val packCounts = SyncCounts(
                packCountsJson.optInt("offices"), packCountsJson.optInt("postmarks"),
                packCountsJson.optInt("images"), packCountsJson.optInt("image_files"),
            )
            val offices = readJsonl(zip, "data/offices.jsonl")
            val postmarks = readJsonl(zip, "data/postmarks.jsonl")
            val images = readJsonl(zip, "data/images.jsonl")

            var backupPath = ""
            if (apply && backupDir != null) {
                backupDir.mkdirs()
                val name = "Post_导入前_" + LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd_HHmmss")) + ".db"
                val target = File(backupDir, name)
                if (target.exists()) target.delete()
                db.execSQL("VACUUM INTO '${target.absolutePath.replace("'", "''")}'")
                backupPath = target.absolutePath
            }
            val remoteDevice = manifest.optString("device_id")
            val localDevice = helper.deviceId()

            val report = MergeReport(
                manifest.optString("exported_at"), manifest.optString("device_name"),
                manifest.optString("image_mode"), packCounts, MergeCounts(), MergeCounts(), MergeCounts(),
                backup = backupPath,
                incrementalSince = manifest.optString("incremental_since").takeIf { !manifest.isNull("incremental_since") } ?: "",
            )

            db.beginTransaction()
            try {
                val localOffices = mutableMapOf<String, CursorData>()
                val flagSelect = Schedule.DAY_COLUMNS.joinToString(", ")
                db.rawQuery("SELECT ID, UID, Province, City, County, Sitename, ZipCode, Jinrong, Address, Phone, Time, SiteSuffix, " +
                    "Update_time, UpdatedAt, DeletedAt, Favorite, OpenHours, $flagSelect FROM PostOfficeInformation", null).use { c ->
                    while (c.moveToNext()) {
                        val uid = c.getString(1) ?: continue
                        val flagValues: List<Int?> = Schedule.DAY_COLUMNS.indices.map { i ->
                            if (c.isNull(17 + i)) null else c.getInt(17 + i)
                        }
                        localOffices[uid] = CursorData(
                            id = c.getLong(0), uid = uid, province = c.getString(2), city = c.getString(3),
                            county = c.getString(4), sitename = c.getString(5), zipcode = c.getString(6),
                            jinrong = c.getString(7), address = c.getString(8), phone = c.getString(9),
                            time = c.getString(10), suffix = c.getString(11), updateTime = c.getString(12),
                            updatedAt = c.getString(13), deletedAt = c.getString(14),
                            favorite = c.getIntOr("Favorite", 0), openHours = c.getString(16),
                            openDays = flagValues,
                        )
                    }
                }
                fun naturalKeyOf(p: String?, c: String?, co: String?, n: String?) =
                    listOf(p, c, co, n).joinToString("|") { (it ?: "").trim() }
                val natural = mutableMapOf<String, CursorData>()
                localOffices.values.filter { it.deletedAt == null }
                    .forEach { natural.putIfAbsent(naturalKeyOf(it.province, it.city, it.county, it.sitename), it) }
                val officeAlias = mutableMapOf<String, String>()
                val officeMap = localOffices.mapValues { it.value.id }.toMutableMap()

                offices.forEach { item ->
                    if (item.text("deleted_at").isNullOrBlank() && Regions.isExcludedProvince(item.text("province"))) {
                        report.offices.skipped++
                        return@forEach
                    }
                    val key = naturalKeyOf(item.text("province"), item.text("city"), item.text("county"), item.text("sitename"))
                    var uid = item.text("uid") ?: ""
                    val localBefore = localOffices[uid]
                    if (localBefore == null && item.text("deleted_at").isNullOrBlank()) {
                        val matched = natural[key]
                        if (matched != null && matched.uid != uid) {
                            if (uid.isNotBlank()) officeAlias[uid] = matched.uid
                            uid = matched.uid
                            item.put("uid", uid)
                        }
                    }
                    if (uid.isBlank()) {
                        val matched = natural[key]
                        if (matched != null) uid = matched.uid
                        else if (!item.text("deleted_at").isNullOrBlank()) { report.offices.skipped++; return@forEach }
                        else uid = StampDb.uuid()
                    }
                    val incomingTs = ts(item.text("updated_at"))
                    val local = localBefore ?: localOffices[uid] ?: natural[key]?.takeIf { it.uid == uid }
                    if (local != null) {
                        val localTs = ts(local.updatedAt)
                        val incoming = OfficeValues.from(item)
                        val differs = incoming.differs(local)
                        var wins = incomingTs > localTs
                        if (incomingTs == localTs && differs) {
                            report.conflicts++
                            if (remoteDevice.isNotBlank() && localDevice.isNotBlank() && remoteDevice > localDevice) wins = true
                        }
                        if (wins && (incomingTs > localTs || differs)) {
                            val deleted = item.text("deleted_at")
                            val values = incoming.toContentValues(today = LocalDate.now().toString())
                            values.put("UpdatedAt", incomingTs)
                            if (!deleted.isNullOrBlank()) values.put("DeletedAt", deleted) else values.putNull("DeletedAt")
                            db.update("PostOfficeInformation", values, "ID=?", arrayOf(local.id.toString()))
                            if (!deleted.isNullOrBlank() && local.deletedAt == null) report.offices.deleted++
                            else report.offices.updated++
                        } else {
                            report.offices.skipped++
                        }
                    } else {
                        if (!item.text("deleted_at").isNullOrBlank()) { report.offices.skipped++; return@forEach }
                        val incoming = OfficeValues.from(item)
                        val values = incoming.toContentValues(today = LocalDate.now().toString())
                        values.put("UID", uid); values.put("UpdatedAt", incomingTs)
                        officeMap[uid] = db.insert("PostOfficeInformation", null, values)
                        report.offices.added++
                    }
                }

                val localPm = mutableMapOf<String, PmData>()
                val pmByOffice = mutableMapOf<Long, PmData>()
                db.rawQuery("SELECT PostOfficeID, UID, Status_ri, Status_jing, Note, JingInformation, Update_time, UpdatedAt, DeletedAt, JingCards FROM Postmark", null).use { c ->
                    while (c.moveToNext()) {
                        val data = PmData(
                            officeId = c.getLong(0), uid = c.getString(1),
                            statusRi = c.getInt(2), statusJing = c.getInt(3),
                            note = c.getString(4), jingInfo = c.getString(5),
                            updateTime = c.getString(6), updatedAt = c.getString(7), deletedAt = c.getString(8),
                            jingCards = c.getString(9),
                        )
                        data.uid?.let { localPm[it] = data }
                        pmByOffice[data.officeId] = data
                    }
                }
                postmarks.forEach { item ->
                    val officeUid = officeAlias[item.text("office_uid") ?: ""] ?: (item.text("office_uid") ?: "")
                    val officeId = officeMap[officeUid] ?: run { report.postmarks.skipped++; return@forEach }
                    val uid = item.text("uid")
                    val local = (uid?.let { localPm[it] }) ?: pmByOffice[officeId]
                    val incomingTs = ts(item.text("updated_at"))
                    if (local != null) {
                        val localTs = ts(local.updatedAt)
                        val incomingCards = item.text("jing_cards")
                        val differ = local.statusRi != item.optInt("status_ri") || local.statusJing != item.optInt("status_jing") ||
                            (local.note ?: "") != (item.text("note") ?: "") || (local.jingInfo ?: "") != (item.text("jing_information") ?: "") ||
                            (incomingCards != null && (local.jingCards ?: "") != incomingCards)
                        var wins = incomingTs > localTs
                        if (incomingTs == localTs && differ) {
                            report.conflicts++
                            if (remoteDevice.isNotBlank() && localDevice.isNotBlank() && remoteDevice > localDevice) wins = true
                        }
                        if (wins && (incomingTs > localTs || differ)) {
                            val values = ContentValues().apply {
                                put("Status_ri", item.optInt("status_ri")); put("Note", item.text("note"))
                                put("Status_jing", item.optInt("status_jing"))
                                put("JingInformation", item.text("jing_information"))
                                if (item.has("jing_cards") && !item.isNull("jing_cards")) put("JingCards", item.text("jing_cards") ?: "")
                                put("Update_time", item.text("update_time") ?: LocalDate.now().toString())
                                put("UpdatedAt", incomingTs); put("DeletedAt", item.text("deleted_at"))
                                put("PostOfficeUID", officeUid)
                                if (local.uid == null && uid != null) put("UID", uid)
                            }
                            db.update("Postmark", values, "PostOfficeID=?", arrayOf(officeId.toString()))
                            if (!item.text("deleted_at").isNullOrBlank() && local.deletedAt == null) report.postmarks.deleted++
                            else report.postmarks.updated++
                        } else report.postmarks.skipped++
                    } else {
                        if (!item.text("deleted_at").isNullOrBlank()) { report.postmarks.skipped++; return@forEach }
                        val values = ContentValues().apply {
                            put("PostOfficeID", officeId); put("Status_ri", item.optInt("status_ri"))
                            put("Note", item.text("note")); put("Status_jing", item.optInt("status_jing"))
                            put("JingInformation", item.text("jing_information"))
                            put("JingCards", item.text("jing_cards") ?: "")
                            put("Update_time", item.text("update_time") ?: LocalDate.now().toString())
                            put("UID", uid ?: StampDb.uuid()); put("PostOfficeUID", officeUid); put("UpdatedAt", incomingTs)
                        }
                        db.insertWithOnConflict("Postmark", null, values, android.database.sqlite.SQLiteDatabase.CONFLICT_REPLACE)
                        report.postmarks.added++
                    }
                }

                val localImages = mutableMapOf<String, ImgData>()
                db.rawQuery("SELECT ID, UID, UpdatedAt, DeletedAt, Name FROM Image", null).use { c ->
                    while (c.moveToNext()) {
                        val uid = c.getString(1) ?: continue
                        localImages[uid] = ImgData(c.getLong(0), c.getString(2), c.getString(3), (c.getString(4) ?: "").trim())
                    }
                }
                images.forEachIndexed { index, item ->
                    progress("正在合并戳图", index + 1, maxOf(images.size, 1))
                    val officeUid = officeAlias[item.text("office_uid") ?: ""] ?: (item.text("office_uid") ?: "")
                    val officeId = officeMap[officeUid] ?: run { report.images.skipped++; return@forEachIndexed }
                    val uid = item.text("uid") ?: run { report.images.skipped++; return@forEachIndexed }
                    val local = localImages[uid]
                    val incomingTs = ts(item.text("updated_at"))
                    val fileName = item.text("file")
                    val expectedSha = item.text("sha256") ?: ""
                    val incomingName: String? = if (item.has("name") && !item.isNull("name")) {
                        (item.text("name") ?: "").trim().take(80)
                    } else null
                    if (local != null) {
                        if (incomingTs > ts(local.updatedAt)) {
                            if (!item.text("deleted_at").isNullOrBlank()) {
                                db.execSQL("UPDATE Image SET DeletedAt=?, UpdatedAt=?, img=NULL WHERE ID=?",
                                    arrayOf(item.text("deleted_at"), incomingTs, local.id))
                                report.images.deleted++
                            } else if (fileName != null) {
                                val bytes = readImage(zip, fileName, expectedSha)
                                if (bytes != null) {
                                    val values = ContentValues().apply {
                                        put("img", bytes); put("SHA256", sha256(bytes))
                                        put("UpdatedAt", incomingTs); putNull("DeletedAt")
                                        put("PostOfficeID", officeId); put("PostOfficeUID", officeUid)
                                        if (incomingName != null) put("Name", incomingName)
                                    }
                                    db.update("Image", values, "ID=?", arrayOf(local.id.toString()))
                                    report.images.updated++
                                } else { report.images.skipped++; report.conflicts++ }
                            } else if (incomingName != null) {
                                val values = ContentValues().apply {
                                    put("Name", incomingName); put("UpdatedAt", incomingTs)
                                }
                                db.update("Image", values, "ID=?", arrayOf(local.id.toString()))
                                report.images.updated++
                            } else report.images.skipped++
                        } else report.images.skipped++
                    } else {
                        if (!item.text("deleted_at").isNullOrBlank() || fileName == null) { report.images.skipped++; return@forEachIndexed }
                        val bytes = readImage(zip, fileName, expectedSha) ?: run {
                            report.images.skipped++; report.conflicts++; return@forEachIndexed
                        }
                        val values = ContentValues().apply {
                            put("PostOfficeID", officeId); put("img", bytes); put("UID", uid)
                            put("PostOfficeUID", officeUid); put("SHA256", sha256(bytes))
                            put("UpdatedAt", incomingTs)
                            if (incomingName != null) put("Name", incomingName) else putNull("Name")
                        }
                        db.insert("Image", null, values)
                        report.images.added++
                    }
                }
                if (apply) db.setTransactionSuccessful()
            } finally {
                db.endTransaction()
            }
            return report
        } finally {
            zip.close()
        }
    }

    private fun readImage(zip: ZipFile, fileName: String, expectedSha: String): ByteArray? {
        if (!IMAGE_NAME.matches(fileName)) return null
        val entry = zip.getEntry(fileName) ?: return null
        if (entry.size > MAX_IMAGE_BYTES) return null
        val bytes = zip.getInputStream(entry).use { it.readBytes() }
        if (bytes.size > MAX_IMAGE_BYTES) return null
        if (expectedSha.isNotBlank() && sha256(bytes) != expectedSha) return null
        return bytes
    }

    private fun readJsonl(zip: ZipFile, name: String): List<JSONObject> {
        val entry = zip.getEntry(name) ?: return emptyList()
        val list = mutableListOf<JSONObject>()
        zip.getInputStream(entry).bufferedReader(Charsets.UTF_8).useLines { lines ->
            lines.forEach { line -> if (line.isNotBlank()) list.add(JSONObject(line)) }
        }
        return list
    }

    private data class OfficeValues(
        val province: String?, val city: String?, val county: String?, val sitename: String?,
        val zipcode: String?, val jinrong: String?, val address: String?, val phone: String?,
        val time: String?, val suffix: String?, val updateTime: String?,
        val favorite: Int,
        val openDays: List<Int?>?, val openHours: String?,
    ) {
        fun toContentValues(today: String): ContentValues = ContentValues().apply {
            put("Province", province); put("City", city); put("County", county); put("Sitename", sitename)
            put("ZipCode", zipcode); put("Jinrong", jinrong); put("Address", address); put("Phone", phone)
            put("Time", time); put("SiteSuffix", suffix); put("Update_time", updateTime ?: today)
            put("Favorite", favorite)
            if (openHours != null) put("OpenHours", openHours)
            if (openDays != null) {
                openDays.forEachIndexed { i, flag ->
                    if (flag == null) putNull(Schedule.DAY_COLUMNS[i]) else put(Schedule.DAY_COLUMNS[i], flag)
                }
            }
        }

        fun differs(c: CursorData): Boolean =
            (province ?: "") != (c.province ?: "") || (city ?: "") != (c.city ?: "") ||
                (county ?: "") != (c.county ?: "") || (sitename ?: "") != (c.sitename ?: "") ||
                (zipcode ?: "") != (c.zipcode ?: "") || (jinrong ?: "") != (c.jinrong ?: "") ||
                (address ?: "") != (c.address ?: "") || (phone ?: "") != (c.phone ?: "") ||
                (time ?: "") != (c.time ?: "") || (suffix ?: "") != (c.suffix ?: "") ||
                favorite != c.favorite ||
                (openDays != null && openDays != c.openDays) ||
                (openHours != null && openHours != (c.openHours ?: ""))

        companion object {
            private fun parseDays(item: JSONObject): List<Int?>? {
                if (!item.has("open_days") || item.isNull("open_days")) return null
                val array = item.optJSONArray("open_days") ?: return null
                val flags = Schedule.emptyFlags().toMutableList()
                for (i in 0 until minOf(7, array.length())) {
                    flags[i] = if (array.isNull(i)) null else array.optInt(i, -1).takeIf { it == 0 || it == 1 }
                }
                return flags
            }

            fun from(item: JSONObject): OfficeValues = OfficeValues(
                province = item.text("province"), city = item.text("city"), county = item.text("county"),
                sitename = item.text("sitename"), zipcode = item.text("zipcode"), jinrong = item.text("jinrong"),
                address = item.text("address"), phone = item.text("phone"), time = item.text("time"),
                suffix = item.text("site_suffix"), updateTime = item.text("update_time"),
                favorite = item.optInt("favorite", 0),
                openDays = parseDays(item),
                openHours = if (item.has("open_hours") && !item.isNull("open_hours")) item.optString("open_hours") else null,
            )
        }
    }

    private data class CursorData(
        val id: Long, val uid: String, val province: String?, val city: String?, val county: String?,
        val sitename: String?, val zipcode: String?, val jinrong: String?, val address: String?,
        val phone: String?, val time: String?, val suffix: String?, val updateTime: String?,
        val updatedAt: String?, val deletedAt: String?,
        val favorite: Int, val openDays: List<Int?>, val openHours: String?,
    )
    private data class PmData(
        val officeId: Long, val uid: String?, val statusRi: Int, val statusJing: Int,
        val note: String?, val jingInfo: String?, val updateTime: String?,
        val updatedAt: String?, val deletedAt: String?, val jingCards: String?,
    )
    private data class ImgData(val id: Long, val updatedAt: String?, val deletedAt: String?, val name: String)

    private fun Cursor.text(column: String): String? {
        val index = getColumnIndexOrThrow(column)
        return if (isNull(index)) null else getString(index)
    }

    private fun Cursor.getIntOr(column: String, fallback: Int): Int {
        val index = getColumnIndex(column)
        return if (index < 0 || isNull(index)) fallback else getInt(index)
    }
}

private fun JSONObject.text(key: String): String? =
    if (!has(key) || isNull(key)) null else optString(key)
