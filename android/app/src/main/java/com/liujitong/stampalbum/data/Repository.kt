package com.liujitong.stampalbum.data

import android.content.ContentValues
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import java.io.File
import java.time.LocalDate
import java.time.YearMonth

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
        jingCards = textOf("pm_cards"),
        openDays = Schedule.DAY_COLUMNS.map { column ->
            val idx = getColumnIndex(column)
            if (idx < 0 || isNull(idx)) null else getInt(idx)
        },
        openHours = textOf("OpenHours"),
        favorite = (textOf("Favorite")?.toIntOrNull() ?: 0) == 1,
    )

    private val officeSelect = "SELECT p.*, pm.\"Status_ri\", pm.\"Status_jing\", " +
        "pm.\"Note\" AS pm_note, pm.\"JingInformation\" AS pm_jing, pm.\"JingCards\" AS pm_cards $joined"

    fun provinces(): List<String> = queryStrings(
        "SELECT DISTINCT Province FROM PostOfficeInformation WHERE DeletedAt IS NULL AND Province IS NOT NULL AND Province != '' ORDER BY Province"
    ).filter { !Regions.isExcludedProvince(it) }

    fun cities(province: String): List<String> {
        if (Regions.isExcludedProvince(province)) return emptyList()
        return queryStrings(
            "SELECT DISTINCT City FROM PostOfficeInformation WHERE DeletedAt IS NULL AND City IS NOT NULL AND City != ''" +
                (if (province.isNotBlank()) " AND Province=?" else "") + " ORDER BY City",
            if (province.isNotBlank()) arrayOf(province) else emptyArray()
        )
    }

    fun counties(province: String, city: String): List<String> {
        if (Regions.isExcludedProvince(province)) return emptyList()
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

    private fun putDayFlags(values: ContentValues, openDays: List<Int?>) {
        Schedule.DAY_COLUMNS.forEachIndexed { index, column ->
            val flag = openDays.getOrNull(index)
            if (flag == null) values.putNull(column) else values.put(column, flag)
        }
    }

    fun saveOffice(id: Long, province: String, city: String, county: String, sitename: String,
                   suffix: String, zipcode: String, address: String, jinrong: String,
                   phone: String, time: String, openDays: List<Int?>? = null, openHours: String? = null) {
        val values = ContentValues().apply {
            put("Province", province); put("City", city); put("County", county)
            put("Sitename", sitename); put("SiteSuffix", suffix); put("ZipCode", zipcode)
            put("Address", address); put("Jinrong", jinrong); put("Phone", phone)
            val hours = if (openHours != null) Schedule.normalizeHours(openHours) else null
            val summary = if (openDays != null) Schedule.summarize(openDays, hours ?: "") else time
            put("Time", if (summary.isBlank()) "未知" else summary)
            if (openDays != null) putDayFlags(this, openDays)
            if (hours != null) put("OpenHours", hours)
            put("Update_time", LocalDate.now().toString()); put("UpdatedAt", StampDb.nowIso())
        }
        db.update("PostOfficeInformation", values, "ID=?", arrayOf(id.toString()))
    }

    fun saveOfficeSchedule(id: Long, openDays: List<Int?>, openHours: String) {
        val hours = Schedule.normalizeHours(openHours)
        val values = ContentValues().apply {
            putDayFlags(this, openDays)
            put("OpenHours", hours); put("Time", Schedule.summarize(openDays, hours))
            put("Update_time", LocalDate.now().toString()); put("UpdatedAt", StampDb.nowIso())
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

    fun favoriteCount(): Int {
        db.rawQuery("SELECT COUNT(*) FROM PostOfficeInformation WHERE DeletedAt IS NULL AND COALESCE(Favorite,0)=1", null).use { c ->
            return if (c.moveToFirst()) c.getInt(0) else 0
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
                    jingCards = c.getString(c.getColumnIndexOrThrow("JingCards")),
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
        return Postmark(officeId, values.getAsString("UID"), 0, 0, "", "", now, office?.uid, null)
    }

    fun savePostmark(officeId: Long, statusRi: Int, statusJing: Int, note: String, jingInfo: String,
                     jingCards: String? = null) {
        postmark(officeId)
        val values = ContentValues().apply {
            put("Status_ri", statusRi); put("Status_jing", statusJing)
            put("Note", note); put("JingInformation", jingInfo)
            if (jingCards != null) put("JingCards", jingCards)
            put("Update_time", LocalDate.now().toString()); put("UpdatedAt", StampDb.nowIso())
        }
        db.update("Postmark", values, "PostOfficeID=?", arrayOf(officeId.toString()))
    }

    fun images(officeId: Long): List<ImageRecord> {
        val list = mutableListOf<ImageRecord>()
        db.rawQuery(
            "SELECT ID, UID, Name FROM Image WHERE PostOfficeID=? AND DeletedAt IS NULL AND img IS NOT NULL ORDER BY ID",
            arrayOf(officeId.toString())
        ).use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(0)
                val bytes = imageBytes(id) ?: continue
                list.add(ImageRecord(id, c.getString(1), bytes, c.getString(2)))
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

    fun addImage(officeId: Long, bytes: ByteArray, name: String? = null): Long {
        val office = office(officeId)
        val cleanName = name?.trim()?.take(80)?.ifBlank { null }
        val values = ContentValues().apply {
            put("PostOfficeID", officeId); put("img", bytes)
            put("UID", StampDb.uuid()); put("PostOfficeUID", office?.uid)
            put("SHA256", StampDb.sha256(bytes)); put("UpdatedAt", StampDb.nowIso())
            if (cleanName != null) put("Name", cleanName) else putNull("Name")
        }
        return db.insert("Image", null, values)
    }

    fun renameImage(id: Long, name: String) {
        val clean = name.trim().replace(Regex("\\s+"), " ").take(80)
        val values = ContentValues().apply {
            if (clean.isBlank()) putNull("Name") else put("Name", clean)
            put("UpdatedAt", StampDb.nowIso())
        }
        db.update("Image", values, "ID=?", arrayOf(id.toString()))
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
            extra = " AND (COALESCE(i.Name,'') LIKE ? OR p.Sitename LIKE ? OR p.Address LIKE ? OR p.County LIKE ? OR pm.Note LIKE ?)"
            repeat(5) { args.add("%$search%") }
        }
        args.add(limit.toString()); args.add(offset.toString())
        db.rawQuery(
            """
            SELECT i.ID, p.ID, p.Province, p.City, p.County, p.Sitename, i.Name, p.SiteSuffix
            FROM Image i JOIN PostOfficeInformation p ON i.PostOfficeID=p.ID
            LEFT JOIN Postmark pm ON p.ID=pm.PostOfficeID AND pm.DeletedAt IS NULL
            WHERE p.DeletedAt IS NULL AND i.DeletedAt IS NULL AND i.img IS NOT NULL$extra
            ORDER BY i.ID DESC LIMIT ? OFFSET ?
            """.trimIndent(), args.toTypedArray()
        ).use { c ->
            while (c.moveToNext()) {
                list.add(
                    GalleryImage(
                        id = c.getLong(0), officeId = c.getLong(1),
                        province = c.getString(2), city = c.getString(3), county = c.getString(4),
                        sitename = c.getString(5), bitmap = null, name = c.getString(6),
                        suffix = c.getString(7),
                    )
                )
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
                "AND (COALESCE(i.Name,'') LIKE ? OR p.Sitename LIKE ? OR p.Address LIKE ? OR p.County LIKE ? OR pm.Note LIKE ?)",
            arrayOf("%$search%", "%$search%", "%$search%", "%$search%", "%$search%")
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
                    jingCards = c.getString(c.getColumnIndexOrThrow("JingCards")),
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

    // ---------- 成就与统计（v3.1，与 PC 端对齐） ----------
    private fun parseDay(raw: String?): LocalDate? {
        val text = raw?.trim().orEmpty()
        if (text.length < 10) return null
        return runCatching { LocalDate.parse(text.substring(0, 10)) }.getOrNull()
    }

    private fun dailyActivity(): Map<LocalDate, Int> {
        val days = mutableMapOf<LocalDate, Int>()
        runCatching {
            db.rawQuery("SELECT CreatedAt FROM SyncLog", null).use { c ->
                while (c.moveToNext()) {
                    parseDay(c.getString(0))?.let { days[it] = (days[it] ?: 0) + 1 }
                }
            }
        }
        runCatching {
            db.rawQuery("SELECT DISTINCT Update_time FROM Postmark WHERE DeletedAt IS NULL OR DeletedAt=''", null).use { c ->
                while (c.moveToNext()) {
                    parseDay(c.getString(0))?.let { day -> if ((days[day] ?: 0) == 0) days[day] = 1 }
                }
            }
        }
        return days
    }

    private fun streaks(days: Set<LocalDate>): Pair<Int, Int> {
        if (days.isEmpty()) return 0 to 0
        val ordered = days.sorted()
        var longest = 1
        var run = 1
        for (i in 1 until ordered.size) {
            run = if (ordered[i].toEpochDay() - ordered[i - 1].toEpochDay() == 1L) run + 1 else 1
            if (run > longest) longest = run
        }
        val today = LocalDate.now()
        var cursor = if (today in days) today else today.minusDays(1)
        var current = 0
        while (cursor in days) {
            current++
            cursor = cursor.minusDays(1)
        }
        return current to longest
    }

    fun achievementMetrics(): AchievementMetrics {
        var offices = 0; var riDone = 0; var jingDone = 0; var completed = 0; var partial = 0
        db.rawQuery(
            "SELECT COUNT(*), " +
                "SUM(CASE WHEN COALESCE(pm.Status_ri,0)=1 THEN 1 ELSE 0 END), " +
                "SUM(CASE WHEN COALESCE(pm.Status_jing,0)=1 THEN 1 ELSE 0 END), " +
                "SUM(CASE WHEN COALESCE(pm.Status_ri,0)=1 AND COALESCE(pm.Status_jing,0) IN (1,2) THEN 1 ELSE 0 END), " +
                "SUM(CASE WHEN NOT (COALESCE(pm.Status_ri,0)=1 AND COALESCE(pm.Status_jing,0) IN (1,2)) " +
                "AND (COALESCE(pm.Status_ri,0)=1 OR COALESCE(pm.Status_jing,0)=1) THEN 1 ELSE 0 END) " +
                "FROM PostOfficeInformation p LEFT JOIN Postmark pm ON p.ID=pm.PostOfficeID AND (pm.DeletedAt IS NULL OR pm.DeletedAt='') " +
                "WHERE p.DeletedAt IS NULL OR p.DeletedAt=''", null
        ).use { c ->
            if (c.moveToFirst()) {
                offices = c.getInt(0); riDone = c.getInt(1); jingDone = c.getInt(2)
                completed = c.getInt(3); partial = c.getInt(4)
            }
        }
        var provinceLit = 0; var provinceClear = 0; var provinceMax = 0
        runCatching {
            db.rawQuery(
                "SELECT COUNT(*) AS total, " +
                    "SUM(CASE WHEN COALESCE(pm.Status_ri,0)=1 AND COALESCE(pm.Status_jing,0) IN (1,2) THEN 1 ELSE 0 END) AS done, " +
                    "SUM(CASE WHEN COALESCE(pm.Status_ri,0)=1 OR COALESCE(pm.Status_jing,0)=1 THEN 1 ELSE 0 END) AS lit " +
                    "FROM PostOfficeInformation p LEFT JOIN Postmark pm ON p.ID=pm.PostOfficeID AND (pm.DeletedAt IS NULL OR pm.DeletedAt='') " +
                    "WHERE (p.DeletedAt IS NULL OR p.DeletedAt='') AND p.Province IS NOT NULL AND p.Province!='' " +
                    "GROUP BY p.Province", null
            ).use { c ->
                while (c.moveToNext()) {
                    val total = c.getInt(0); val done = c.getInt(1); val lit = c.getInt(2)
                    if (lit > 0) provinceLit++
                    if (total > 0 && done == total) provinceClear++
                    if (lit > provinceMax) provinceMax = lit
                }
            }
        }
        fun distinctCollected(expr: String): Int {
            var n = 0
            runCatching {
                db.rawQuery(
                    "SELECT COUNT(*) FROM (SELECT DISTINCT $expr FROM PostOfficeInformation p " +
                        "JOIN Postmark pm ON p.ID=pm.PostOfficeID AND (pm.DeletedAt IS NULL OR pm.DeletedAt='') " +
                        "WHERE (p.DeletedAt IS NULL OR p.DeletedAt='') AND (COALESCE(pm.Status_ri,0)=1 OR COALESCE(pm.Status_jing,0)=1))",
                    null
                ).use { c -> if (c.moveToFirst()) n = c.getInt(0) }
            }
            return n
        }
        val counties = distinctCollected("COALESCE(p.Province,'')||'|'||COALESCE(p.City,'')||'|'||COALESCE(p.County,'')")
        val cities = distinctCollected("COALESCE(p.Province,'')||'|'||COALESCE(p.City,'')")
        var cityMax = 0
        runCatching {
            db.rawQuery(
                "SELECT COUNT(*) FROM PostOfficeInformation p " +
                    "JOIN Postmark pm ON p.ID=pm.PostOfficeID AND (pm.DeletedAt IS NULL OR pm.DeletedAt='') " +
                    "WHERE (p.DeletedAt IS NULL OR p.DeletedAt='') AND (COALESCE(pm.Status_ri,0)=1 OR COALESCE(pm.Status_jing,0)=1) " +
                    "GROUP BY COALESCE(p.Province,''), COALESCE(p.City,'')", null
            ).use { c -> while (c.moveToNext()) { val n = c.getInt(0); if (n > cityMax) cityMax = n } }
        }
        var favorites = 0; var notes = 0; var jingNotes = 0; var triple = 0
        runCatching {
            db.rawQuery("SELECT COUNT(*) FROM PostOfficeInformation WHERE (DeletedAt IS NULL OR DeletedAt='') AND COALESCE(Favorite,0)=1", null)
                .use { c -> if (c.moveToFirst()) favorites = c.getInt(0) }
            db.rawQuery(
                "SELECT COUNT(*) FROM Postmark pm JOIN PostOfficeInformation p ON p.ID=pm.PostOfficeID " +
                    "WHERE (p.DeletedAt IS NULL OR p.DeletedAt='') AND (pm.DeletedAt IS NULL OR pm.DeletedAt='') AND TRIM(COALESCE(pm.Note,''))!=''", null
            ).use { c -> if (c.moveToFirst()) notes = c.getInt(0) }
            db.rawQuery(
                "SELECT COUNT(*) FROM Postmark pm JOIN PostOfficeInformation p ON p.ID=pm.PostOfficeID " +
                    "WHERE (p.DeletedAt IS NULL OR p.DeletedAt='') AND (pm.DeletedAt IS NULL OR pm.DeletedAt='') " +
                    "AND pm.Status_jing=1 AND TRIM(COALESCE(pm.JingInformation,''))!=''", null
            ).use { c -> if (c.moveToFirst()) jingNotes = c.getInt(0) }
            db.rawQuery(
                "SELECT COUNT(DISTINCT p.ID) FROM PostOfficeInformation p " +
                    "JOIN Postmark pm ON p.ID=pm.PostOfficeID AND (pm.DeletedAt IS NULL OR pm.DeletedAt='') " +
                    "WHERE (p.DeletedAt IS NULL OR p.DeletedAt='') AND pm.Status_ri=1 AND pm.Status_jing IN (1,2) " +
                    "AND EXISTS (SELECT 1 FROM Image img WHERE img.PostOfficeID=p.ID AND (img.DeletedAt IS NULL OR img.DeletedAt=''))", null
            ).use { c -> if (c.moveToFirst()) triple = c.getInt(0) }
        }
        val images = galleryCount()
        var namedImages = 0
        runCatching {
            db.rawQuery(
                "SELECT COUNT(*) FROM Image img JOIN PostOfficeInformation p ON p.ID=img.PostOfficeID " +
                    "WHERE (p.DeletedAt IS NULL OR p.DeletedAt='') AND (img.DeletedAt IS NULL OR img.DeletedAt='') " +
                    "AND TRIM(COALESCE(img.Name,''))!=''", null
            ).use { c -> if (c.moveToFirst()) namedImages = c.getInt(0) }
        }
        val sceneNames = mutableSetOf<String>()
        var jingCards = 0
        runCatching {
            db.rawQuery(
                "SELECT pm.JingInformation, pm.JingCards FROM Postmark pm " +
                    "JOIN PostOfficeInformation p ON p.ID=pm.PostOfficeID " +
                    "WHERE (p.DeletedAt IS NULL OR p.DeletedAt='') AND (pm.DeletedAt IS NULL OR pm.DeletedAt='')", null
            ).use { c ->
                while (c.moveToNext()) {
                    val info = c.getString(0); val cards = c.getString(1)
                    sceneNames.addAll(Scenes.sceneNames(info, cards))
                    jingCards += Scenes.namedCardCount(info, cards)
                }
            }
        }

        var nightEvents = 0; var backupLogs = 0; var syncLogs = 0
        val daySet = mutableSetOf<LocalDate>()
        val years = mutableSetOf<Int>()
        runCatching {
            db.rawQuery("SELECT Category, CreatedAt FROM SyncLog", null).use { c ->
                while (c.moveToNext()) {
                    val category = c.getString(0) ?: ""
                    val ts = c.getString(1) ?: ""
                    when {
                        category == "backup" -> backupLogs++
                        category == "sync" || category == "lan" -> syncLogs++
                    }
                    parseDay(ts)?.let { daySet.add(it); years.add(it.year) }
                    runCatching {
                        val normalized = ts.replace("Z", "+00:00")
                        val moment = java.time.OffsetDateTime.parse(normalized)
                        if (moment.hour in 0..5) nightEvents++
                    }.onFailure {
                        if (ts.length >= 13) ts.substring(11, 13).toIntOrNull()?.let { h -> if (h in 0..5) nightEvents++ }
                    }
                }
            }
            db.rawQuery("SELECT DISTINCT Update_time FROM Postmark WHERE DeletedAt IS NULL OR DeletedAt=''", null).use { c ->
                while (c.moveToNext()) {
                    parseDay(c.getString(0))?.let { daySet.add(it); years.add(it.year) }
                }
            }
        }
        val (streakCurrent, streakLongest) = streaks(daySet)
        return AchievementMetrics(
            offices = offices, riDone = riDone, jingDone = jingDone, completed = completed, partial = partial,
            totalCollected = riDone + jingDone, rate = if (offices > 0) completed * 100.0 / offices else 0.0,
            provinceLit = provinceLit, provinceClear = provinceClear, provinceMaxCollected = provinceMax,
            cities = cities, counties = counties, cityMaxCollected = cityMax,
            namedImages = namedImages, jingScenes = sceneNames.size, jingCards = jingCards,
            favorites = favorites, images = images, notes = notes, jingNotes = jingNotes, triple = triple,
            activeDays = daySet.size, nightEvents = nightEvents, yearsActive = years.size,
            backupLogs = backupLogs, syncLogs = syncLogs,
            streakLongest = streakLongest, streakCurrent = streakCurrent,
        )
    }

    fun achievementSummary(): AchievementSummary = AchievementEngine.compute(achievementMetrics())

    fun statsOverview(): StatsOverview {
        val completion = completion("", "", "")
        val pm = postmarkCounts()
        val provinces = provinceProgress()
        val metrics = achievementMetrics()
        val summary = AchievementEngine.compute(metrics)
        val daily = dailyActivity()
        val today = LocalDate.now()
        val monthKeys = (11 downTo 0).map { YearMonth.from(today).minusMonths(it.toLong()) }
        val months = monthKeys.map { ym ->
            val prefix = "%04d-%02d".format(ym.year, ym.monthValue)
            val inMonth = daily.filterKeys { "%04d-%02d".format(it.year, it.monthValue) == prefix }
            MonthActivity(label = prefix.substring(2).replace("-", "/"), days = inMonth.size, events = inMonth.values.sum())
        }
        val heatmap = mutableListOf<DayActivity>()
        var cursor = today.minusDays(181)
        cursor = cursor.minusDays((cursor.dayOfWeek.value - 1).toLong())
        while (!cursor.isAfter(today)) {
            heatmap.add(DayActivity(cursor.toString(), daily[cursor] ?: 0))
            cursor = cursor.plusDays(1)
        }
        while (heatmap.size % 7 != 0) {
            heatmap.add(DayActivity(cursor.toString(), 0))
            cursor = cursor.plusDays(1)
        }
        val topCities = mutableListOf<CityRank>()
        runCatching {
            db.rawQuery(
                "SELECT p.Province, p.City, COUNT(*) AS total, " +
                    "SUM(CASE WHEN COALESCE(pm.Status_ri,0)=1 OR COALESCE(pm.Status_jing,0)=1 THEN 1 ELSE 0 END) AS collected " +
                    "FROM PostOfficeInformation p LEFT JOIN Postmark pm ON p.ID=pm.PostOfficeID AND (pm.DeletedAt IS NULL OR pm.DeletedAt='') " +
                    "WHERE p.DeletedAt IS NULL OR p.DeletedAt='' GROUP BY p.Province, p.City " +
                    "HAVING collected > 0 ORDER BY collected DESC, p.Province, p.City LIMIT 10", null
            ).use { c ->
                while (c.moveToNext()) {
                    topCities.add(CityRank(c.getString(0), c.getString(1) ?: "未知", c.getInt(3), c.getInt(2)))
                }
            }
        }
        val buckets = listOf(
            Triple("0%", 0.0, 0.0), Triple("1-25%", 0.01, 25.0), Triple("25-50%", 25.01, 50.0),
            Triple("50-75%", 50.01, 75.0), Triple("75-99%", 75.01, 99.99), Triple("100%", 100.0, 100.0),
        )
        val provinceBuckets = buckets.map { (label, low, high) ->
            ProvinceBucket(label, provinces.count { it.rate >= low && it.rate <= high })
        }
        var countiesTotal = 0; var citiesTotal = 0; var hoursKnown = 0; var scheduleKnown = 0
        runCatching {
            db.rawQuery("SELECT COUNT(*) FROM (SELECT DISTINCT COALESCE(Province,'')||'|'||COALESCE(City,'')||'|'||COALESCE(County,'') FROM PostOfficeInformation WHERE DeletedAt IS NULL OR DeletedAt='')", null)
                .use { c -> if (c.moveToFirst()) countiesTotal = c.getInt(0) }
            db.rawQuery("SELECT COUNT(*) FROM (SELECT DISTINCT COALESCE(Province,'')||'|'||COALESCE(City,'') FROM PostOfficeInformation WHERE DeletedAt IS NULL OR DeletedAt='')", null)
                .use { c -> if (c.moveToFirst()) citiesTotal = c.getInt(0) }
            db.rawQuery("SELECT COUNT(*) FROM PostOfficeInformation WHERE (DeletedAt IS NULL OR DeletedAt='') AND TRIM(COALESCE(OpenHours,''))!=''", null)
                .use { c -> if (c.moveToFirst()) hoursKnown = c.getInt(0) }
            db.rawQuery("SELECT COUNT(*) FROM PostOfficeInformation WHERE (DeletedAt IS NULL OR DeletedAt='') AND (OpenMon IS NOT NULL OR OpenSun IS NOT NULL)", null)
                .use { c -> if (c.moveToFirst()) scheduleKnown = c.getInt(0) }
        }
        val coverage = Coverage(
            provincesTotal = provinces.size, provincesLit = metrics.provinceLit, provincesCleared = metrics.provinceClear,
            citiesTotal = citiesTotal, citiesCollected = metrics.cities,
            countiesTotal = countiesTotal, countiesCollected = metrics.counties,
            hoursKnown = hoursKnown, scheduleKnown = scheduleKnown,
            offices = completion.total, notes = metrics.notes, favorites = metrics.favorites,
        )
        return StatsOverview(
            completion = completion, postmark = pm, provinces = provinces, topCities = topCities,
            provinceBuckets = provinceBuckets, months = months, heatmap = heatmap,
            streakCurrent = metrics.streakCurrent, streakLongest = metrics.streakLongest,
            activeDays = metrics.activeDays, eventsTotal = daily.values.sum(),
            achievements = summary, coverage = coverage,
        )
    }

    fun dashboard(): DashboardData {
        val counts = counts()
        val completion = completion("", "", "")
        val pm = postmarkCounts()
        val prov = provinceProgress()
        val logs = listLogs(12)
        var scheduleKnown = 0; var hoursKnown = 0
        runCatching {
            db.rawQuery("SELECT COUNT(*) FROM PostOfficeInformation WHERE (DeletedAt IS NULL OR DeletedAt='') AND (OpenMon IS NOT NULL OR OpenSun IS NOT NULL)", null)
                .use { c -> if (c.moveToFirst()) scheduleKnown = c.getInt(0) }
            db.rawQuery("SELECT COUNT(*) FROM PostOfficeInformation WHERE (DeletedAt IS NULL OR DeletedAt='') AND TRIM(COALESCE(OpenHours,''))!=''", null)
                .use { c -> if (c.moveToFirst()) hoursKnown = c.getInt(0) }
        }
        val metrics = achievementMetrics()
        val summary = AchievementEngine.compute(metrics)
        return DashboardData(
            counts, completion, pm, prov, summary.items, logs, favoriteCount(), scheduleKnown, hoursKnown,
            achievementSummary = summary, streakCurrent = metrics.streakCurrent, activeDays = metrics.activeDays,
        )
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
        "site_suffix" to "SiteSuffix", "open_hours" to "OpenHours",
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
                "jing_cards" -> if (value == null) values.putNull("JingCards") else values.put("JingCards", value)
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