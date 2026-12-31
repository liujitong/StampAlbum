package com.liujitong.stampalbum.data

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDateTime
import java.time.YearMonth
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.concurrent.CompletionService
import java.util.concurrent.ExecutorCompletionService
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.Future
import java.util.concurrent.Callable

data class UpdateJob(val province: String, val city: String = "", val county: String = "") {
    val label: String get() = listOf(province, city, county).filter { it.isNotBlank() }.joinToString(" ")
}

data class UpdateJobResult(
    val region: String, val ok: Boolean, val fetched: Int,
    val added: Int, val updated: Int, val unchanged: Int, val missing: Int, val error: String = "",
)

data class UpdateState(
    val id: String = "",
    val status: String = "idle",   // idle / running / done / stopped / interrupted
    val mode: String = "smart",
    val dryRun: Boolean = false,
    val concurrency: Int = 4,
    val totalJobs: Int = 0,
    val doneJobs: Int = 0,
    val fetched: Int = 0,
    val added: Int = 0,
    val updated: Int = 0,
    val unchanged: Int = 0,
    val missing: Int = 0,
    val failed: Int = 0,
    val startedAt: String = "",
    val finishedAt: String = "",
    val logs: List<String> = emptyList(),
    val results: List<UpdateJobResult> = emptyList(),
    val autoFill: Boolean = false,
    val autoFillReason: String = "",
) {
    val progress: Float get() = if (totalJobs <= 0) 0f else doneJobs.toFloat() / totalJobs

    fun toJson(): JSONObject = JSONObject().apply {
        put("id", id); put("status", status); put("mode", mode); put("dry_run", dryRun)
        put("auto_fill", autoFill); put("auto_fill_reason", autoFillReason)
        put("concurrency", concurrency); put("total_jobs", totalJobs); put("done_jobs", doneJobs)
        put("fetched", fetched); put("added", added); put("updated", updated)
        put("unchanged", unchanged); put("missing", missing); put("failed", failed)
        put("started_at", startedAt); put("finished_at", finishedAt)
        put("logs", JSONArray(logs.takeLast(400)))
        put("results", JSONArray().apply {
            results.forEach { r ->
                put(JSONObject().apply {
                    put("region", r.region); put("ok", r.ok); put("fetched", r.fetched)
                    put("added", r.added); put("updated", r.updated); put("unchanged", r.unchanged)
                    put("missing", r.missing); put("error", r.error)
                })
            }
        })
    }

    companion object {
        fun fromJson(o: JSONObject): UpdateState {
            val logs = mutableListOf<String>()
            o.optJSONArray("logs")?.let { arr -> for (i in 0 until arr.length()) logs.add(if (arr.isNull(i)) "" else arr.optString(i)) }
            val results = mutableListOf<UpdateJobResult>()
            o.optJSONArray("results")?.let { arr ->
                for (i in 0 until arr.length()) {
                    val r = arr.optJSONObject(i) ?: continue
                    results.add(UpdateJobResult(r.textOrEmpty("region"), r.optBoolean("ok"), r.optInt("fetched"),
                        r.optInt("added"), r.optInt("updated"), r.optInt("unchanged"), r.optInt("missing"),
                        r.textOrEmpty("error")))
                }
            }
            return UpdateState(
                id = o.textOrEmpty("id"), status = o.textOrEmpty("status").ifBlank { "idle" }, mode = o.textOrEmpty("mode").ifBlank { "smart" },
                dryRun = o.optBoolean("dry_run"), concurrency = o.optInt("concurrency", 4),
                totalJobs = o.optInt("total_jobs"), doneJobs = o.optInt("done_jobs"), fetched = o.optInt("fetched"),
                added = o.optInt("added"), updated = o.optInt("updated"), unchanged = o.optInt("unchanged"),
                missing = o.optInt("missing"), failed = o.optInt("failed"),
                startedAt = o.textOrEmpty("started_at"), finishedAt = o.textOrEmpty("finished_at"),
                logs = logs, results = results,
                autoFill = o.optBoolean("auto_fill"), autoFillReason = o.textOrEmpty("auto_fill_reason"),
            )
        }
    }
}

