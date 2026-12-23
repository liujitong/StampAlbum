package com.liujitong.stampalbum.data

import android.content.ContentValues
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import java.io.File
import java.time.LocalDate

data class UnlocatedRow(
    val id: Long, val uid: String, val province: String?, val city: String?,
    val county: String?, val address: String?,
)

class Repository(private val helper: StampDb) {

    private val db: SQLiteDatabase get() = helper.writableDatabase

    init {
        helper.ensureReady()
    }

    private val joined = "FROM \"PostOfficeInformation\" p LEFT JOIN \"Postmark\" pm " +
        "ON p.\"ID\"=pm.\"PostOfficeID\" AND pm.\"DeletedAt\" IS NULL"

    private fun where(
        search: String, province: String, city: String, county: String,
        status: String = "", favoriteOnly: Boolean = false,
    ): Pair<String, Array<String>> {
        val parts = mutableListOf("p.\"DeletedAt\" IS NULL")
        val args = mutableListOf<String>()
        if (search.isNotBlank()) {
            parts.add("(p.\"Sitename\" LIKE ? OR p.\"Address\" LIKE ? OR p.\"ZipCode\" LIKE ? " +
                "OR p.\"Phone\" LIKE ? OR p.\"County\" LIKE ? OR p.\"City\" LIKE ?)")
            repeat(6) { args.add("%$search%") }
        }
        if (province.isNotBlank()) { parts.add("p.\"Province\" = ?"); args.add(province) }
        if (city.isNotBlank()) { parts.add("p.\"City\" = ?"); args.add(city) }
        if (county.isNotBlank()) { parts.add("p.\"County\" = ?"); args.add(county) }
        if (favoriteOnly) parts.add("COALESCE(p.\"Favorite\", 0) = 1")
        val ri = "COALESCE(pm.\"Status_ri\", 0)"
        val jing = "COALESCE(pm.\"Status_jing\", 0)"
        val done = "($ri = 1 AND $jing IN (1, 2))"
        val partial = "(NOT $done AND ($ri = 1 OR $jing = 1))"
        when (status) {
            "done" -> parts.add(done)
            "partial" -> parts.add(partial)
            "todo" -> parts.add("(NOT $done AND NOT $partial)")
            "ri_done" -> parts.add("$ri = 1")
            "ri_todo" -> parts.add("$ri = 0")
            "jing_done" -> parts.add("$jing = 1")
            "jing_todo" -> parts.add("$jing = 0")
        }
        return " WHERE " + parts.joinToString(" AND ") to args.toTypedArray()
    }

    private fun Cursor.textOf(column: String): String? {
        val idx = getColumnIndex(column)
        return if (idx < 0 || isNull(idx)) null else getString(idx)
    }

    private fun Cursor.doubleOf(column: String): Double? {
        val idx = getColumnIndex(column)
        return if (idx < 0 || isNull(idx)) null else getDouble(idx)
    }

    private fun Cursor.toOffice(): Office = Office(
        id = getLong(getColumnIndexOrThrow("ID")),
        uid = textOf("UID") ?: "",
        province = textOf("Province"),
        city = textOf("City"),
        county = textOf("County"),
        sitename = textOf("Sitename"),
        zipcode = textOf("ZipCode"),
        jinrong = textOf("Jinrong"),
        address = textOf("Address"),
        phone = textOf("Phone"),
        time = textOf("Time"),
        suffix = textOf("SiteSuffix"),
        updateTime = textOf("Update_time"),
        updatedAt = textOf("UpdatedAt"),
        deletedAt = textOf("DeletedAt"),
        statusRi = textOf("Status_ri")?.toIntOrNull() ?: 0,
        statusJing = textOf("Status_jing")?.toIntOrNull() ?: 0,
        note = textOf("pm_note"),
        jingInfo = textOf("pm_jing"),
        latitude = doubleOf("Latitude"),
        longitude = doubleOf("Longitude"),
        geoPrecision = textOf("GeoPrecision"),
        geocodedAt = textOf("GeocodedAt"),
        favorite = (textOf("Favorite")?.toIntOrNull() ?: 0) == 1,
    )

