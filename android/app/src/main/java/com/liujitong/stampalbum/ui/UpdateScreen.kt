package com.liujitong.stampalbum.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ExpandLess
import androidx.compose.material.icons.outlined.ExpandMore
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.Regions
import com.liujitong.stampalbum.data.RegionProvince
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.UpdateJob
import com.liujitong.stampalbum.data.UpdateManager
import com.liujitong.stampalbum.data.UpdateScheduler
import com.liujitong.stampalbum.data.UpdateState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/**
 * 官网更新中心：替代旧版“粘贴文本导入”。支持按省/市勾选、并发抓取、后台运行、可停止、试运行、
 * 三种写库模式（add/smart/full，full 会把本区域未返回的存量网点标记“疑似撤销”供人工复核）、
 * 历史记录与月度自动更新计划（AlarmManager 后台唤醒）。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun UpdateScreen(repo: Repository, onBack: () -> Unit, onChanged: () -> Unit, onOpenSettingsHint: (() -> Unit)? = null) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val prefs = remember { context.getSharedPreferences("stampalbum", android.content.Context.MODE_PRIVATE) }

    var state by remember { mutableStateOf(UpdateState()) }
    var history by remember { mutableStateOf<List<UpdateState>>(emptyList()) }
    var provinces by remember { mutableStateOf<List<RegionProvince>>(emptyList()) }
    var importedProvinces by remember { mutableStateOf<Set<String>>(emptySet()) }
    var mode by remember { mutableStateOf(prefs.getString("update_mode", "smart") ?: "smart") }
    var concurrency by remember { mutableStateOf(prefs.getInt("update_concurrency", 4)) }
    var dryRun by remember { mutableStateOf(false) }
    var scheduleEnabled by remember { mutableStateOf(prefs.getBoolean("auto_update_enabled", false)) }
    var scheduleDay by remember { mutableStateOf(prefs.getInt("auto_update_day", 1)) }
    var scheduleHour by remember { mutableStateOf(prefs.getInt("auto_update_hour", 3)) }
    var scheduleScope by remember { mutableStateOf(prefs.getString("auto_update_scope", "imported") ?: "imported") }
    var error by remember { mutableStateOf("") }
    var lastScheduled by remember { mutableStateOf("") }
    val selectedProvinces = remember { mutableStateMapOf<String, Boolean>() }
    val selectedCities = remember { mutableStateMapOf<String, Boolean>() }
    val expanded = remember { mutableStateMapOf<String, Boolean>() }
    var lastStatus by remember { mutableStateOf("") }

    LaunchedEffect(Unit) {
        val loaded = withContext(Dispatchers.IO) {
            runCatching { Regions.provinces(context.applicationContext) }.getOrElse { emptyList() }
        }
        provinces = loaded
        withContext(Dispatchers.IO) {
            importedProvinces = repo.provinces().toSet()
            state = UpdateManager.load(context.applicationContext, repo)
            history = UpdateManager.history(repo)
            lastScheduled = UpdateManager.lastScheduled(repo)
        }
    }
    LaunchedEffect(Unit) {
        while (true) {
            val current = UpdateManager.state()
            if (current.status != lastStatus) {
                lastStatus = current.status
                if (current.status in setOf("done", "stopped")) {
                    history = withContext(Dispatchers.IO) { UpdateManager.history(repo) }
                    lastScheduled = withContext(Dispatchers.IO) { UpdateManager.lastScheduled(repo) }
                    if (!current.dryRun) onChanged()
                }
            }
            state = current
            delay(350)
        }
    }

    fun collectJobs(): List<UpdateJob> {
        val jobs = mutableListOf<UpdateJob>()
        provinces.forEach { p ->
            if (selectedProvinces[p.name] == true) {
                val cities = p.cities.filter { selectedCities["${p.name}|${it.name}"] == true }
                if (cities.isEmpty()) jobs.add(UpdateJob(p.name))
                else cities.forEach { jobs.add(UpdateJob(p.name, it.name)) }
            }
        }
        return jobs
    }

    fun persistSchedule() {
        prefs.edit()
            .putBoolean("auto_update_enabled", scheduleEnabled)
            .putInt("auto_update_day", scheduleDay)
            .putInt("auto_update_hour", scheduleHour)
            .putString("auto_update_scope", scheduleScope)
            .apply()
        UpdateScheduler.scheduleNext(context.applicationContext)
    }

    val running = state.status == "running"
    val status = UpdateManager.scheduleStatus(
        scheduleEnabled, scheduleDay, scheduleHour, lastScheduled
    )

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("官网更新中心", fontWeight = FontWeight.Bold)
                Text("中国邮政网点数据 · 并发抓取 · 后台运行 · 月度自动", fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        })
    }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            // 状态卡
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            when (state.status) {
                                "running" -> if (state.autoFill) "正在自动补齐全国网点…" else "正在更新…"
                                "done" -> when {
                                    state.autoFill && state.failed > 0 -> "全国网点补齐结束（有失败，将自动重试）"
                                    state.autoFill -> "全国网点补齐完成"
                                    else -> "上次更新完成"
                                }
                                "stopped" -> if (state.autoFill) "自动补齐已停止" else "上次更新已停止"
                                "interrupted" -> "上次更新被中断"
                                else -> "尚未运行"
                            },
                            fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f),
                        )
                        if (state.id.isNotBlank()) Text("任务 ${state.id}", fontSize = 11.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (running || state.totalJobs > 0) {
                        LinearProgressIndicator(progress = { state.progress.coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth())
                        Text("任务 ${state.doneJobs}/${state.totalJobs} · 抓取 ${state.fetched} · 新增 ${state.added} · 更新 ${state.updated} · 未变 ${state.unchanged} · 疑似撤销 ${state.missing} · 失败 ${state.failed}",
                            fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (state.startedAt.isNotBlank()) {
                        Text("开始：${state.startedAt.take(19).replace("T", " ")}" +
                            if (state.finishedAt.isNotBlank()) " · 结束：${state.finishedAt.take(19).replace("T", " ")}" else "",
                            fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (state.autoFill && state.autoFillReason.isNotBlank()) {
                        Text("自动补齐：${state.autoFillReason}（仅补充缺失网点，不覆盖已有记录）",
                            fontSize = 11.sp, color = MaterialTheme.colorScheme.primary)
                    }
                }
            }

            // 更新选项
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("更新选项", fontWeight = FontWeight.SemiBold)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("smart" to "智能", "add" to "仅新增", "full" to "全量核对").forEach { (key, label) ->
                            FilterChip(selected = mode == key, onClick = {
                                mode = key
                                prefs.edit().putString("update_mode", key).apply()
                            }, label = { Text(label) }, enabled = !running)
                        }
                    }
                    Text(
                        when (mode) {
                            "add" -> "仅补充官网新增的网点，不修改本地已有资料。"
                            "full" -> "新增 + 更新变化字段，并把本区域本次未返回的存量网点标记“（疑似撤销）”，不删除，便于人工复核。"
                            else -> "新增 + 仅更新发生变化的字段（推荐）。"
                        },
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("并发数 $concurrency", fontSize = 13.sp, modifier = Modifier.weight(1f))
                        Slider(
                            value = concurrency.toFloat(), onValueChange = {
                                concurrency = it.toInt().coerceIn(1, 8)
                                prefs.edit().putInt("update_concurrency", concurrency).apply()
                            }, valueRange = 1f..8f, steps = 6, enabled = !running,
                            modifier = Modifier.weight(2f),
                        )
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("试运行（只演练不写库）", fontSize = 13.sp)
                            Text("完整抓取与比对并给出统计，但不修改数据库", fontSize = 11.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Switch(checked = dryRun, onCheckedChange = { dryRun = it }, enabled = !running)
                    }
                }
            }

            // 区域选择
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("选择更新范围（按省 / 按市）", fontWeight = FontWeight.SemiBold)
                    Text("勾选省份 = 整省一个任务；展开省份可只勾选部分城市。已选 ${collectJobs().size} 个任务",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        OutlinedButton(onClick = {
                            selectedCities.clear()
                            provinces.forEach { selectedProvinces[it.name] = false }
                            importedProvinces.forEach { selectedProvinces[it] = true }
                        }, enabled = !running) { Text("已导入省份", fontSize = 12.sp) }
                        OutlinedButton(onClick = {
                            selectedCities.clear()
                            provinces.forEach { selectedProvinces[it.name] = true }
                        }, enabled = !running) { Text("全国", fontSize = 12.sp) }
                        OutlinedButton(onClick = {
                            selectedProvinces.clear(); selectedCities.clear()
                        }, enabled = !running) { Text("清空", fontSize = 12.sp) }
                    }
                    if (provinces.isEmpty()) {
                        Text("正在加载内置行政区划数据…", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else {
                        Box(Modifier.fillMaxWidth().heightIn(max = 340.dp)) {
                            LazyColumn(Modifier.fillMaxWidth()) {
                                items(provinces, key = { it.name }) { p ->
                                    val checked = selectedProvinces[p.name] == true
                                    val isOpen = expanded[p.name] == true
                                    Column {
                                        Row(Modifier.fillMaxWidth().clickable { expanded[p.name] = !isOpen },
                                            verticalAlignment = Alignment.CenterVertically) {
                                            Checkbox(checked = checked, enabled = !running, onCheckedChange = { value ->
                                                selectedProvinces[p.name] = value
                                                if (!value) {
                                                    p.cities.forEach { selectedCities.remove("${p.name}|${it.name}") }
                                                }
                                            })
                                            Text(p.name, fontSize = 14.sp, modifier = Modifier.weight(1f))
                                            if (p.name in importedProvinces) {
                                                Text("已导入", fontSize = 10.sp, color = MaterialTheme.colorScheme.primary,
                                                    modifier = Modifier.padding(end = 6.dp))
                                            }
                                            Icon(if (isOpen) Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore, null)
                                        }
                                        if (isOpen) {
                                            p.cities.forEach { c ->
                                                val key = "${p.name}|${c.name}"
                                                Row(Modifier.fillMaxWidth().padding(start = 28.dp)
                                                    .clickable(enabled = !running) {
                                                        selectedCities[key] = selectedCities[key] != true
                                                        if (selectedCities[key] == true) selectedProvinces[p.name] = true
                                                    },
                                                    verticalAlignment = Alignment.CenterVertically) {
                                                    Checkbox(checked = selectedCities[key] == true, enabled = !running,
                                                        onCheckedChange = { value ->
                                                            selectedCities[key] = value
                                                            if (value) selectedProvinces[p.name] = true
                                                        })
                                                    Text(c.name, fontSize = 13.sp,
                                                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // 开始 / 停止
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                Button(
                    onClick = {
                        val jobs = collectJobs()
                        if (jobs.isEmpty()) { error = "请先勾选至少一个省份或城市"; return@Button }
                        error = ""
                        UpdateManager.start(
                            context.applicationContext, repo, jobs, mode, concurrency, dryRun,
                            onChange = null,
                        )
                    },
                    enabled = !running, modifier = Modifier.weight(1f),
                ) { Text(if (running) "更新中…" else "开始后台更新") }
                OutlinedButton(onClick = { UpdateManager.stop() }, enabled = running) { Text("停止") }
                if (running) CircularProgressIndicator(Modifier.width(20.dp).height(20.dp), strokeWidth = 2.dp)
            }
            if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
            if (dryRun) Text("试运行已开启：本次任务不会写入数据库。", fontSize = 11.sp, color = MaterialTheme.colorScheme.tertiary)

            // 本次结果
            if (state.results.isNotEmpty()) {
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("本次结果", fontWeight = FontWeight.SemiBold)
                        state.results.takeLast(30).forEach { r ->
                            Row(verticalAlignment = Alignment.Top) {
                                Text(if (r.ok) "✓" else "✕", color = if (r.ok) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
                                    fontSize = 12.sp, modifier = Modifier.padding(end = 6.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(r.region, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                                    Text(
                                        if (r.ok) "抓取 ${r.fetched} · 新增 ${r.added} · 更新 ${r.updated} · 未变 ${r.unchanged}" +
                                            if (r.missing > 0) " · 疑似撤销 ${r.missing}" else ""
                                        else "失败：${r.error}",
                                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // 日志
            if (state.logs.isNotEmpty()) {
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text("运行日志", fontWeight = FontWeight.SemiBold)
                        Text(state.logs.takeLast(60).joinToString("\n"), fontSize = 11.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant, lineHeight = 16.sp)
                    }
                }
            }

            // 月度计划
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("每月自动更新", fontWeight = FontWeight.SemiBold)
                            Text("后台定时唤醒并静默更新；若到点时应用正在运行，也会在下次打开时补跑。",
                                fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Switch(checked = scheduleEnabled, onCheckedChange = {
                            scheduleEnabled = it; persistSchedule()
                        })
                    }
                    if (scheduleEnabled) {
                        Text("执行日：每月 $scheduleDay 日", fontSize = 13.sp)
                        Slider(value = scheduleDay.toFloat(), onValueChange = { scheduleDay = it.toInt().coerceIn(1, 28) },
                            onValueChangeFinished = { persistSchedule() }, valueRange = 1f..28f, steps = 26)
                        Text("执行时间：${"%02d".format(scheduleHour)}:00", fontSize = 13.sp)
                        Slider(value = scheduleHour.toFloat(), onValueChange = { scheduleHour = it.toInt().coerceIn(0, 23) },
                            onValueChangeFinished = { persistSchedule() }, valueRange = 0f..23f, steps = 22)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            FilterChip(selected = scheduleScope == "imported", onClick = {
                                scheduleScope = "imported"; persistSchedule()
                            }, label = { Text("只更新已导入省份") })
                            FilterChip(selected = scheduleScope == "all", onClick = {
                                scheduleScope = "all"; persistSchedule()
                            }, label = { Text("全国 31 省") })
                        }
                        Text("下次执行：${status.nextRunText}", fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
                    }
                }
            }

            // 历史
            if (history.isNotEmpty()) {
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("更新历史", fontWeight = FontWeight.SemiBold)
                        history.take(10).forEach { h ->
                            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                Text("${h.startedAt.take(19).replace("T", " ")} · ${h.mode}${if (h.dryRun) "（试运行）" else ""} · ${if (h.status == "done") "完成" else h.status}",
                                    fontSize = 12.sp, fontWeight = FontWeight.Medium)
                                Text("任务 ${h.doneJobs}/${h.totalJobs} · 抓取 ${h.fetched} · 新增 ${h.added} · 更新 ${h.updated} · 疑似撤销 ${h.missing} · 失败 ${h.failed}",
                                    fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                }
            }
            Text("数据来源：中国邮政官网网点查询接口。请合理设置并发，避免对官网造成压力；更新失败不会影响本地数据。",
                fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(16.dp))
        }
    }
}