/**
 * 官网全量/增量更新引擎：
 *  - 线程池并发抓取多个省/市任务；写库在协调线程串行执行（单事务/任务），不产生 SQLite 竞争
 *  - 状态持续写入 AppMeta，界面轮询即可；应用重启自动标记 interrupted
 *  - 可停止、可试运行；每次任务结束写 SyncLog 与历史
 */
object UpdateManager {
    private const val META_STATE = "update_job"
    private const val META_HISTORY = "update_history"
    private const val META_LAST_SCHEDULED = "auto_update_last"
    private const val META_NATIONAL_FILL = CoveragePolicy.META_NATIONAL_FILL

    private val lock = Any()
    @Volatile private var state = UpdateState()
    @Volatile private var stopRequested = false
    @Volatile private var listener: (() -> Unit)? = null
    @Volatile private var lastAutoFillAttemptMs = 0L
    private var worker: Thread? = null

    fun state(): UpdateState = state

    fun load(context: Context, repo: Repository): UpdateState {
        synchronized(lock) {
            if (state.status == "running") return state
            val raw = repo.sqlite().let { db ->
                db.rawQuery("SELECT Value FROM AppMeta WHERE Key=?", arrayOf(META_STATE)).use { c ->
                    if (c.moveToFirst()) c.getString(0) ?: "" else ""
                }
            }
            if (raw.isNotBlank()) {
                runCatching { UpdateState.fromJson(JSONObject(raw)) }.getOrNull()?.let {
                    state = if (it.status == "running") it.copy(status = "interrupted",
                        logs = it.logs + "上次更新在后台被中断，可重新开始。") else it
                }
            }
        }
        return state
    }

