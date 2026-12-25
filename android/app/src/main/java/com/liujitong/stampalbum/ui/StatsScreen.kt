package com.liujitong.stampalbum.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.CompletionData
import com.liujitong.stampalbum.data.CompletionRow
import com.liujitong.stampalbum.data.JingRow
import com.liujitong.stampalbum.data.PostmarkCounts
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.RiRow
import com.liujitong.stampalbum.data.StatsOverview
import com.liujitong.stampalbum.data.TodoRow
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.time.LocalDate

private val tabTitles = listOf("完成度明细", "日戳", "景戳", "未集列表")

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun StatsScreen(repo: Repository, version: Int) {
    var province by rememberSaveable { mutableStateOf("") }
    var city by rememberSaveable { mutableStateOf("") }
    var county by rememberSaveable { mutableStateOf("") }
    var provinces by remember { mutableStateOf<List<String>>(emptyList()) }
    var cities by remember { mutableStateOf<List<String>>(emptyList()) }
    var counties by remember { mutableStateOf<List<String>>(emptyList()) }
    var overview by remember { mutableStateOf<StatsOverview?>(null) }
    var data by remember { mutableStateOf(CompletionData(emptyList(), 0, 0, 0, 0, 0.0)) }
    var counts by remember { mutableStateOf(PostmarkCounts(0, 0, 0, 0, 0)) }
    var riRows by remember { mutableStateOf<List<RiRow>>(emptyList()) }
    var jingRows by remember { mutableStateOf<List<JingRow>>(emptyList()) }
    var todoRows by remember { mutableStateOf<List<TodoRow>>(emptyList()) }
    var todoFilter by rememberSaveable { mutableIntStateOf(0) }
    var tab by rememberSaveable { mutableIntStateOf(0) }
    var loading by remember { mutableStateOf(false) }

    LaunchedEffect(province) {
        val loaded = withContext(Dispatchers.IO) { repo.cities(province) }
        cities = loaded; if (city.isNotBlank() && city !in loaded) city = ""
        provinces = withContext(Dispatchers.IO) { repo.provinces() }
    }
    LaunchedEffect(province, city) {
        counties = withContext(Dispatchers.IO) { repo.counties(province, city) }
        if (county.isNotBlank() && county !in counties) county = ""
    }
    LaunchedEffect(version) {
        overview = withContext(Dispatchers.IO) { runCatching { repo.statsOverview() }.getOrNull() }
    }
    LaunchedEffect(version, province, city, county, todoFilter) {
        loading = true
        val result = withContext(Dispatchers.IO) {
            val completion = repo.completion(province, city, county)
            val pm = repo.postmarkCounts()
            val ri = repo.riRows()
            val jing = repo.jingRows()
            val todo = repo.todoRows(todoFilter)
            listOf(completion, pm, ri, jing, todo)
        }
        data = result[0] as CompletionData
        counts = result[1] as PostmarkCounts
        riRows = result[2] as List<RiRow>
        jingRows = result[3] as List<JingRow>
        todoRows = result[4] as List<TodoRow>
        loading = false
    }

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("统计中心", fontWeight = FontWeight.SemiBold)
                Text("完成率 ${"%.1f".format(data.rate)}% · 共 ${data.total} 个网点",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        })
    }) { padding ->
        LazyColumn(Modifier.fillMaxSize().padding(padding)) {
            item {
                Column(Modifier.padding(horizontal = 14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(
                        Modifier.horizontalScroll(rememberScrollState()).padding(vertical = 6.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        FilterDropdown("省", province, provinces, { province = it; city = ""; county = "" }, Modifier.width(126.dp))
                        FilterDropdown("市", city, cities, { city = it; county = "" }, Modifier.width(126.dp))
                        FilterDropdown("区/县", county, counties, { county = it }, Modifier.width(126.dp))
                    }
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        StatCard("总数", data.total.toString(), MaterialTheme.colorScheme.onSurfaceVariant, Modifier.weight(1f))
                        StatCard("已完成", data.completed.toString(), Color(0xFF2E9D63), Modifier.weight(1f))
                        StatCard("部分", data.partial.toString(), Color(0xFFC98A00), Modifier.weight(1f))
                    }
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        StatCard("未完成", data.notCompleted.toString(), Color(0xFFC94A4A), Modifier.weight(1f))
                        StatCard("完成率", "%.1f%%".format(data.rate), Color(0xFF2F6BFF), Modifier.weight(1f))
                        Spacer(Modifier.weight(1f))
                    }
                }
            }
            val o = overview
            if (o != null) {
                item {
                    Column(Modifier.padding(horizontal = 14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        // 完成构成环形图
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("集戳完成度构成", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                                val c = o.completion
                                val total = c.total.coerceAtLeast(1)
                                val green = Color(0xFF2E9D63); val amber = Color(0xFFC98A00)
                                val muted = MaterialTheme.colorScheme.outlineVariant
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Box(contentAlignment = Alignment.Center) {
                                        val track = MaterialTheme.colorScheme.surfaceVariant
                                        Canvas(Modifier.size(132.dp)) {
                                            val stroke = 18.dp.toPx()
                                            val inset = stroke / 2
                                            val arcSize = Size(size.width - stroke, size.height - stroke)
                                            val topLeft = Offset(inset, inset)
                                            var start = -90f
                                            listOf(
                                                c.completed to green,
                                                c.partial to amber,
                                                c.notCompleted to muted,
                                            ).forEach { (value, color) ->
                                                val sweep = 360f * value / total
                                                if (sweep > 0f) {
                                                    drawArc(color, start, sweep, false, topLeft, arcSize,
                                                        style = Stroke(width = stroke, cap = StrokeCap.Butt))
                                                    start += sweep
                                                }
                                            }
                                        }
                                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                            Text("${c.total}", fontSize = 22.sp, fontWeight = FontWeight.Bold)
                                            Text("网点总数", fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                        }
                                    }
                                    Spacer(Modifier.width(14.dp))
                                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                        LegendRow("已完成（日戳+景戳）", c.completed, total, green)
                                        LegendRow("部分完成", c.partial, total, amber)
                                        LegendRow("尚未开始", c.notCompleted, total, muted)
                                        Text("完成率 %.1f%%".format(c.rate), fontSize = 12.sp,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    }
                                }
                            }
                        }

                        // 活跃热力图
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Text("活跃打卡热力", fontWeight = FontWeight.Bold, fontSize = 15.sp, modifier = Modifier.weight(1f))
                                    Text("连续 ${o.streakCurrent} 天", fontSize = 12.sp, fontWeight = FontWeight.SemiBold,
                                        color = MaterialTheme.colorScheme.primary)
                                }
                                Text("最长连续 ${o.streakLongest} 天 · 累计活跃 ${o.activeDays} 天 · 操作 ${o.eventsTotal} 次",
                                    fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                ActivityHeatmap(o)
                            }
                        }

                        // 月度活跃柱状图
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("近 12 个月活跃趋势（活跃天数）", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                                MonthBars(o)
                            }
                        }

                        // 省份完成率排行
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("省份完成率排行 TOP 8", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                                if (o.provinces.isEmpty()) Text("暂无数据", fontSize = 12.sp,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                                o.provinces.take(8).forEach { p ->
                                    BarRow(p.province, p.rate.toFloat() / 100f,
                                        "${"%.1f".format(p.rate)}% · ${p.completed}/${p.total}",
                                        MaterialTheme.colorScheme.primary)
                                }
                            }
                        }

                        // 城市排行
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("城市收集排行 TOP 8（有戳网点数）", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                                if (o.topCities.isEmpty()) Text("暂无数据", fontSize = 12.sp,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                                val maxCity = o.topCities.maxOfOrNull { it.collected }?.coerceAtLeast(1) ?: 1
                                o.topCities.take(8).forEach { c ->
                                    val label = if (c.province.isNullOrBlank()) c.city else "${c.province}·${c.city}"
                                    BarRow(label, c.collected.toFloat() / maxCity, "${c.collected}/${c.total} 网点",
                                        Color(0xFF2F6BFF), labelWidth = 112.dp)
                                }
                            }
                        }

                        // 覆盖与成就
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("覆盖与成就", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                                val cov = o.coverage
                                val s = o.achievements
                                CoverRow("点亮省份", "${cov.provincesLit} / ${cov.provincesTotal} · 通关 ${cov.provincesCleared}")
                                CoverRow("到访城市", "${cov.citiesCollected} / ${cov.citiesTotal}")
                                CoverRow("到访区县", "${cov.countiesCollected} / ${cov.countiesTotal}")
                                CoverRow("营业日程", "${cov.scheduleKnown} / ${cov.offices}")
                                CoverRow("营业时间", "${cov.hoursKnown} / ${cov.offices}")
                                CoverRow("想去清单", cov.favorites.toString())
                                CoverRow("手写备注", cov.notes.toString())
                                Spacer(Modifier.height(2.dp))
                                val lv = s.level
                                Text("Lv.${lv.level} ${lv.title} · ${s.points} / ${s.maxPoints} 积分",
                                    fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                                LinearProgressIndicator(
                                    progress = { lv.progress },
                                    modifier = Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(50)),
                                )
                                Text("成就 ${s.unlocked} / ${s.total} · 下一等级「${lv.nextTitle}」还差 ${maxOf(0, lv.nextPoints - s.points)} 积分",
                                    fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                }
            }
            if (loading) item { LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 8.dp)) }
            item {
                TabRow(selectedTabIndex = tab) {
                    tabTitles.forEachIndexed { index, title ->
                        Tab(selected = tab == index, onClick = { tab = index }, text = { Text(title, fontSize = 12.sp) })
                    }
                }
            }
            if (tab == 0) {
                items(data.rows, key = { it.id }) { row -> CompletionItem(row) }
            } else if (tab == 1) {
                item {
                    Text("已集 ${counts.riDone} · 未集 ${counts.riTodo}", fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp))
                }
                items(riRows, key = { "ri${it.id}" }) { row ->
                    Box(Modifier.padding(horizontal = 14.dp)) { SimpleRow(row.province, row.city, row.county, row.sitename) }
                }
            } else if (tab == 2) {
                item {
                    Text("已集 ${counts.jingDone} · 未集 ${counts.jingTodo} · 本局无景戳 ${counts.jingNone}",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp))
                }
                items(jingRows, key = { "jing${it.id}" }) { row ->
                    Box(Modifier.padding(horizontal = 14.dp)) {
                        SimpleRow(row.province, row.city, row.county, row.sitename, row.jingInfo)
                    }
                }
            } else {
                item {
                    Row(Modifier.padding(horizontal = 14.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text("筛选：", fontSize = 12.sp)
                        FilterDropdown("未集类型", when (todoFilter) {
                            1 -> "仅未集日戳"; 2 -> "仅未集景戳"; 3 -> "日戳景戳都未集"; else -> "全部"
                        }, listOf("仅未集日戳", "仅未集景戳", "日戳景戳都未集"), {
                            todoFilter = when (it) {
                                "仅未集日戳" -> 1; "仅未集景戳" -> 2; "日戳景戳都未集" -> 3; else -> 0
                            }
                        }, Modifier.width(180.dp))
                    }
                    val riTodo = todoRows.count { it.riText == "未集" }
                    val jingTodo = todoRows.count { it.jingText == "未集" }
                    Text("共 ${todoRows.size} 条 · 未集日戳 $riTodo · 未集景戳 $jingTodo",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp))
                }
                items(todoRows, key = { "todo${it.id}" }) { row ->
                    Box(Modifier.padding(horizontal = 14.dp)) { TodoItem(row) }
                }
            }
            item { Spacer(Modifier.height(20.dp)) }
        }
    }
}

