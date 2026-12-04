package com.liujitong.stampalbum.data

import android.content.ContentValues
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import java.time.LocalDate

class Repository(private val helper: StampDb) {

    private val db: SQLiteDatabase get() = helper.writableDatabase

    init {
        helper.ensureReady()
    }

    private fun where(search: String, province: String, city: String, county: String): Pair<String, Array<String>> {
        val parts = mutableListOf("p.\"DeletedAt\" IS NULL")
        val args = mutableListOf<String>()
        if (search.isNotBlank()) {
            parts.add("p.\"Sitename\" LIKE ?")
            args.add("%$search%")
        }
        if (province.isNotBlank()) { parts.add("p.\"Province\" = ?"); args.add(province) }
        if (city.isNotBlank()) { parts.add("p.\"City\" = ?"); args.add(city) }
        if (county.isNotBlank()) { parts.add("p.\"County\" = ?"); args.add(county) }
        return " WHERE " + parts.joinToString(" AND ") to args.toTypedArray()
    }

    private fun Cursor.toOffice(): Office = Office(
        id = getLong(getColumnIndexOrThrow("ID")),
        uid = getString(getColumnIndexOrThrow("UID")) ?: "",
        province = getString(getColumnIndexOrThrow("Province")),
        city = getString(getColumnIndexOrThrow("City")),
        county = getString(getColumnIndexOrThrow("County")),
        sitename = getString(getColumnIndexOrThrow("Sitename")),
        zipcode = getString(getColumnIndexOrThrow("ZipCode")),
        jinrong = getString(getColumnIndexOrThrow("Jinrong")),
        address = getString(getColumnIndexOrThrow("Address")),
        phone = getString(getColumnIndexOrThrow("Phone")),
        time = getString(getColumnIndexOrThrow("Time")),
        suffix = getString(getColumnIndexOrThrow("SiteSuffix")),
        updateTime = getString(getColumnIndexOrThrow("Update_time")),
        updatedAt = getString(getColumnIndexOrThrow("UpdatedAt")),
        deletedAt = getString(getColumnIndexOrThrow("DeletedAt")),
        statusRi = getInt(getColumnIndexOrThrow("Status_ri")),
        statusJing = getInt(getColumnIndexOrThrow("Status_jing")),
    )

    fun provinces(): List<String> = queryStrings(
        "SELECT DISTINCT Province FROM PostOfficeInformation WHERE DeletedAt IS NULL AND Province IS NOT NULL AND Province != '' ORDER BY Province"
    )

    fun cities(province: String): List<String> = queryStrings(
        "SELECT DISTINCT City FROM PostOfficeInformation WHERE DeletedAt IS NULL AND City IS NOT NULL AND City != ''" +
            (if (province.isNotBlank()) " AND Province=?" else "") + " ORDER BY City",
        if (province.isNotBlank()) arrayOf(province) else emptyArray()
    )

    fun counties(province: String, city: String): List<String> {
        val sql = StringBuilder(
            "SELECT DISTINCT County FROM PostOfficeInformation WHERE DeletedAt IS NULL AND County IS NOT NULL AND County != ''"
        )
        val args = mutableListOf<String>()
        if (province.isNotBlank()) { sql.append(" AND Province=?"); args.add(province) }
        if (city.isNotBlank()) { sql.append(" AND City=?"); args.add(city) }
        sql.append(" ORDER BY County")
        return queryStrings(sql.toString(), args.toTypedArray())
    }

    private fun queryStrings(sql: String, args: Array<String> = emptyArray()): List<String> {
        val result = mutableListOf<String>()
        db.rawQuery(sql, args).use { c -> while (c.moveToNext()) c.getString(0)?.takeIf { it.isNotBlank() }?.let(result::add) }
        return result
    }

    fun countOffices(search: String, province: String, city: String, county: String): Int {
        val (w, args) = where(search, province, city, county)
        db.rawQuery("SELECT COUNT(*) FROM PostOfficeInformation p$w", args).use { c ->
            return if (c.moveToFirst()) c.getInt(0) else 0
        }
    }