    fun history(repo: Repository): List<UpdateState> {
        val raw = repo.sqlite().rawQuery("SELECT Value FROM AppMeta WHERE Key=?", arrayOf(META_HISTORY)).use { c ->
            if (c.moveToFirst()) c.getString(0) ?: "" else ""
        }
        val list = mutableListOf<UpdateState>()
        if (raw.isBlank()) return list
        runCatching {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) list.add(UpdateState.fromJson(arr.optJSONObject(i) ?: continue))
        }
        return list
    }

    fun lastScheduled(repo: Repository): String = getMeta(repo, META_LAST_SCHEDULED)

    private fun getMeta(repo: Repository, key: String): String =
        repo.sqlite().rawQuery("SELECT Value FROM AppMeta WHERE Key=?", arrayOf(key)).use { c ->
            if (c.moveToFirst()) c.getString(0) ?: "" else ""
        }

    private fun putMeta(repo: Repository, key: String, value: String) {
        repo.sqlite().execSQL(
            "INSERT OR REPLACE INTO AppMeta (Key, Value) VALUES (?, ?)", arrayOf(key, value)
        )
    }

    private fun persist(repo: Repository, current: UpdateState, appendHistory: Boolean = false) {
        putMeta(repo, META_STATE, current.toJson().toString())
        if (appendHistory) {
            val old = JSONArray(putMetaHistoryRaw(repo))
            val arr = JSONArray()
            arr.put(current.toJson())
            for (i in 0 until minOf(old.length(), 9)) arr.put(old.getJSONObject(i))
            putMeta(repo, META_HISTORY, arr.toString())
        }
    }

    private fun putMetaHistoryRaw(repo: Repository): String = getMeta(repo, META_HISTORY).ifBlank { "[]" }

    private fun publish(repo: Repository, current: UpdateState, history: Boolean = false) {
        state = current
        runCatching { persist(repo, current, history) }
        listener?.invoke()
    }

    fun start(
        context: Context, repo: Repository, jobs: List<UpdateJob>, mode: String = "smart",
        concurrency: Int = 4, dryRun: Boolean = false, onChange: (() -> Unit)? = null,
        autoFill: Boolean = false, autoFillReason: String = "",
    ): Boolean {
        synchronized(lock) {
            if (state.status == "running") return false
            if (jobs.isEmpty()) return false
            listener = onChange
            stopRequested = false
            val initialLogs = mutableListOf<String>()
            if (autoFill) {
                val detail = if (autoFillReason.isNotBlank()) "（判定：$autoFillReason）" else ""
                initialLogs.add("检测到全新数据库或省份数据不完整$detail，自动补齐全国网点（仅新增，不覆盖已有记录）")
            }
            initialLogs.add("开始更新：${jobs.size} 个任务，模式 $mode，并发 $concurrency${if (dryRun) "（试运行）" else ""}")
            val initial = UpdateState(
                id = StampDb.uuid().take(12), status = "running", mode = mode, dryRun = dryRun,
                concurrency = concurrency.coerceIn(1, 8), totalJobs = jobs.size,
                startedAt = StampDb.nowIso(), logs = initialLogs,
                autoFill = autoFill, autoFillReason = autoFillReason,
            )
            state = initial
            runCatching { persist(repo, initial) }
            val thread = Thread({ runInternal(context.applicationContext, repo, jobs, initial) }, "update-worker")
            thread.isDaemon = true
            worker = thread
            thread.start()
            return true
        }
    }

    fun stop() {
        if (state.status == "running") {
            stopRequested = true
            state = state.copy(logs = state.logs + "正在停止：等待进行中的任务收尾…")
            listener?.invoke()
        }
    }

    private fun runInternal(context: Context, repo: Repository, jobs: List<UpdateJob>, initial: UpdateState) {
        val pool: ExecutorService = Executors.newFixedThreadPool(initial.concurrency)
        val completion: CompletionService<Pair<UpdateJob, Pair<RegionFetchResult, List<String>>>> =
            ExecutorCompletionService(pool)
        var current = initial
        try {
            val futures = mutableListOf<Future<*>>()
            for (job in jobs) {
                futures.add(completion.submit(Callable {
                    val logs2 = mutableListOf<String>()
                    val result = if (stopRequested) {
                        RegionFetchResult(emptyList(), 0, 0, ok = false, error = "已停止")
                    } else {
                        OfficialApi.fetchRegionResult(
                            job.province, job.city, job.county,
                            log = { msg -> synchronized(lock) { logs2.add(msg) } },
                            shouldStop = { stopRequested },
                        )
                    }
                    job to (result to logs2)
                }))
            }
            var processed = 0
            while (processed < jobs.size) {
                val future = completion.take()
                val (job, packed) = future.get()
                val (fetch, jobLogs) = packed
                processed++
                if (stopRequested && !fetch.ok && fetch.error == "已停止") {
                    current = current.copy(doneJobs = current.doneJobs + 1, failed = current.failed + 1,
                        logs = current.logs + "[${job.label}] 已停止",
                        results = current.results + UpdateJobResult(job.label, false, 0, 0, 0, 0, 0, "已停止"))
                    publish(repo, current)
                    continue
                }
                val regionLine = "[${job.label}] 抓取 ${fetch.items.size} 条" +
                    if (fetch.ok) "" else "（失败：${fetch.error}）"
                var applyError = ""
                val stats = if (fetch.ok && fetch.items.isNotEmpty()) {
                    try {
                        OfficialApi.applyItems(repo.sqlite(), fetch.items, initial.mode, initial.dryRun,
                            job.province, job.city, job.county)
                    } catch (e: Exception) {
                        applyError = e.message ?: e.javaClass.simpleName
                        OfficialApi.ApplyStats()
                    }
                } else OfficialApi.ApplyStats()
                val ok = fetch.ok && applyError.isBlank()
                val errorText = if (!fetch.ok) fetch.error else applyError
                val result = UpdateJobResult(job.label, ok, fetch.items.size, stats.added, stats.updated,
                    stats.unchanged, stats.missing, errorText)
                val missingNote = if (stats.missing > 0) " / 疑似撤销 ${stats.missing}" else ""
                val applyNote = if (applyError.isNotBlank()) " / 写库失败：$applyError" else ""
                current = current.copy(
                    doneJobs = current.doneJobs + 1,
                    fetched = current.fetched + fetch.items.size,
                    added = current.added + stats.added,
                    updated = current.updated + stats.updated,
                    unchanged = current.unchanged + stats.unchanged,
                    missing = current.missing + stats.missing,
                    failed = current.failed + if (ok) 0 else 1,
                    logs = (current.logs + jobLogs + "$regionLine → 新增 ${stats.added} / 更新 ${stats.updated} / 未变 ${stats.unchanged}$missingNote$applyNote").takeLast(400),
                    results = current.results + result,
                )
                publish(repo, current)
            }
            val stopped = stopRequested
            var finalState = current.copy(
                status = if (stopped) "stopped" else "done",
                finishedAt = StampDb.nowIso(),
                logs = current.logs + if (stopped) "已停止。" else "全部任务完成：新增 ${current.added}，更新 ${current.updated}，疑似撤销 ${current.missing}，失败 ${current.failed}",
            )
            val fillComplete = initial.autoFill && !initial.dryRun && !stopped && finalState.failed == 0 &&
                jobs.isNotEmpty() && finalState.results.size == jobs.size &&
                finalState.results.all { it.ok && it.fetched > 0 }
            if (fillComplete) {
                val marked = runCatching { putMeta(repo, META_NATIONAL_FILL, StampDb.nowIso()) }.isSuccess
                if (marked) {
                    finalState = finalState.copy(
                        logs = (finalState.logs + "全国网点补齐完成，已记录完成标记。").takeLast(400)
                    )
                }
            }
            publish(repo, finalState, history = true)
            if (!initial.dryRun) {
                runCatching {
                    repo.addLog("update", "官网更新（${initial.mode}）：抓取 ${current.fetched} 条，新增 ${current.added}，更新 ${current.updated}，疑似撤销 ${current.missing}，失败 ${current.failed}")
                }
            }
        } catch (e: Exception) {
            val failedState = current.copy(status = "done", finishedAt = StampDb.nowIso(),
                logs = current.logs + "更新异常：${e.message ?: e.javaClass.simpleName}")
            publish(repo, failedState, history = true)
        } finally {
            pool.shutdownNow()
            synchronized(lock) { if (worker === Thread.currentThread()) worker = null }
        }
    }

    // ---------------- 月度定时计划 ----------------
    data class ScheduleStatus(
        val enabled: Boolean, val due: Boolean, val executedThisMonth: Boolean,
        val nextRun: LocalDateTime?, val nextRunText: String,
    )

    private fun clampDay(year: Int, month: Int, day: Int): Int =
        minOf(maxOf(1, day), YearMonth.of(year, month).lengthOfMonth())

    fun scheduleStatus(enabled: Boolean, day: Int, hour: Int, lastRun: String, now: LocalDateTime = LocalDateTime.now()): ScheduleStatus {
        val monthKey = now.format(DateTimeFormatter.ofPattern("yyyy-MM"))
        val thisCandidate = LocalDateTime.of(now.year, now.month, clampDay(now.year, now.month.value, day), hour.coerceIn(0, 23), 0)
        val executed = lastRun == monthKey
        val due = enabled && !executed && !now.isBefore(thisCandidate)
        val next = if (!enabled) null else if (executed || !now.isBefore(thisCandidate)) {
            val nextMonth = YearMonth.from(now).plusMonths(1)
            LocalDateTime.of(nextMonth.year, nextMonth.month, clampDay(nextMonth.year, nextMonth.monthValue, day), hour.coerceIn(0, 23), 0)
        } else thisCandidate
        val text = next?.format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm")) ?: "未启用"
        return ScheduleStatus(enabled, due, executed, next, text)
    }

    /** 全新数据库或省份数据不完整时，后台按“仅新增”自动补齐全国 31 省网点记录。 */
    fun maybeRunAutoFill(
        context: Context, repo: Repository, concurrency: Int = 4, onChange: (() -> Unit)? = null,
    ): Boolean {
        synchronized(lock) { if (state.status == "running") return false }
        val prefs = context.getSharedPreferences("stampalbum", Context.MODE_PRIVATE)
        if (!prefs.getBoolean("auto_fill_enabled", true)) return false
        val nowMs = System.currentTimeMillis()
        if (nowMs - lastAutoFillAttemptMs < 600_000L) return false
        val expected = Regions.provinces(context.applicationContext).map { it.name }
        if (expected.isEmpty()) return false
        val active = repo.provinces().toSet()
        val total = repo.countOffices("", "", "", "")
        val hasMarker = getMeta(repo, META_NATIONAL_FILL).isNotBlank()
        val (needed, reason) = CoveragePolicy.shouldAutoFill(expected, active, total, hasMarker)
        if (!needed) return false
        lastAutoFillAttemptMs = nowMs
        val jobs = expected.map { UpdateJob(it) }
        return start(
            context, repo, jobs, mode = "add", concurrency = concurrency,
            dryRun = false, onChange = onChange, autoFill = true, autoFillReason = reason,
        )
    }

    /** 应用在前台/启动时调用：如本月已到期且今天未执行，则后台启动更新。返回是否已启动。 */
    fun maybeRunScheduled(
        context: Context, repo: Repository, mode: String = "smart", concurrency: Int = 4,
        onChange: (() -> Unit)? = null, now: LocalDateTime = LocalDateTime.now(),
    ): Boolean {
        val prefs = context.getSharedPreferences("stampalbum", Context.MODE_PRIVATE)
        val enabled = prefs.getBoolean("auto_update_enabled", false)
        val day = prefs.getInt("auto_update_day", 1)
        val hour = prefs.getInt("auto_update_hour", 3)
        val status = scheduleStatus(enabled, day, hour, lastScheduled(repo), now)
        if (!status.due) return false
        val provinces = repo.provinces()
        val jobs = if (prefs.getString("auto_update_scope", "imported") == "all" || provinces.isEmpty()) {
            Regions.provinces(context).map { UpdateJob(it.name) }
        } else provinces.map { UpdateJob(it) }
        if (jobs.isEmpty()) return false
        val started = start(context, repo, jobs, mode, concurrency, false, onChange)
        if (started) {
            putMeta(repo, META_LAST_SCHEDULED, now.format(DateTimeFormatter.ofPattern("yyyy-MM")))
        }
        return started
    }
}