    private val officeSelect = "SELECT p.*, pm.\"Status_ri\", pm.\"Status_jing\", " +
        "pm.\"Note\" AS pm_note, pm.\"JingInformation\" AS pm_jing $joined"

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

    fun countOffices(
        search: String, province: String, city: String, county: String,
        status: String = "", favoriteOnly: Boolean = false,
    ): Int {
        val (w, args) = where(search, province, city, county, status, favoriteOnly)
        db.rawQuery("SELECT COUNT(*) $joined$w", args).use { c ->
            return if (c.moveToFirst()) c.getInt(0) else 0
        }
    }

    fun offices(
        search: String, province: String, city: String, county: String, limit: Int, offset: Int,
        status: String = "", favoriteOnly: Boolean = false, sort: String = "region",
    ): List<Office> {
        val (w, args) = where(search, province, city, county, status, favoriteOnly)
        val all = args.toMutableList()
        all.add(limit.toString()); all.add(offset.toString())
        val order = when (sort) {
            "name" -> "p.\"Sitename\" COLLATE NOCASE, p.\"ID\""
            "updated" -> "COALESCE(p.\"UpdatedAt\", '') DESC, p.\"ID\" DESC"
            "id" -> "p.\"ID\""
            else -> "p.\"Province\", p.\"City\", p.\"County\", p.\"Sitename\", p.\"ID\""
        }
        val sql = "$officeSelect $w ORDER BY $order LIMIT ? OFFSET ?"
        val list = mutableListOf<Office>()
        db.rawQuery(sql, all.toTypedArray()).use { c -> while (c.moveToNext()) list.add(c.toOffice()) }
        return list
    }