    fun offices(search: String, province: String, city: String, county: String, limit: Int, offset: Int): List<Office> {
        val (w, args) = where(search, province, city, county)
        val all = args.toMutableList()
        all.add(limit.toString()); all.add(offset.toString())
        val sql = """
            SELECT p.*, pm."Status_ri", pm."Status_jing"
            FROM "PostOfficeInformation" p
            LEFT JOIN "Postmark" pm ON p."ID"=pm."PostOfficeID" AND pm."DeletedAt" IS NULL
            $w ORDER BY p."ID" LIMIT ? OFFSET ?
        """.trimIndent()
        val list = mutableListOf<Office>()
        db.rawQuery(sql, all.toTypedArray()).use { c -> while (c.moveToNext()) list.add(c.toOffice()) }
        return list
    }

    fun office(id: Long): Office? {
        val sql = """
            SELECT p.*, pm."Status_ri", pm."Status_jing"
            FROM "PostOfficeInformation" p
            LEFT JOIN "Postmark" pm ON p."ID"=pm."PostOfficeID" AND pm."DeletedAt" IS NULL
            WHERE p."ID"=? AND p."DeletedAt" IS NULL
        """.trimIndent()
        db.rawQuery(sql, arrayOf(id.toString())).use { c ->
            return if (c.moveToFirst()) c.toOffice() else null
        }
    }

    fun saveOffice(id: Long, province: String, city: String, county: String, sitename: String,
                   suffix: String, zipcode: String, address: String, jinrong: String,
                   phone: String, time: String) {
        val values = ContentValues().apply {
            put("Province", province); put("City", city); put("County", county)
            put("Sitename", sitename); put("SiteSuffix", suffix); put("ZipCode", zipcode)
            put("Address", address); put("Jinrong", jinrong); put("Phone", phone)
            put("Time", time); put("Update_time", LocalDate.now().toString())
            put("UpdatedAt", StampDb.nowIso())
        }
        db.update("PostOfficeInformation", values, "ID=?", arrayOf(id.toString()))
    }

    fun addOffice(province: String, city: String, county: String, sitename: String): Long {
        val now = StampDb.nowIso()
        val officeUid = StampDb.uuid()
        db.beginTransaction()
        try {
            val values = ContentValues().apply {
                put("Province", province); put("City", city); put("County", county)
                put("Sitename", sitename); put("Update_time", LocalDate.now().toString())
                put("UID", officeUid); put("UpdatedAt", now)
            }
            val id = db.insert("PostOfficeInformation", null, values)
            val pm = ContentValues().apply {
                put("PostOfficeID", id); put("Status_ri", 0); put("Status_jing", 0)
                put("Update_time", LocalDate.now().toString()); put("UID", StampDb.uuid())
                put("PostOfficeUID", officeUid); put("UpdatedAt", now)
            }
            db.insert("Postmark", null, pm)
            db.setTransactionSuccessful()
            return id
        } finally {
            db.endTransaction()
        }
    }

