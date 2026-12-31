package com.liujitong.stampalbum.data

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import java.security.MessageDigest
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.UUID

class StampDb(val context: Context) : SQLiteOpenHelper(context, DB_NAME, null, VERSION) {

    companion object {
        const val DB_NAME = "Post.db"
        // v5：清理港澳台旧库残留（软删除墓碑），与 PC v3.2.5 对齐
        // v6：无损清理旧版同步/官网接口因 org.json 特性误写入的 "null" 字面量
        const val VERSION = 6
        private val ISO = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'")
            .withZone(ZoneOffset.UTC)

        fun nowIso(): String = ISO.format(Instant.now())
        fun uuid(): String = UUID.randomUUID().toString().replace("-", "")
        fun sha256(bytes: ByteArray): String {
            val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
            return digest.joinToString("") { "%02x".format(it) }
        }
        /** 跨设备确定性 UID：官网同一网点在 PC/安卓独立补齐后得到相同 UID，避免同步合并出重复记录。 */
        fun stableUid(kind: String, vararg parts: String): String {
            val raw = "stampalbum:" + kind + ":v1|" + parts.joinToString("|") { it.trim() }
            return sha256(raw.toByteArray(Charsets.UTF_8)).take(32)
        }
        fun stableOfficeUid(province: String, city: String, county: String, sitename: String): String =
            stableUid("office", province, city, county, sitename)
        fun stablePostmarkUid(officeUid: String): String = stableUid("postmark", officeUid)

        fun legacyToIso(value: String?, fallback: String): String {
            if (value.isNullOrBlank()) return fallback
            if (value.contains("T")) return if (value.endsWith("Z")) value else value + "Z"
            return value.take(10) + "T00:00:00.000Z"
        }
    }

    override fun onConfigure(db: SQLiteDatabase) {
        db.setForeignKeyConstraintsEnabled(true)
        db.enableWriteAheadLogging()
    }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS "PostOfficeInformation" (
                "ID" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                "Province" TEXT, "City" TEXT, "County" TEXT, "Sitename" TEXT,
                "ZipCode" TEXT, "Jinrong" TEXT, "Address" TEXT, "Phone" TEXT,
                "Time" text, "SiteSuffix" TEXT, "Update_time" DATE NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS "Postmark" (
                "PostOfficeID" INTEGER NOT NULL,
                "Status_ri" integer NOT NULL DEFAULT 0,
                "Note" TEXT,
                "Status_jing" integer NOT NULL DEFAULT 0,
                "JingInformation" TEXT,
                "Update_time" DATE NOT NULL,
                PRIMARY KEY ("PostOfficeID"),
                FOREIGN KEY ("PostOfficeID") REFERENCES "PostOfficeInformation" ("ID")
                    ON DELETE CASCADE ON UPDATE CASCADE
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS "Image" (
                "ID" INTEGER PRIMARY KEY AUTOINCREMENT,
                "PostOfficeID" INTEGER,
                "img" blob,
                FOREIGN KEY ("PostOfficeID") REFERENCES "PostOfficeInformation" ("ID")
                    ON DELETE SET NULL ON UPDATE CASCADE
            )
            """.trimIndent()
        )
        db.execSQL("""CREATE TABLE IF NOT EXISTS "AppMeta" ("Key" TEXT NOT NULL PRIMARY KEY, "Value" TEXT)""")
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS "SyncLog" (
                "ID" INTEGER PRIMARY KEY AUTOINCREMENT,
                "Category" TEXT,
                "Summary" TEXT,
                "CreatedAt" TEXT
            )
            """.trimIndent()
        )
        ensureColumns(db)
        ensureIndexes(db)
        seedMeta(db)
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        onCreate(db)
    }

    fun ensureReady() {
        writableDatabase
    }