/** 月度定时调度（AlarmManager，无需额外依赖；到点后触发广播并安排下一次）。 */
object UpdateScheduler {
    private const val REQUEST_CODE = 4201

    private fun prefs(context: Context) = context.getSharedPreferences("stampalbum", Context.MODE_PRIVATE)

    fun scheduleNext(context: Context) {
        val p = prefs(context)
        if (!p.getBoolean("auto_update_enabled", false)) { cancel(context); return }
        val repo = Repository(StampDb(context.applicationContext))
        val status = UpdateManager.scheduleStatus(
            true, p.getInt("auto_update_day", 1), p.getInt("auto_update_hour", 3),
            UpdateManager.lastScheduled(repo),
        )
        val next = status.nextRun ?: return
        val alarm = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(context, MonthlyUpdateReceiver::class.java)
        var flags = PendingIntent.FLAG_UPDATE_CURRENT
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) flags = flags or PendingIntent.FLAG_IMMUTABLE
        val pending = PendingIntent.getBroadcast(context, REQUEST_CODE, intent, flags)
        val triggerAt = next.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
        try {
            alarm.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pending)
        } catch (_: SecurityException) {
            alarm.set(AlarmManager.RTC_WAKEUP, triggerAt, pending)
        }
    }

    fun cancel(context: Context) {
        val alarm = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(context, MonthlyUpdateReceiver::class.java)
        var flags = PendingIntent.FLAG_UPDATE_CURRENT
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) flags = flags or PendingIntent.FLAG_IMMUTABLE
        val pending = PendingIntent.getBroadcast(context, REQUEST_CODE, intent, flags)
        alarm.cancel(pending)
    }
}

class MonthlyUpdateReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context?, intent: Intent?) {
        val ctx = context?.applicationContext ?: return
        val repo = Repository(StampDb(ctx))
        val p = ctx.getSharedPreferences("stampalbum", Context.MODE_PRIVATE)
        val started = UpdateManager.maybeRunScheduled(
            ctx, repo, mode = p.getString("update_mode", "smart") ?: "smart",
            concurrency = p.getInt("update_concurrency", 4),
        )
        if (!started && UpdateManager.state().status != "running") {
            // 已执行过或暂时无法启动：仅安排下一次
        }
        UpdateScheduler.scheduleNext(ctx)
    }
}

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context?, intent: Intent?) {
        val ctx = context?.applicationContext ?: return
        if (intent?.action == Intent.ACTION_BOOT_COMPLETED) UpdateScheduler.scheduleNext(ctx)
    }
}