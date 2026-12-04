package com.liujitong.stampalbum.data

import android.content.ContentValues
import android.database.Cursor
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.UUID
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
)

/**
 * 与 PC 端完全一致的同步包格式：
 * manifest.json / data/offices.jsonl / data/postmarks.jsonl / data/images.jsonl / images/<uid>.<ext>
 */
class SyncManager(private val helper: StampDb, private val repo: Repository) {

    companion object {
        private const val FORMAT = "stamp-album-sync"
        private const val VERSION = 1
        private const val MAX_TS = "9999-12-31T23:59:59.999Z"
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

    fun export(file: File, compressImages: Boolean, progress: (String, Int, Int) -> Unit): ExportResult {
        val offices = mutableListOf<JSONObject>()
        val postmarks = mutableListOf<JSONObject>()
        val images = mutableListOf<JSONObject>()
        var imageBytes = 0L
        db.rawQuery("SELECT * FROM PostOfficeInformation ORDER BY ID", null).use { c ->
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
                })
            }
        }
        db.rawQuery("SELECT * FROM Postmark ORDER BY PostOfficeID", null).use { c ->
            while (c.moveToNext()) {
                val officeUid = c.text("PostOfficeUID") ?: continue
                postmarks.add(JSONObject().apply {
                    put("uid", c.text("UID")); put("office_uid", officeUid)
                    put("status_ri", c.getInt(c.getColumnIndexOrThrow("Status_ri")))
                    put("note", c.text("Note"))
                    put("status_jing", c.getInt(c.getColumnIndexOrThrow("Status_jing")))
                    put("jing_information", c.text("JingInformation"))
                    put("update_time", c.text("Update_time"))
                    put("updated_at", c.text("UpdatedAt") ?: ts(c.text("Update_time")))
                    put("deleted_at", c.text("DeletedAt"))
                })
            }
        }
        val imageRows = mutableListOf<ImageRow>()
        db.rawQuery("SELECT ID, UID, PostOfficeUID, SHA256, UpdatedAt, DeletedAt FROM Image ORDER BY ID", null).use { c ->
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
                ))
            }
        }
        imageBytes = imageRows.sumOf { (it.bytes?.size ?: 0).toLong() }

        val tmp = File(file.parentFile, file.name + ".tmp")
        tmp.parentFile?.mkdirs()
        ZipOutputStream(FileOutputStream(tmp)).use { zos ->
            val manifest = JSONObject().apply {
                put("format", FORMAT); put("version", VERSION); put("app", "StampAlbum")
                put("app_version", "2.0.1")
                put("exported_at", StampDb.nowIso()); put("device_id", helper.deviceId())
                put("device_name", helper.deviceName())
                put("image_mode", if (compressImages) "compressed" else "original")
                put("counts", JSONObject().apply {
                    put("offices", offices.size); put("postmarks", postmarks.size)
                    put("images", imageRows.size); put("image_files", imageRows.count { it.bytes != null && it.deletedAt == null })
                })
            }
            zos.putNextEntry(ZipEntry("manifest.json"))
            zos.write(manifest.toString(2).toByteArray(Charsets.UTF_8))
            zos.closeEntry()

            zos.putNextEntry(ZipEntry("data/offices.jsonl"))
            offices.forEach { zos.write((it.toString() + "\n").toByteArray(Charsets.UTF_8)) }
            zos.closeEntry()

            zos.putNextEntry(ZipEntry("data/postmarks.jsonl"))
            postmarks.forEach { zos.write((it.toString() + "\n").toByteArray(Charsets.UTF_8)) }
            zos.closeEntry()

            var done = 0L
            imageRows.forEachIndexed { index, row ->
                var entry = JSONObject().apply {
                    put("uid", row.uid); put("office_uid", row.officeUid)
                    put("sha256", row.sha); put("size", 0); put("ext", "")
                    put("updated_at", row.updatedAt); put("deleted_at", row.deletedAt)
                    put("file", JSONObject.NULL)
                }
                if (row.bytes != null && row.deletedAt == null) {
                    val (data, ext) = if (compressImages) compress(row.bytes) else row.bytes to extOf(row.bytes)
                    val name = "images/${row.uid}.$ext"
                    zos.putNextEntry(ZipEntry(name))
                    zos.write(data)
                    zos.closeEntry()
                    entry.put("sha256", StampDb.sha256(data)); entry.put("size", data.size)
                    entry.put("ext", ext); entry.put("file", name)
                    done += row.bytes.size
                    if (index % 5 == 0 || index == imageRows.lastIndex) {
                        progress("正在导出戳图", done.toInt(), maxOf(imageBytes, 1).toInt())
                    }
                }
                images.add(entry)
            }
            zos.putNextEntry(ZipEntry("data/images.jsonl"))
            images.forEach { zos.write((it.toString() + "\n").toByteArray(Charsets.UTF_8)) }
            zos.closeEntry()
        }
        if (file.exists()) file.delete()
        tmp.renameTo(file)
        return ExportResult(file, file.length(), SyncCounts(offices.size, postmarks.size, imageRows.size,
            imageRows.count { it.bytes != null && it.deletedAt == null }),
            if (compressImages) "compressed" else "original")
    }

    private data class ImageRow(
        val uid: String, val officeUid: String?, val sha: String?,
        val updatedAt: String?, val deletedAt: String?, val bytes: ByteArray?,
    )

    fun merge(file: File, backupDir: File?, apply: Boolean, progress: (String, Int, Int) -> Unit): MergeReport {
        val zip = ZipFile(file)
        try {
            val manifest = zip.getInputStream(zip.getEntry("manifest.json")).bufferedReader(Charsets.UTF_8).use { it.readText() }
                .let { JSONObject(it) }
            if (manifest.optString("format") != FORMAT) throw IllegalArgumentException("不是“邮戳集邮册”同步包")
            if (manifest.optInt("version", 0) > VERSION) throw IllegalArgumentException("同步包版本高于当前应用")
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

            val report = MergeReport(
                manifest.optString("exported_at"), manifest.optString("device_name"),
                manifest.optString("image_mode"), packCounts, MergeCounts(), MergeCounts(), MergeCounts(),
                backup = backupPath,
            )
            db.beginTransaction()
            try {
                val localOffices = mutableMapOf<String, CursorData>()
                db.rawQuery("SELECT ID, UID, Province, City, County, Sitename, ZipCode, Jinrong, Address, Phone, Time, SiteSuffix, Update_time, UpdatedAt, DeletedAt FROM PostOfficeInformation", null).use { c ->
                    while (c.moveToNext()) {
                        val uid = c.getString(1) ?: continue
                        localOffices[uid] = CursorData(
                            id = c.getLong(0), uid = uid, province = c.getString(2), city = c.getString(3),
                            county = c.getString(4), sitename = c.getString(5), zipcode = c.getString(6),
                            jinrong = c.getString(7), address = c.getString(8), phone = c.getString(9),
                            time = c.getString(10), suffix = c.getString(11), updateTime = c.getString(12),
                            updatedAt = c.getString(13), deletedAt = c.getString(14),
                        )
                    }
                }
                val natural = localOffices.values.filter { it.deletedAt == null }
                    .associateBy { listOf(it.province, it.city, it.county, it.sitename).joinToString("|") }
                val officeMap = localOffices.mapValues { it.value.id }.toMutableMap()

                offices.forEach { item ->
                    var uid = item.text("uid") ?: ""
                    if (uid.isBlank()) {
                        val key = listOf(item.text("province"), item.text("city"), item.text("county"), item.text("sitename")).joinToString("|")
                        val matched = natural[key]
                        if (matched != null) uid = matched.uid
                        else if (!item.text("deleted_at").isNullOrBlank()) { report.offices.skipped++; return@forEach }
                        else uid = StampDb.uuid()
                    }
                    val incomingTs = ts(item.text("updated_at"))
                    val local = localOffices[uid]
                    if (local != null) {
                        val localTs = ts(local.updatedAt)
                        if (incomingTs > localTs) {
                            val deleted = item.text("deleted_at")
                            val values = ContentValues().apply {
                                put("Province", item.text("province")); put("City", item.text("city"))
                                put("County", item.text("county")); put("Sitename", item.text("sitename"))
                                put("ZipCode", item.text("zipcode")); put("Jinrong", item.text("jinrong"))
                                put("Address", item.text("address")); put("Phone", item.text("phone"))
                                put("Time", item.text("time")); put("SiteSuffix", item.text("site_suffix"))
                                put("Update_time", item.text("update_time") ?: LocalDate.now().toString())
                                put("UpdatedAt", incomingTs); put("DeletedAt", deleted)
                            }
                            db.update("PostOfficeInformation", values, "ID=?", arrayOf(local.id.toString()))
                            if (!deleted.isNullOrBlank() && local.deletedAt == null) report.offices.deleted++
                            else report.offices.updated++
                        } else {
                            report.offices.skipped++
                            if (incomingTs == localTs) report.conflicts++
                        }
                    } else {
                        if (!item.text("deleted_at").isNullOrBlank()) { report.offices.skipped++; return@forEach }
                        val values = ContentValues().apply {
                            put("Province", item.text("province")); put("City", item.text("city"))
                            put("County", item.text("county")); put("Sitename", item.text("sitename"))
                            put("ZipCode", item.text("zipcode")); put("Jinrong", item.text("jinrong"))
                            put("Address", item.text("address")); put("Phone", item.text("phone"))
                            put("Time", item.text("time")); put("SiteSuffix", item.text("site_suffix"))
                            put("Update_time", item.text("update_time") ?: LocalDate.now().toString())
                            put("UID", uid); put("UpdatedAt", incomingTs)
                        }
                        officeMap[uid] = db.insert("PostOfficeInformation", null, values)
                        report.offices.added++
                    }
                }

                val localPm = mutableMapOf<String, PmData>()
                val pmByOffice = mutableMapOf<Long, PmData>()
                db.rawQuery("SELECT PostOfficeID, UID, Status_ri, Status_jing, Note, JingInformation, Update_time, UpdatedAt, DeletedAt FROM Postmark", null).use { c ->
                    while (c.moveToNext()) {
                        val data = PmData(
                            officeId = c.getLong(0), uid = c.getString(1),
                            statusRi = c.getInt(2), statusJing = c.getInt(3),
                            note = c.getString(4), jingInfo = c.getString(5),
                            updateTime = c.getString(6), updatedAt = c.getString(7), deletedAt = c.getString(8),
                        )
                        data.uid?.let { localPm[it] = data }
                        pmByOffice[data.officeId] = data
                    }
                }
                postmarks.forEach { item ->
                    val officeId = officeMap[item.text("office_uid") ?: ""] ?: run { report.postmarks.skipped++; return@forEach }
                    val uid = item.text("uid")
                    val local = (uid?.let { localPm[it] }) ?: pmByOffice[officeId]
                    val incomingTs = ts(item.text("updated_at"))
                    if (local != null) {
                        if (incomingTs > ts(local.updatedAt)) {
                            val values = ContentValues().apply {
                                put("Status_ri", item.optInt("status_ri")); put("Note", item.text("note"))
                                put("Status_jing", item.optInt("status_jing"))
                                put("JingInformation", item.text("jing_information"))
                                put("Update_time", item.text("update_time") ?: LocalDate.now().toString())
                                put("UpdatedAt", incomingTs); put("DeletedAt", item.text("deleted_at"))
                                put("PostOfficeUID", item.text("office_uid"))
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
                            put("Update_time", item.text("update_time") ?: LocalDate.now().toString())
                            put("UID", uid); put("PostOfficeUID", item.text("office_uid")); put("UpdatedAt", incomingTs)
                        }
                        db.insertWithOnConflict("Postmark", null, values, SQLiteDatabaseCompat.CONFLICT_REPLACE)
                        report.postmarks.added++
                    }
                }

                val localImages = mutableMapOf<String, ImgData>()
                db.rawQuery("SELECT ID, UID, UpdatedAt, DeletedAt FROM Image", null).use { c ->
                    while (c.moveToNext()) {
                        val uid = c.getString(1) ?: continue
                        localImages[uid] = ImgData(c.getLong(0), c.getString(2), c.getString(3))
                    }
                }
                images.forEachIndexed { index, item ->
                    progress("正在合并戳图", index + 1, maxOf(images.size, 1))
                    val officeId = officeMap[item.text("office_uid") ?: ""] ?: run { report.images.skipped++; return@forEachIndexed }
                    val uid = item.text("uid") ?: run { report.images.skipped++; return@forEachIndexed }
                    val local = localImages[uid]
                    val incomingTs = ts(item.text("updated_at"))
                    val fileName = item.text("file")
                    if (local != null) {
                        if (incomingTs > ts(local.updatedAt)) {
                            if (!item.text("deleted_at").isNullOrBlank()) {
                                db.execSQL("UPDATE Image SET DeletedAt=?, UpdatedAt=?, img=NULL WHERE ID=?",
                                    arrayOf(item.text("deleted_at"), incomingTs, local.id))
                                report.images.deleted++
                            } else if (fileName != null) {
                                val entry = zip.getEntry(fileName)
                                val bytes = if (entry != null) zip.getInputStream(entry).use { it.readBytes() } else null
                                if (bytes != null) {
                                    val values = ContentValues().apply {
                                        put("img", bytes); put("SHA256", StampDb.sha256(bytes))
                                        put("UpdatedAt", incomingTs); putNull("DeletedAt")
                                        put("PostOfficeID", officeId); put("PostOfficeUID", item.text("office_uid"))
                                    }
                                    db.update("Image", values, "ID=?", arrayOf(local.id.toString()))
                                    report.images.updated++
                                } else report.images.skipped++
                            } else report.images.skipped++
                        } else report.images.skipped++
                    } else {
                        if (!item.text("deleted_at").isNullOrBlank() || fileName == null) { report.images.skipped++; return@forEachIndexed }
                        val entry = zip.getEntry(fileName) ?: run { report.images.skipped++; return@forEachIndexed }
                        val bytes = zip.getInputStream(entry).use { it.readBytes() }
                        val values = ContentValues().apply {
                            put("PostOfficeID", officeId); put("img", bytes); put("UID", uid)
                            put("PostOfficeUID", item.text("office_uid")); put("SHA256", StampDb.sha256(bytes))
                            put("UpdatedAt", incomingTs)
                        }
                        db.insert("Image", null, values)
                        report.images.added++
                    }
                }
                if (apply) db.setTransactionSuccessful()
            } finally {
                db.endTransaction()
                if (!apply) {
                    // dry-run 通过 rollback 完成，计数仅用于预览
                }
            }
            return report
        } finally {
            zip.close()
        }
    }

    private fun readJsonl(zip: ZipFile, name: String): List<JSONObject> {
        val entry = zip.getEntry(name) ?: return emptyList()
        val list = mutableListOf<JSONObject>()
        zip.getInputStream(entry).bufferedReader(Charsets.UTF_8).useLines { lines ->
            lines.forEach { line -> if (line.isNotBlank()) list.add(JSONObject(line)) }
        }
        return list
    }

    private data class CursorData(
        val id: Long, val uid: String, val province: String?, val city: String?, val county: String?,
        val sitename: String?, val zipcode: String?, val jinrong: String?, val address: String?,
        val phone: String?, val time: String?, val suffix: String?, val updateTime: String?,
        val updatedAt: String?, val deletedAt: String?,
    )
    private data class PmData(
        val officeId: Long, val uid: String?, val statusRi: Int, val statusJing: Int,
        val note: String?, val jingInfo: String?, val updateTime: String?,
        val updatedAt: String?, val deletedAt: String?,
    )
    private data class ImgData(val id: Long, val updatedAt: String?, val deletedAt: String?)

    private fun Cursor.text(column: String): String? {
        val index = getColumnIndexOrThrow(column)
        return if (isNull(index)) null else getString(index)
    }

    private fun JSONObject.text(key: String): String? =
        if (!has(key) || isNull(key)) null else optString(key)
}

private object SQLiteDatabaseCompat {
    const val CONFLICT_REPLACE = android.database.sqlite.SQLiteDatabase.CONFLICT_REPLACE
}