    fun office(id: Long): Office? {
        val sql = "$officeSelect WHERE p.\"ID\"=? AND p.\"DeletedAt\" IS NULL"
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
                put("UID", officeUid); put("UpdatedAt", now); put("Favorite", 0)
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

    fun setFavorite(officeId: Long, value: Boolean? = null): Boolean {
        val current = db.rawQuery("SELECT COALESCE(Favorite,0) FROM PostOfficeInformation WHERE ID=?",
            arrayOf(officeId.toString())).use { c -> if (c.moveToFirst()) c.getInt(0) == 1 else false }
        val next = value ?: !current
        db.execSQL("UPDATE PostOfficeInformation SET Favorite=?, UpdatedAt=? WHERE ID=?",
            arrayOf(if (next) 1 else 0, StampDb.nowIso(), officeId))
        return next
    }

    fun setOfficeGeo(officeId: Long, latitude: Double, longitude: Double, precision: String) {
        val now = StampDb.nowIso()
        db.execSQL(
            "UPDATE PostOfficeInformation SET Latitude=?, Longitude=?, GeoPrecision=?, GeocodedAt=?, UpdatedAt=? WHERE ID=?",
            arrayOf(latitude, longitude, precision, now, now, officeId)
        )
    }

    fun clearOfficeGeo(officeId: Long) {
        db.execSQL(
            "UPDATE PostOfficeInformation SET Latitude=NULL, Longitude=NULL, GeoPrecision=NULL, GeocodedAt=NULL, UpdatedAt=? WHERE ID=?",
            arrayOf(StampDb.nowIso(), officeId)
        )
    }

    fun geoCounts(): Pair<Int, Int> {
        var located = 0; var total = 0
        db.rawQuery(
            "SELECT COUNT(*), SUM(CASE WHEN Latitude IS NOT NULL AND Longitude IS NOT NULL THEN 1 ELSE 0 END) " +
                "FROM PostOfficeInformation WHERE DeletedAt IS NULL", null
        ).use { c -> if (c.moveToFirst()) { total = c.getInt(0); located = c.getInt(1) } }
        return located to total
    }

    fun unlocatedRows(onlyMissing: Boolean = true): List<UnlocatedRow> {
        val extra = if (onlyMissing) " AND (Latitude IS NULL OR Longitude IS NULL)" else ""
        val list = mutableListOf<UnlocatedRow>()
        db.rawQuery(
            "SELECT ID, COALESCE(UID,''), Province, City, County, Address FROM PostOfficeInformation " +
                "WHERE DeletedAt IS NULL$extra ORDER BY Province, City, County, ID", null
        ).use { c ->
            while (c.moveToNext()) {
                list.add(UnlocatedRow(c.getLong(0), c.getString(1), c.getString(2), c.getString(3), c.getString(4), c.getString(5)))
            }
        }
        return list
    }

    fun favoriteCount(): Int {
        db.rawQuery("SELECT COUNT(*) FROM PostOfficeInformation WHERE DeletedAt IS NULL AND COALESCE(Favorite,0)=1", null).use { c ->
            return if (c.moveToFirst()) c.getInt(0) else 0
        }
    }

    fun mapPoints(favoriteOnly: Boolean = false): List<GeoPoint> {
        val list = mutableListOf<GeoPoint>()
        val extra = if (favoriteOnly) " AND COALESCE(p.Favorite,0)=1" else ""
        db.rawQuery(
            "SELECT p.ID, COALESCE(p.UID,''), COALESCE(p.Sitename,''), p.Province, p.City, p.County, " +
                "p.Latitude, p.Longitude, p.GeoPrecision, COALESCE(p.Favorite,0), COALESCE(pm.Status_ri,0), COALESCE(pm.Status_jing,0) " +
                "FROM PostOfficeInformation p LEFT JOIN Postmark pm ON p.ID=pm.PostOfficeID AND pm.DeletedAt IS NULL " +
                "WHERE p.DeletedAt IS NULL AND p.Latitude IS NOT NULL AND p.Longitude IS NOT NULL$extra ORDER BY p.ID", null
        ).use { c ->
            while (c.moveToNext()) {
                val region = listOfNotNull(c.getString(3), c.getString(4), c.getString(5))
                    .filter { it.isNotBlank() }.joinToString(" ")
                val ri = c.getInt(10); val jing = c.getInt(11)
                list.add(GeoPoint(c.getLong(0), c.getString(1), c.getString(2), region, c.getDouble(6), c.getDouble(7),
                    c.getString(8), c.getInt(9) == 1, ri == 1 && (jing == 1 || jing == 2)))
            }
        }
        return list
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

    fun gallery(limit: Int, offset: Int, search: String = ""): List<GalleryImage> {
        val list = mutableListOf<GalleryImage>()
        val args = mutableListOf<String>()
        var extra = ""
        if (search.isNotBlank()) {
            extra = " AND (p.Sitename LIKE ? OR p.Address LIKE ? OR p.County LIKE ? OR pm.Note LIKE ?)"
            repeat(4) { args.add("%$search%") }
        }
        args.add(limit.toString()); args.add(offset.toString())
        db.rawQuery(
            """
            SELECT i.ID, p.ID, p.Province, p.City, p.County, p.Sitename
            FROM Image i JOIN PostOfficeInformation p ON i.PostOfficeID=p.ID
            LEFT JOIN Postmark pm ON p.ID=pm.PostOfficeID AND pm.DeletedAt IS NULL
            WHERE p.DeletedAt IS NULL AND i.DeletedAt IS NULL AND i.img IS NOT NULL$extra
            ORDER BY i.ID DESC LIMIT ? OFFSET ?
            """.trimIndent(), args.toTypedArray()
        ).use { c ->
            while (c.moveToNext()) {
                list.add(GalleryImage(c.getLong(0), c.getLong(1), c.getString(2), c.getString(3), c.getString(4), c.getString(5), null))
            }
        }
        return list
    }

    fun galleryCountSearch(search: String): Int {
        if (search.isBlank()) return galleryCount()
        db.rawQuery(
            "SELECT COUNT(*) FROM Image i JOIN PostOfficeInformation p ON i.PostOfficeID=p.ID " +
                "LEFT JOIN Postmark pm ON p.ID=pm.PostOfficeID AND pm.DeletedAt IS NULL " +
                "WHERE p.DeletedAt IS NULL AND i.DeletedAt IS NULL AND i.img IS NOT NULL " +
                "AND (p.Sitename LIKE ? OR p.Address LIKE ? OR p.County LIKE ? OR pm.Note LIKE ?)",
            arrayOf("%$search%", "%$search%", "%$search%", "%$search%")
        ).use { c -> return if (c.moveToFirst()) c.getInt(0) else 0 }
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
        val sql = "$officeSelect WHERE p.\"DeletedAt\" IS NULL AND p.\"UID\" IS NOT NULL ORDER BY p.\"ID\""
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

    fun provinceProgress(): List<ProvinceProgress> {
        val list = mutableListOf<ProvinceProgress>()
        db.rawQuery(
            """
            SELECT COALESCE(NULLIF(p.Province,''),'未知') AS prov, COUNT(*) AS total,
                   SUM(CASE WHEN COALESCE(pm.Status_ri,0)=1 AND COALESCE(pm.Status_jing,0) IN (1,2) THEN 1 ELSE 0 END) AS done,
                   SUM(CASE WHEN COALESCE(pm.Status_ri,0)=1 AND COALESCE(pm.Status_jing,0)=0 THEN 1 ELSE 0 END) AS partial
            FROM PostOfficeInformation p
            LEFT JOIN Postmark pm ON p.ID=pm.PostOfficeID AND pm.DeletedAt IS NULL
            WHERE p.DeletedAt IS NULL GROUP BY p.Province ORDER BY total DESC
            """.trimIndent(), null
        ).use { c ->
            while (c.moveToNext()) {
                val total = c.getInt(1); val done = c.getInt(2); val partial = c.getInt(3)
                list.add(ProvinceProgress(c.getString(0), total, done, partial,
                    if (total == 0) 0.0 else done * 100.0 / total))
            }
        }
        return list
    }

    private fun achievements(counts: DbCounts, completion: CompletionData, jingDone: Int, provinces: List<ProvinceProgress>): List<Achievement> {
        val located = geoCounts().first
        val fav = favoriteCount()
        return listOf(
            Achievement("first", "第一枚", "收集到第一枚邮戳", completion.completed >= 1, "📮"),
            Achievement("ri10", "十戳达人", "收集 10 个日戳", counts.postmarks >= 10 && completion.completed + completion.partial >= 10, "🔟"),
            Achievement("ri100", "百戳藏家", "收集 100 个日戳", completion.completed >= 100, "💯"),
            Achievement("jing10", "景戳寻宝", "收集 10 个景戳", jingDone >= 10, "🏞️"),
            Achievement("image10", "戳影记录", "上传 10 张戳图", counts.images >= 10, "📷"),
            Achievement("fav5", "心头好", "收藏 5 个网点", fav >= 5, "⭐"),
            Achievement("map50", "地图行者", "定位 50 个网点", located >= 50, "🗺️"),
            Achievement("province", "一省通关", "任一省份完成率 100%", provinces.any { it.total > 0 && it.completed == it.total }, "🏆"),
            Achievement("hundred", "百局全藏", "收集 100 个网点邮戳", completion.completed >= 100, "🌟"),
        )
    }

    fun dashboard(): DashboardData {
        val counts = counts()
        val completion = completion("", "", "")
        val pm = postmarkCounts()
        val prov = provinceProgress()
        val logs = listLogs(12)
        val (located, _) = geoCounts()
        return DashboardData(counts, completion, pm, prov, achievements(counts, completion, pm.jingDone, prov),
            logs, favoriteCount(), located)
    }

    fun addLog(category: String, summary: String) {
        val values = ContentValues().apply {
            put("Category", category); put("Summary", summary.take(500)); put("CreatedAt", StampDb.nowIso())
        }
        runCatching { db.insert("SyncLog", null, values) }
        runCatching { db.execSQL("DELETE FROM SyncLog WHERE ID NOT IN (SELECT ID FROM SyncLog ORDER BY ID DESC LIMIT 300)") }
    }

    fun listLogs(limit: Int = 20): List<LogEntry> {
        val list = mutableListOf<LogEntry>()
        runCatching {
            db.rawQuery("SELECT ID, Category, Summary, CreatedAt FROM SyncLog ORDER BY ID DESC LIMIT ?",
                arrayOf(limit.toString())).use { c ->
                while (c.moveToNext()) {
                    list.add(LogEntry(c.getLong(0), c.getString(1) ?: "", c.getString(2) ?: "", c.getString(3) ?: ""))
                }
            }
        }
        return list
    }

    // ---------- 备份与体检 ----------
    fun backupDir(): File = File(helper.context.filesDir, "backups")

    fun backupNow(label: String = "手动"): File {
        val dir = backupDir()
        dir.mkdirs()
        val stamp = java.text.SimpleDateFormat("yyyyMMdd_HHmmss", java.util.Locale.CHINA).format(java.util.Date())
        val target = File(dir, "Post_${label}_$stamp.db")
        if (target.exists()) target.delete()
        db.execSQL("VACUUM INTO '${target.absolutePath.replace("'", "''")}'")
        pruneBackups(keep = 12)
        return target
    }

    fun pruneBackups(keep: Int = 12) {
        val files = backupDir().listFiles { f -> f.isFile && f.name.endsWith(".db") }
            ?.sortedByDescending { it.lastModified() } ?: return
        files.drop(keep).forEach { runCatching { it.delete() } }
    }

    fun listBackups(): List<File> =
        backupDir().listFiles { f -> f.isFile && f.name.endsWith(".db") }
            ?.sortedByDescending { it.lastModified() } ?: emptyList()

    fun integrityCheck(): Pair<Boolean, String> {
        var ok = false; var msg = ""
        db.rawQuery("PRAGMA integrity_check", null).use { c ->
            if (c.moveToFirst()) { msg = c.getString(0) ?: ""; ok = msg == "ok" }
        }
        return ok to msg
    }

    fun orphanCounts(): Pair<Int, Int> {
        var pm = 0; var img = 0
        db.rawQuery("SELECT COUNT(*) FROM Postmark WHERE PostOfficeID NOT IN (SELECT ID FROM PostOfficeInformation)",
            null).use { c -> if (c.moveToFirst()) pm = c.getInt(0) }
        db.rawQuery("SELECT COUNT(*) FROM Image WHERE PostOfficeID IS NOT NULL AND PostOfficeID NOT IN (SELECT ID FROM PostOfficeInformation)",
            null).use { c -> if (c.moveToFirst()) img = c.getInt(0) }
        return pm to img
    }

    fun cleanupOrphans(): Pair<Int, Int> {
        val before = orphanCounts()
        db.execSQL("DELETE FROM Postmark WHERE PostOfficeID NOT IN (SELECT ID FROM PostOfficeInformation)")
        db.execSQL("DELETE FROM Image WHERE PostOfficeID IS NOT NULL AND PostOfficeID NOT IN (SELECT ID FROM PostOfficeInformation)")
        return before
    }

    private val officeColumnMap = mapOf(
        "province" to "Province", "city" to "City", "county" to "County",
        "sitename" to "Sitename", "zipcode" to "ZipCode", "jinrong" to "Jinrong",
        "address" to "Address", "phone" to "Phone", "time" to "Time",
        "site_suffix" to "SiteSuffix",
    )

    /** 旧版局域网协议兼容（v3 客户端使用 LanClient 智能合并）。 */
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

    fun deviceId(): String = helper.deviceId()

    fun deviceName(): String = helper.deviceName()
}