    fun deleteOffice(id: Long) {
        val now = StampDb.nowIso()
        db.beginTransaction()
        try {
            db.execSQL("UPDATE PostOfficeInformation SET DeletedAt=?, UpdatedAt=? WHERE ID=?", arrayOf(now, now, id))
            db.execSQL("UPDATE Postmark SET DeletedAt=?, UpdatedAt=? WHERE PostOfficeID=? AND DeletedAt IS NULL", arrayOf(now, now, id))
            db.execSQL("UPDATE Image SET DeletedAt=?, UpdatedAt=?, img=NULL WHERE PostOfficeID=? AND DeletedAt IS NULL", arrayOf(now, now, id))
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun postmark(officeId: Long): Postmark {
        db.rawQuery(
            "SELECT * FROM Postmark WHERE PostOfficeID=? AND DeletedAt IS NULL",
            arrayOf(officeId.toString())
        ).use { c ->
            if (c.moveToFirst()) {
                return Postmark(
                    officeId = officeId,
                    uid = c.getString(c.getColumnIndexOrThrow("UID")),
                    statusRi = c.getInt(c.getColumnIndexOrThrow("Status_ri")),
                    statusJing = c.getInt(c.getColumnIndexOrThrow("Status_jing")),
                    note = c.getString(c.getColumnIndexOrThrow("Note")),
                    jingInfo = c.getString(c.getColumnIndexOrThrow("JingInformation")),
                    updatedAt = c.getString(c.getColumnIndexOrThrow("UpdatedAt")),
                    officeUid = c.getString(c.getColumnIndexOrThrow("PostOfficeUID")),
                )
            }
        }
        val office = office(officeId)
        val now = StampDb.nowIso()
        val values = ContentValues().apply {
            put("PostOfficeID", officeId); put("Status_ri", 0); put("Status_jing", 0)
            put("Update_time", LocalDate.now().toString()); put("UID", StampDb.uuid())
            put("PostOfficeUID", office?.uid); put("UpdatedAt", now)
        }
        db.insertWithOnConflict("Postmark", null, values, SQLiteDatabase.CONFLICT_REPLACE)
        return Postmark(officeId, values.getAsString("UID"), 0, 0, "", "", now)
    }

    fun savePostmark(officeId: Long, statusRi: Int, statusJing: Int, note: String, jingInfo: String) {
        postmark(officeId)
        val values = ContentValues().apply {
            put("Status_ri", statusRi); put("Status_jing", statusJing)
            put("Note", note); put("JingInformation", jingInfo)
            put("Update_time", LocalDate.now().toString()); put("UpdatedAt", StampDb.nowIso())
        }
        db.update("Postmark", values, "PostOfficeID=?", arrayOf(officeId.toString()))
    }

    fun images(officeId: Long): List<ImageRecord> {
        val list = mutableListOf<ImageRecord>()
        db.rawQuery(
            "SELECT ID, UID FROM Image WHERE PostOfficeID=? AND DeletedAt IS NULL AND img IS NOT NULL ORDER BY ID",
            arrayOf(officeId.toString())
        ).use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(0)
                val bytes = imageBytes(id) ?: continue
                list.add(ImageRecord(id, c.getString(1), bytes))
            }
        }
        return list
    }

    /**
     * Android CursorWindow 每行约 2MB；原图经常超过该限制，直接 SELECT img 会抛
     * SQLiteBlobTooBigException。这里按 512KB 分块读取，避免画廊/同步导出闪退。
     */
    fun imageBytes(id: Long): ByteArray? {
        val length = db.rawQuery("SELECT length(img) FROM Image WHERE ID=? AND DeletedAt IS NULL",
            arrayOf(id.toString())).use { c ->
            if (c.moveToFirst()) c.getLong(0) else 0L
        }
        if (length <= 0L) return null
        if (length <= 1_500_000L) {
            db.rawQuery("SELECT img FROM Image WHERE ID=? AND DeletedAt IS NULL", arrayOf(id.toString())).use { c ->
                return if (c.moveToFirst()) c.getBlob(0) else null
            }
        }
        val out = java.io.ByteArrayOutputStream(length.toInt())
        val chunkSize = 512 * 1024
        var offset = 1L
        while (offset <= length) {
            val size = minOf(chunkSize.toLong(), length - offset + 1).toInt()
            db.rawQuery(
                "SELECT substr(img, ?, ?) FROM Image WHERE ID=? AND DeletedAt IS NULL",
                arrayOf(offset.toString(), size.toString(), id.toString())
            ).use { c ->
                if (c.moveToFirst()) c.getBlob(0)?.let { out.write(it) }
            }
            offset += size
        }
        return out.toByteArray()
    }

    fun image(id: Long): ByteArray? = imageBytes(id)

    fun addImage(officeId: Long, bytes: ByteArray): Long {
        val office = office(officeId)
        val values = ContentValues().apply {
            put("PostOfficeID", officeId); put("img", bytes)
            put("UID", StampDb.uuid()); put("PostOfficeUID", office?.uid)
            put("SHA256", StampDb.sha256(bytes)); put("UpdatedAt", StampDb.nowIso())
        }
        return db.insert("Image", null, values)
    }

    fun deleteImage(id: Long) {
        val now = StampDb.nowIso()
        db.execSQL("UPDATE Image SET DeletedAt=?, UpdatedAt=?, img=NULL WHERE ID=?", arrayOf(now, now, id))
    }

