package com.liujitong.stampalbum.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.CompletionData
import com.liujitong.stampalbum.data.CompletionRow
import com.liujitong.stampalbum.data.JingRow
import com.liujitong.stampalbum.data.PostmarkCounts
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.RiRow
import com.liujitong.stampalbum.data.TodoRow
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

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
                Text("统计", fontWeight = FontWeight.SemiBold)
                Text("完成率 ${"%.1f".format(data.rate)}% · 共 ${data.total} 个网点",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        })
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            Row(
                Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 14.dp, vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                FilterDropdown("省", province, provinces, { province = it; city = ""; county = "" }, Modifier.width(126.dp))
                FilterDropdown("市", city, cities, { city = it; county = "" }, Modifier.width(126.dp))
                FilterDropdown("区/县", county, counties, { county = it }, Modifier.width(126.dp))
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatCard("总数", data.total.toString(), MaterialTheme.colorScheme.onSurfaceVariant, Modifier.weight(1f))
                StatCard("已完成", data.completed.toString(), Color(0xFF2E9D63), Modifier.weight(1f))
                StatCard("部分", data.partial.toString(), Color(0xFFC98A00), Modifier.weight(1f))
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatCard("未完成", data.notCompleted.toString(), Color(0xFFC94A4A), Modifier.weight(1f))
                StatCard("完成率", "%.1f%%".format(data.rate), Color(0xFF2F6BFF), Modifier.weight(1f))
                Spacer(Modifier.weight(1f))
            }
            TabRow(selectedTabIndex = tab) {
                tabTitles.forEachIndexed { index, title ->
                    Tab(selected = tab == index, onClick = { tab = index }, text = { Text(title, fontSize = 12.sp) })
                }
            }
            if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (tab == 0) {
                LazyColumn(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp)) {
                    items(data.rows, key = { it.id }) { row -> CompletionItem(row) }
                    item { Spacer(Modifier.height(8.dp)) }
                }
            } else if (tab == 1) {
                LazyColumn(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp)) {
                    item { Text("已集 ${counts.riDone} · 未集 ${counts.riTodo}", fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(vertical = 6.dp)) }
                    items(riRows, key = { "ri${it.id}" }) { row -> SimpleRow(row.province, row.city, row.county, row.sitename) }
                }
            } else if (tab == 2) {
                LazyColumn(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp)) {
                    item { Text("已集 ${counts.jingDone} · 未集 ${counts.jingTodo} · 本局无景戳 ${counts.jingNone}",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 6.dp)) }
                    items(jingRows, key = { "jing${it.id}" }) { row ->
                        SimpleRow(row.province, row.city, row.county, row.sitename, row.jingInfo)
                    }
                }
            } else {
                Column(Modifier.weight(1f)) {
                    Row(Modifier.padding(horizontal = 14.dp, vertical = 4.dp), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                        Text("筛选：", fontSize = 12.sp)
                        FilterDropdown("未集类型", when (todoFilter) {
                            1 -> "仅未集日戳"; 2 -> "仅未集景戳"; 3 -> "日戳景戳都未集"; else -> "全部"
                        }, listOf("仅未集日戳", "仅未集景戳", "日戳景戳都未集"), {
                            todoFilter = when (it) {
                                "仅未集日戳" -> 1; "仅未集景戳" -> 2; "日戳景戳都未集" -> 3; else -> 0
                            }
                        }, Modifier.width(180.dp))
                    }
                    LazyColumn(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp)) {
                        item {
                            val riTodo = todoRows.count { it.riText == "未集" }
                            val jingTodo = todoRows.count { it.jingText == "未集" }
                            Text("共 ${todoRows.size} 条 · 未集日戳 $riTodo · 未集景戳 $jingTodo",
                                fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(vertical = 6.dp))
                        }
                        items(todoRows, key = { "todo${it.id}" }) { row ->
                            TodoItem(row)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun CompletionItem(row: CompletionRow) {
    val style = statusStyle(row.statusRi, row.statusJing)
    Row(
        Modifier.fillMaxWidth().padding(vertical = 3.dp)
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