    private fun ensureColumns(db: SQLiteDatabase) {
        db.execSQL(
            """CREATE TABLE IF NOT EXISTS "SyncLog" ("ID" INTEGER PRIMARY KEY AUTOINCREMENT,
               "Category" TEXT, "Summary" TEXT, "CreatedAt" TEXT)"""
        )
        fun columns(table: String): Set<String> {
            val result = mutableSetOf<String>()
            db.rawQuery("PRAGMA table_info(\"$table\")", null).use { c ->
                while (c.moveToNext()) result.add(c.getString(1))
            }
            return result
        }
        fun add(table: String, column: String, ddl: String) {
            if (column !in columns(table)) db.execSQL("ALTER TABLE \"$table\" ADD COLUMN \"$column\" $ddl")
        }
        // 旧版 SyncLog 为 (Ts, Kind, Summary, Device)，新版为 (Category, Summary, CreatedAt)。
        // 直接建索引会报 no such column: CreatedAt，且旧表 Ts/Kind NOT NULL 会卡住新日志写入，需无损重建。
        val logCols = columns("SyncLog")
        val logIsNew = "Category" in logCols && "CreatedAt" in logCols && "Ts" !in logCols && "Kind" !in logCols
        if (!logIsNew) {
            val catExpr = if ("Category" in logCols) "Category" else if ("Kind" in logCols) "Kind" else "NULL"
            val atExpr = if ("CreatedAt" in logCols) "CreatedAt" else if ("Ts" in logCols) "Ts" else "NULL"
            val sumExpr = if ("Summary" in logCols) "Summary" else "NULL"
            db.execSQL("DROP TABLE IF EXISTS SyncLog_migrate_old")
            db.execSQL("ALTER TABLE SyncLog RENAME TO SyncLog_migrate_old")
            db.execSQL(
                """CREATE TABLE "SyncLog" (
                    "ID" INTEGER PRIMARY KEY AUTOINCREMENT,
                    "Category" TEXT,
                    "Summary" TEXT,
                    "CreatedAt" TEXT
                )"""
            )
            db.execSQL(
                "INSERT INTO SyncLog (ID, Category, Summary, CreatedAt) " +
                    "SELECT ID, $catExpr, $sumExpr, $atExpr FROM SyncLog_migrate_old"
            )
            db.execSQL("DROP TABLE SyncLog_migrate_old")
        }
        add("PostOfficeInformation", "UID", "TEXT")
        add("PostOfficeInformation", "UpdatedAt", "TEXT")
        add("PostOfficeInformation", "DeletedAt", "TEXT")
        add("PostOfficeInformation", "Favorite", "INTEGER NOT NULL DEFAULT 0")
        // v3.2：周一至周日营业标记 + 官方营业时间（旧库历史扩展列原样保留，不再读写）
        Schedule.DAY_COLUMNS.forEach { add("PostOfficeInformation", it, "INTEGER") }
        add("PostOfficeInformation", "OpenHours", "TEXT")
        add("Postmark", "UID", "TEXT")
        add("Postmark", "PostOfficeUID", "TEXT")
        add("Postmark", "UpdatedAt", "TEXT")
        add("Postmark", "DeletedAt", "TEXT")
        add("Postmark", "JingCards", "TEXT")
        add("Image", "UID", "TEXT")
        add("Image", "PostOfficeUID", "TEXT")
        add("Image", "SHA256", "TEXT")
        add("Image", "UpdatedAt", "TEXT")
        add("Image", "DeletedAt", "TEXT")
        add("Image", "Name", "TEXT")
    }

    private fun ensureIndexes(db: SQLiteDatabase) {
        val statements = listOf(
            "CREATE INDEX IF NOT EXISTS idx_poi_province ON PostOfficeInformation(Province)",
            "CREATE INDEX IF NOT EXISTS idx_poi_city ON PostOfficeInformation(City)",
            "CREATE INDEX IF NOT EXISTS idx_poi_county ON PostOfficeInformation(County)",
            "CREATE INDEX IF NOT EXISTS idx_poi_sitename ON PostOfficeInformation(Sitename)",
            "CREATE INDEX IF NOT EXISTS idx_pm_office ON Postmark(PostOfficeID)",
            "CREATE INDEX IF NOT EXISTS idx_pm_office_uid ON Postmark(PostOfficeUID)",
            "CREATE INDEX IF NOT EXISTS idx_img_office ON Image(PostOfficeID)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_poi_uid ON PostOfficeInformation(UID)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_uid ON Postmark(UID)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_img_uid ON Image(UID)",
            "CREATE INDEX IF NOT EXISTS idx_img_office_sha ON Image(PostOfficeUID, SHA256)",
            "CREATE INDEX IF NOT EXISTS idx_poi_favorite ON PostOfficeInformation(Favorite)",
            "CREATE INDEX IF NOT EXISTS idx_log_created ON SyncLog(CreatedAt)",
        )
        statements.forEach {
            try {
                db.execSQL(it)
            } catch (_: Exception) {
                db.execSQL(it.replace("UNIQUE INDEX", "INDEX"))
            }
        }
    }