    fun completion(province: String, city: String, county: String): CompletionData {
        val (w, args) = where("", province, city, county)
        val sql = """
            SELECT p.ID, p.Province, p.City, p.County, p.Sitename, pm.Status_ri, pm.Status_jing
            FROM PostOfficeInformation p
            LEFT JOIN Postmark pm ON p.ID=pm.PostOfficeID AND pm.DeletedAt IS NULL
            $w ORDER BY p.Province, p.City, p.County, p.Sitename
        """.trimIndent()
        val rows = mutableListOf<CompletionRow>()
        var completed = 0; var partial = 0; var notCompleted = 0
        db.rawQuery(sql, args).use { c ->
            while (c.moveToNext()) {
                val ri = c.getInt(5); val jing = c.getInt(6)
                rows.add(CompletionRow(c.getLong(0), c.getString(1), c.getString(2), c.getString(3), c.getString(4), ri, jing))
                when {
                    (ri == 1 && jing == 1) || (ri == 1 && jing == 2) -> completed++
                    (ri == 1 && jing == 0) || (ri == 0 && jing == 1) -> partial++
                    else -> notCompleted++
                }
            }
        }
        val total = rows.size
        return CompletionData(rows, total, completed, partial, notCompleted, if (total == 0) 0.0 else completed * 100.0 / total)
    }

    fun postmarkCounts(): PostmarkCounts {
        var riDone = 0; var riTodo = 0; var jingDone = 0; var jingTodo = 0; var jingNone = 0
        val base = "FROM Postmark pm JOIN PostOfficeInformation p ON p.ID=pm.PostOfficeID " +
            "WHERE p.DeletedAt IS NULL AND pm.DeletedAt IS NULL"
        db.rawQuery("SELECT SUM(pm.Status_ri=1), SUM(pm.Status_ri=0) $base", null).use { c ->
            if (c.moveToFirst()) { riDone = c.getInt(0); riTodo = c.getInt(1) }
        }
        db.rawQuery("SELECT SUM(pm.Status_jing=1), SUM(pm.Status_jing=0), SUM(pm.Status_jing=2) $base", null).use { c ->
            if (c.moveToFirst()) { jingDone = c.getInt(0); jingTodo = c.getInt(1); jingNone = c.getInt(2) }
        }
        return PostmarkCounts(riDone, riTodo, jingDone, jingTodo, jingNone)
    }

    fun riRows(): List<RiRow> {
        val list = mutableListOf<RiRow>()
        db.rawQuery(
            """
            SELECT p.ID, p.Province, p.City, p.County, p.Sitename
            FROM PostOfficeInformation p JOIN Postmark pm ON p.ID=pm.PostOfficeID AND pm.DeletedAt IS NULL
            WHERE p.DeletedAt IS NULL AND pm.Status_ri=1
            ORDER BY p.Province, p.City, p.County, p.Sitename
            """.trimIndent(), null
        ).use { c -> while (c.moveToNext()) list.add(RiRow(c.getLong(0), c.getString(1), c.getString(2), c.getString(3), c.getString(4))) }
        return list
    }

    fun jingRows(): List<JingRow> {
        val list = mutableListOf<JingRow>()
        db.rawQuery(
            """
            SELECT p.ID, p.Province, p.City, p.County, p.Sitename, pm.JingInformation
            FROM PostOfficeInformation p JOIN Postmark pm ON p.ID=pm.PostOfficeID AND pm.DeletedAt IS NULL
            WHERE p.DeletedAt IS NULL AND pm.Status_jing=1
            ORDER BY p.Province, p.City, p.County, p.Sitename
            """.trimIndent(), null
        ).use { c -> while (c.moveToNext()) list.add(JingRow(c.getLong(0), c.getString(1), c.getString(2), c.getString(3), c.getString(4), c.getString(5))) }
        return list
    }