@Composable
private fun LegendRow(label: String, value: Int, total: Int, color: Color) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(10.dp).clip(RoundedCornerShape(3.dp)).background(color))
        Spacer(Modifier.width(6.dp))
        Text(label, fontSize = 12.sp, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text("$value · %.1f%%".format(value * 100.0 / total), fontSize = 11.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun BarRow(label: String, fraction: Float, text: String, color: Color, labelWidth: androidx.compose.ui.unit.Dp = 88.dp) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, fontSize = 12.sp, modifier = Modifier.width(labelWidth), maxLines = 1, overflow = TextOverflow.Ellipsis)
        Box(
            Modifier.weight(1f).height(10.dp).clip(RoundedCornerShape(50))
                .background(MaterialTheme.colorScheme.surfaceVariant)
        ) {
            Box(
                Modifier.fillMaxWidth(fraction.coerceIn(0.02f, 1f)).height(10.dp)
                    .clip(RoundedCornerShape(50)).background(color)
            )
        }
        Spacer(Modifier.width(8.dp))
        Text(text, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun CoverRow(label: String, value: String) {
    Row {
        Text(label, fontSize = 12.sp, modifier = Modifier.weight(1f))
        Text(value, fontSize = 12.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun ActivityHeatmap(o: StatsOverview) {
    val days = o.heatmap
    if (days.isEmpty()) return
    val empty = MaterialTheme.colorScheme.surfaceVariant
    val base = MaterialTheme.colorScheme.primary
    val maxCount = (days.maxOfOrNull { it.count } ?: 0).coerceAtLeast(1)
    val firstDate = runCatching { LocalDate.parse(days.first().date) }.getOrNull() ?: return
    val weeks = (days.size + 6) / 7
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Canvas(Modifier.fillMaxWidth().height(112.dp)) {
            val gap = 3.dp.toPx()
            val cell = ((size.width - 8.dp.toPx() - (weeks - 1) * gap) / weeks).coerceIn(5.dp.toPx(), 14.dp.toPx())
            val gridWidth = weeks * cell + (weeks - 1) * gap
            val offsetX = ((size.width - gridWidth) / 2f).coerceAtLeast(0f)
            days.forEachIndexed { index, entry ->
                val col = index / 7
                val row = index % 7
                val x = offsetX + col * (cell + gap)
                val y = row * (cell + gap)
                val color = if (entry.count <= 0) empty else base.copy(alpha = (0.28f + 0.72f * entry.count / maxCount).coerceIn(0.28f, 1f))
                drawRoundRect(color, Offset(x, y), Size(cell, cell), CornerRadius(cell * 0.25f))
            }
        }
        Row(Modifier.fillMaxWidth()) {
            Text(days.first().date.take(7) + " · 每格一天", fontSize = 10.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
            Text(days.last().date.take(7) + " · 颜色越深越活跃", fontSize = 10.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun MonthBars(o: StatsOverview) {
    val months = o.months
    if (months.isEmpty()) return
    val maxDays = months.maxOf { it.days }.coerceAtLeast(1)
    val barColor = MaterialTheme.colorScheme.primary
    val emptyColor = MaterialTheme.colorScheme.surfaceVariant
    Row(Modifier.fillMaxWidth().height(150.dp), verticalAlignment = Alignment.Bottom) {
        months.forEachIndexed { idx, m ->
            Column(
                Modifier.weight(1f).fillMaxSize(),
                verticalArrangement = Arrangement.Bottom,
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(if (m.days > 0) m.days.toString() else "", fontSize = 9.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(2.dp))
                val fraction = if (m.days > 0) (m.days.toFloat() / maxDays).coerceAtLeast(0.06f) else 0.02f
                Box(
                    Modifier.fillMaxWidth(0.55f).height((96f * fraction).dp.coerceAtLeast(3.dp))
                        .clip(RoundedCornerShape(topStart = 4.dp, topEnd = 4.dp))
                        .background(if (m.days > 0) barColor else emptyColor)
                )
                Spacer(Modifier.height(4.dp))
                Text(if (idx % 2 == 0 || idx == months.lastIndex) m.label else "", fontSize = 9.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
            }
        }
    }
}

@Composable
private fun CompletionItem(row: CompletionRow) {
    val style = statusStyle(row.statusRi, row.statusJing)
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 3.dp)
            .background(style.container, MaterialTheme.shapes.small)
            .padding(horizontal = 10.dp, vertical = 8.dp),
    ) {
        Column(Modifier.weight(1f)) {
            Text(row.sitename ?: "-", fontWeight = FontWeight.Medium, fontSize = 14.sp)
            Text(listOfNotNull(row.province, row.city, row.county).joinToString(" "),
                fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Text(style.text, color = style.content, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun SimpleRow(province: String?, city: String?, county: String?, sitename: String?, extra: String? = null) {
    Column(Modifier.fillMaxWidth().padding(vertical = 7.dp)) {
        Text(sitename ?: "-", fontWeight = FontWeight.Medium, fontSize = 14.sp)
        Text(listOfNotNull(province, city, county).joinToString(" ") + (extra?.takeIf { it.isNotBlank() }?.let { " · $it" } ?: ""),
            fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun TodoItem(row: TodoRow) {
    Column(Modifier.fillMaxWidth().padding(vertical = 7.dp)) {
        Row {
            Text(row.sitename ?: "-", fontWeight = FontWeight.Medium, fontSize = 14.sp, modifier = Modifier.weight(1f))
            Text("日戳 ${row.riText} · 景戳 ${row.jingText}", fontSize = 11.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Text(listOfNotNull(row.province, row.city, row.county).joinToString(" "),
            fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}