    private fun seedMeta(db: SQLiteDatabase) {
        val now = nowIso()
        val values = ContentValues()
        if (getMeta(db, "device_id").isBlank()) {
            values.put("Key", "device_id"); values.put("Value", uuid())
            db.insertWithOnConflict("AppMeta", null, values, SQLiteDatabase.CONFLICT_REPLACE)
        }
        if (getMeta(db, "device_name").isBlank()) {
            values.clear()
            values.put("Key", "device_name"); values.put("Value", android.os.Build.MODEL ?: "Android")
            db.insertWithOnConflict("AppMeta", null, values, SQLiteDatabase.CONFLICT_REPLACE)
        }
        values.clear()
        values.put("Key", "schema_version"); values.put("Value", VERSION.toString())
        db.insertWithOnConflict("AppMeta", null, values, SQLiteDatabase.CONFLICT_REPLACE)
        db.execSQL("PRAGMA user_version = $VERSION")
        cleanupNullLiterals(db)
        // 补齐旧库字段（如果用户直接放入了旧版 Post.db）
        fillMissing(db, now)
    }

    private fun cleanupNullLiterals(db: SQLiteDatabase) {
        // Android 的 org.json 在 JSON null 上调用 optString 会得到字符串 "null"；旧版同步把网点后缀、
        // 地址、电话、跑戳备注、图片名称等写成了字面量 "null"。只清理整格恰为 null（忽略大小写和空白）的字段，
        // 不触碰任何真实内容，也不改动 UpdatedAt，避免制造无意义的同步差异。
        val targets = listOf(
            "PostOfficeInformation" to listOf("ZipCode", "Jinrong", "Address", "Phone", "Time", "SiteSuffix", "OpenHours", "DeletedAt"),
            "Postmark" to listOf("Note", "JingInformation", "JingCards", "DeletedAt"),
            "Image" to listOf("Name", "DeletedAt"),
        )
        for ((table, columns) in targets) {
            for (column in columns) {
                try {
                    db.execSQL("UPDATE \"$table\" SET \"$column\"=NULL WHERE lower(trim(\"$column\"))='null'")
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun fillMissing(db: SQLiteDatabase, now: String) {
        val officeUids = mutableMapOf<Long, String>()
        db.rawQuery("SELECT ID, Update_time, UID, UpdatedAt FROM PostOfficeInformation", null).use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(0)
                val uid = c.getString(2) ?: uuid()
                val updated = c.getString(3) ?: legacyToIso(c.getString(1), now)
                officeUids[id] = uid
                db.execSQL(
                    "UPDATE PostOfficeInformation SET UID=?, UpdatedAt=? WHERE ID=?",
                    arrayOf(uid, updated, id)
                )
            }
        }
        db.rawQuery(
            "SELECT pm.PostOfficeID, pm.Update_time, pm.UID, pm.PostOfficeUID, pm.UpdatedAt " +
                "FROM Postmark pm", null
        ).use { c ->
            while (c.moveToNext()) {
                val officeId = c.getLong(0)
                val officeUid = officeUids[officeId] ?: c.getString(3)
                val uid = c.getString(2) ?: uuid()
                val updated = c.getString(4) ?: legacyToIso(c.getString(1), now)
                db.execSQL(
                    "UPDATE Postmark SET UID=?, PostOfficeUID=?, UpdatedAt=? WHERE PostOfficeID=?",
                    arrayOf(uid, officeUid, updated, officeId)
                )
            }
        }
        // 不能直接 SELECT img：Android CursorWindow 单行约 2MB，大图会抛 SQLiteBlobTooBigException
        // 先只读元数据与长度，缺失 SHA256 的老图再按 512KB 分块计算摘要。
        val imageRows = mutableListOf<ImageBackfillRow>()
        db.rawQuery(
            "SELECT i.ID, i.UID, i.PostOfficeUID, i.SHA256, i.UpdatedAt, i.PostOfficeID, length(i.img) " +
                "FROM Image i", null
        ).use { c ->
            while (c.moveToNext()) {
                imageRows.add(
                    ImageBackfillRow(
                        id = c.getLong(0),
                        uid = c.getString(1),
                        officeUid = c.getString(2),
                        sha = c.getString(3),
                        updated = c.getString(4),
                        officeId = c.getLong(5),
                        blobLength = if (c.isNull(6)) 0L else c.getLong(6)
                    )
                )
            }
        }
        imageRows.forEach { row ->
            val uid = row.uid ?: uuid()
            val officeUid = row.officeUid ?: officeUids[row.officeId]
            val sha = row.sha?.takeIf { it.isNotBlank() }
                ?: if (row.blobLength > 0L) blobSha256(db, row.id, row.blobLength) else null
            val updated = row.updated ?: now
            db.execSQL(
                "UPDATE Image SET UID=?, PostOfficeUID=?, SHA256=?, UpdatedAt=? WHERE ID=?",
                arrayOf(uid, officeUid, sha, updated, row.id)
            )
        }
        backfillSchedules(db, now)
        purgeExcludedProvinces(db, now)
    }

    private data class ImageBackfillRow(
        val id: Long,
        val uid: String?,
        val officeUid: String?,
        val sha: String?,
        val updated: String?,
        val officeId: Long,
        val blobLength: Long
    )

    /** 分块读取 img 计算 SHA-256，避免单行 BLOB 超过 CursorWindow 限制导致闪退。 */
    private fun blobSha256(db: SQLiteDatabase, id: Long, length: Long): String? {
        val digest = MessageDigest.getInstance("SHA-256")
        val chunkSize = 512 * 1024
        var offset = 1L
        while (offset <= length) {
            val size = minOf(chunkSize.toLong(), length - offset + 1).toInt()
            var ok = false
            db.rawQuery(
                "SELECT substr(img, ?, ?) FROM Image WHERE ID=?",
                arrayOf(offset.toString(), size.toString(), id.toString())
            ).use { c ->
                if (c.moveToFirst()) {
                    val part = c.getBlob(0)
                    if (part != null) {
                        digest.update(part)
                        ok = true
                    }
                }
            }
            if (!ok) return null
            offset += size
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    /** 港澳台不属于中国邮政网点范围：旧库残留软删除（保留同步墓碑）并清空戳图大字段。 */
    private fun purgeExcludedProvinces(db: SQLiteDatabase, now: String) {
        val ids = mutableListOf<Long>()
        db.rawQuery(
            "SELECT ID, Province FROM PostOfficeInformation WHERE DeletedAt IS NULL OR DeletedAt=''", null
        ).use { c ->
            while (c.moveToNext()) {
                if (Regions.isExcludedProvince(c.getString(1))) ids.add(c.getLong(0))
            }
        }
        for (id in ids) {
            db.execSQL(
                "UPDATE PostOfficeInformation SET DeletedAt=?, UpdatedAt=? WHERE ID=? AND (DeletedAt IS NULL OR DeletedAt='')",
                arrayOf(now, now, id)
            )
            db.execSQL(
                "UPDATE Postmark SET DeletedAt=?, UpdatedAt=? WHERE PostOfficeID=? AND (DeletedAt IS NULL OR DeletedAt='')",
                arrayOf(now, now, id)
            )
            db.execSQL(
                "UPDATE Image SET DeletedAt=?, UpdatedAt=?, img=NULL WHERE PostOfficeID=? AND (DeletedAt IS NULL OR DeletedAt='')",
                arrayOf(now, now, id)
            )
        }
    }

    /** 旧库把营业日程写在 Time 文本中（如“周一营业；周六不营业”），升级时自动回填 7 天标记或营业时间，保留原文。 */
    private fun backfillSchedules(db: SQLiteDatabase, now: String) {
        val flagsExpr = Schedule.DAY_COLUMNS.joinToString(", ") { "\"$it\"" }
        val updates = mutableListOf<Triple<Long, List<Int?>?, String>>()
        db.rawQuery("SELECT ID, Time, OpenHours, $flagsExpr FROM PostOfficeInformation", null).use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(0)
                val time = c.getString(1)
                val hours = c.getString(2)?.trim().orEmpty()
                val flags = (0 until 7).map { i -> if (c.isNull(3 + i)) null else c.getInt(3 + i) }
                if (!Schedule.flagsKnown(flags)) {
                    val parsed = Schedule.parseFlagsFromText(time)
                    if (Schedule.flagsKnown(parsed)) {
                        updates.add(Triple(id, parsed, hours))
                    } else if (hours.isBlank() && !time.isNullOrBlank() && time.trim() != "未知") {
                        updates.add(Triple(id, null, time.trim()))
                    }
                }
            }
        }
        updates.forEach { (id, flags, hours) ->
            if (flags != null) {
                val args = mutableListOf<Any?>()
                Schedule.DAY_COLUMNS.forEachIndexed { index, _ -> args.add(flags[index]) }
                args.add(hours); args.add(now); args.add(id)
                db.execSQL(
                    "UPDATE PostOfficeInformation SET " +
                        Schedule.DAY_COLUMNS.joinToString(", ") { "\"$it\"=?" } +
                        ", OpenHours=?, UpdatedAt=? WHERE ID=?",
                    args.toTypedArray()
                )
            } else {
                db.execSQL(
                    "UPDATE PostOfficeInformation SET OpenHours=?, UpdatedAt=? WHERE ID=?",
                    arrayOf(hours, now, id)
                )
            }
        }
    }

    fun getMeta(db: SQLiteDatabase, key: String): String {
        db.rawQuery("SELECT Value FROM AppMeta WHERE Key=?", arrayOf(key)).use { c ->
            return if (c.moveToFirst()) c.getString(0) ?: "" else ""
        }
    }

    fun deviceId(): String = getMeta(readableDatabase, "device_id")
    fun deviceName(): String = getMeta(readableDatabase, "device_name")
}