    fun todoRows(filter: Int): List<TodoRow> {
        val extra = when (filter) {
            1 -> " AND pm.Status_ri=0"
            2 -> " AND pm.Status_jing=0"
            3 -> " AND pm.Status_ri=0 AND pm.Status_jing=0"
            else -> ""
        }
        val list = mutableListOf<TodoRow>()
        db.rawQuery(
            """
            SELECT p.ID, p.Province, p.City, p.County, p.Sitename,
                   CASE WHEN pm.Status_ri=1 THEN '已集' ELSE '未集' END,
                   CASE pm.Status_jing WHEN 0 THEN '未集' WHEN 1 THEN '已集' WHEN 2 THEN '本局无景戳' ELSE '未集' END
            FROM PostOfficeInformation p JOIN Postmark pm ON p.ID=pm.PostOfficeID AND pm.DeletedAt IS NULL
            WHERE p.DeletedAt IS NULL$extra
            ORDER BY p.Province, p.City, p.County, p.Sitename
            """.trimIndent(), null
        ).use { c ->
            while (c.moveToNext()) list.add(TodoRow(c.getLong(0), c.getString(1), c.getString(2), c.getString(3), c.getString(4), c.getString(5), c.getString(6)))
        }
        return list
    }

    fun galleryCount(): Int {
        db.rawQuery(
            "SELECT COUNT(*) FROM Image i JOIN PostOfficeInformation p ON i.PostOfficeID=p.ID " +
                "WHERE p.DeletedAt IS NULL AND i.DeletedAt IS NULL AND i.img IS NOT NULL", null
        ).use { c -> return if (c.moveToFirst()) c.getInt(0) else 0 }
    }

    fun gallery(limit: Int, offset: Int): List<GalleryImage> {
        val list = mutableListOf<GalleryImage>()
        db.rawQuery(
            """
            SELECT i.ID, p.ID, p.Province, p.City, p.County, p.Sitename
            FROM Image i JOIN PostOfficeInformation p ON i.PostOfficeID=p.ID
            WHERE p.DeletedAt IS NULL AND i.DeletedAt IS NULL AND i.img IS NOT NULL
            ORDER BY i.ID DESC LIMIT ? OFFSET ?
            """.trimIndent(), arrayOf(limit.toString(), offset.toString())
        ).use { c ->
            while (c.moveToNext()) {
                list.add(GalleryImage(c.getLong(0), c.getLong(1), c.getString(2), c.getString(3), c.getString(4), c.getString(5), null))
            }
        }
        return list
    }

    fun counts(): DbCounts {
        var offices = 0; var postmarks = 0; var images = 0
        db.rawQuery("SELECT COUNT(*) FROM PostOfficeInformation WHERE DeletedAt IS NULL", null).use { c -> if (c.moveToFirst()) offices = c.getInt(0) }
        db.rawQuery(
            "SELECT COUNT(*) FROM Postmark pm JOIN PostOfficeInformation p ON p.ID=pm.PostOfficeID " +
                "WHERE p.DeletedAt IS NULL AND pm.DeletedAt IS NULL", null
        ).use { c -> if (c.moveToFirst()) postmarks = c.getInt(0) }
        images = galleryCount()
        return DbCounts(offices, postmarks, images)
    }

    fun sqlite(): SQLiteDatabase = db

    fun allOffices(): List<Office> {
        val list = mutableListOf<Office>()
        val sql = """
            SELECT p.*, pm."Status_ri", pm."Status_jing"
            FROM "PostOfficeInformation" p
            LEFT JOIN "Postmark" pm ON p."ID"=pm."PostOfficeID" AND pm."DeletedAt" IS NULL
            WHERE p."DeletedAt" IS NULL AND p."UID" IS NOT NULL
            ORDER BY p."ID"
        """.trimIndent()
        db.rawQuery(sql, null).use { c -> while (c.moveToNext()) list.add(c.toOffice()) }
        return list
    }

    fun allPostmarks(): List<Postmark> {
        val list = mutableListOf<Postmark>()
        db.rawQuery(
            """
            SELECT pm.*, p."UID" AS office_uid FROM "Postmark" pm
            JOIN "PostOfficeInformation" p ON p."ID"=pm."PostOfficeID"
            WHERE p."DeletedAt" IS NULL AND pm."DeletedAt" IS NULL
            """.trimIndent(), null
        ).use { c ->
            while (c.moveToNext()) {
                list.add(Postmark(
                    officeId = c.getLong(c.getColumnIndexOrThrow("PostOfficeID")),
                    uid = c.getString(c.getColumnIndexOrThrow("UID")),
                    statusRi = c.getInt(c.getColumnIndexOrThrow("Status_ri")),
                    statusJing = c.getInt(c.getColumnIndexOrThrow("Status_jing")),
                    note = c.getString(c.getColumnIndexOrThrow("Note")),
                    jingInfo = c.getString(c.getColumnIndexOrThrow("JingInformation")),
                    updatedAt = c.getString(c.getColumnIndexOrThrow("UpdatedAt")),
                    officeUid = c.getString(c.getColumnIndexOrThrow("office_uid")),
                ))
            }
        }
        return list
    }

    private val officeColumnMap = mapOf(
        "province" to "Province", "city" to "City", "county" to "County",
        "sitename" to "Sitename", "zipcode" to "ZipCode", "jinrong" to "Jinrong",
        "address" to "Address", "phone" to "Phone", "time" to "Time",
        "site_suffix" to "SiteSuffix",
    )

    fun applyLanOffice(uid: String, fields: Map<String, String?>, full: Boolean) {
        val now = StampDb.nowIso()
        val today = LocalDate.now().toString()
        val existing = db.rawQuery("SELECT ID FROM PostOfficeInformation WHERE UID=?", arrayOf(uid)).use {
            if (it.moveToFirst()) it.getLong(0) else null
        }
        if (existing != null) {
            val values = ContentValues()
            fields.forEach { (key, value) ->
                officeColumnMap[key]?.let { column ->
                    if (value == null) values.putNull(column) else values.put(column, value)
                }
            }
            if (values.size() > 0) {
                values.put("Update_time", today); values.put("UpdatedAt", now)
                db.update("PostOfficeInformation", values, "ID=?", arrayOf(existing.toString()))
            }
        } else if (full) {
            val values = ContentValues()
            officeColumnMap.forEach { (key, column) ->
                val value = fields[key]
                if (value == null) values.putNull(column) else values.put(column, value)
            }
            values.put("UID", uid); values.put("Update_time", today); values.put("UpdatedAt", now)
            db.insert("PostOfficeInformation", null, values)
        }
    }

    fun applyLanPostmark(officeUid: String, uid: String?, fields: Map<String, String?>, full: Boolean) {
        val office = db.rawQuery("SELECT ID FROM PostOfficeInformation WHERE UID=?", arrayOf(officeUid)).use {
            if (it.moveToFirst()) it.getLong(0) else null
        } ?: return
        val now = StampDb.nowIso()
        val today = LocalDate.now().toString()
        val existing = db.rawQuery(
            "SELECT PostOfficeID FROM Postmark WHERE UID=? OR PostOfficeID=?",
            arrayOf(uid ?: "", office.toString())
        ).use { if (it.moveToFirst()) it.getLong(0) else null }
        val values = ContentValues()
        fields.forEach { (key, value) ->
            when (key) {
                "status_ri" -> values.put("Status_ri", value?.toIntOrNull() ?: 0)
                "status_jing" -> values.put("Status_jing", value?.toIntOrNull() ?: 0)
                "note" -> if (value == null) values.putNull("Note") else values.put("Note", value)
                "jing_information" -> if (value == null) values.putNull("JingInformation") else values.put("JingInformation", value)
            }
        }
        if (existing != null) {
            if (values.size() > 0) {
                values.put("Update_time", today); values.put("UpdatedAt", now)
                db.update("Postmark", values, "PostOfficeID=?", arrayOf(existing.toString()))
            }
        } else if (full) {
            values.put("PostOfficeID", office)
            values.put("UID", uid ?: StampDb.uuid())
            values.put("PostOfficeUID", officeUid)
            values.put("Update_time", today); values.put("UpdatedAt", now)
            db.insertWithOnConflict("Postmark", null, values, SQLiteDatabase.CONFLICT_REPLACE)
        }
    }

    fun databaseFile() = db.path
}