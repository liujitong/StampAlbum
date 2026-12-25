package com.liujitong.stampalbum.ui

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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Star
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.CloudSync
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.StarBorder
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.Office
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.Schedule
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.max

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun OfficesScreen(
    repo: Repository,
    version: Int,
    onOpen: (Long) -> Unit,
    onChanged: () -> Unit,
    onOpenUpdate: () -> Unit = {},
) {
    val scope = rememberCoroutineScope()
    var searchInput by rememberSaveable { mutableStateOf("") }
    var search by rememberSaveable { mutableStateOf("") }
    var province by rememberSaveable { mutableStateOf("") }
    var city by rememberSaveable { mutableStateOf("") }
    var county by rememberSaveable { mutableStateOf("") }
    var statusFilter by rememberSaveable { mutableStateOf("") }
    var favoriteOnly by rememberSaveable { mutableStateOf(false) }
    var sort by rememberSaveable { mutableStateOf("region") }
    var page by rememberSaveable { mutableIntStateOf(0) }
    var pageSize by rememberSaveable { mutableIntStateOf(20) }
    var total by remember { mutableIntStateOf(0) }
    var rows by remember { mutableStateOf<List<Office>>(emptyList()) }
    var provinces by remember { mutableStateOf<List<String>>(emptyList()) }
    var cities by remember { mutableStateOf<List<String>>(emptyList()) }
    var counties by remember { mutableStateOf<List<String>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var showAdd by remember { mutableStateOf(false) }

    LaunchedEffect(searchInput) {
        delay(220)
        search = searchInput
        page = 0
    }

    LaunchedEffect(province) {
        val loaded = withContext(Dispatchers.IO) { repo.cities(province) }
        cities = loaded
        if (city.isNotBlank() && city !in loaded) city = ""
        if (loaded.isEmpty() && province.isNotBlank()) cities = withContext(Dispatchers.IO) { repo.cities("") }
    }
    LaunchedEffect(province, city) {
        counties = withContext(Dispatchers.IO) { repo.counties(province, city) }
        if (county.isNotBlank() && county !in counties) county = ""
        if (counties.isEmpty() && (province.isNotBlank() || city.isNotBlank())) {
            counties = withContext(Dispatchers.IO) { repo.counties("", "") }
        }
    }

    LaunchedEffect(version, search, province, city, county, statusFilter, favoriteOnly, sort, page, pageSize) {
        loading = true
        val result = withContext(Dispatchers.IO) {
            val list = repo.offices(search, province, city, county, pageSize, page * pageSize,
                statusFilter, favoriteOnly, sort)
            Triple(list, repo.countOffices(search, province, city, county, statusFilter, favoriteOnly), repo.provinces())
        }
        rows = result.first
        total = result.second
        provinces = result.third
        val pages = max(1, (total + pageSize - 1) / pageSize)
        if (page >= pages) page = pages - 1
        loading = false
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text("网点管理", fontWeight = FontWeight.Bold)
                        Text("共 $total 个网点", fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                },
                actions = {
                    IconButton(onClick = onOpenUpdate) {
                        Icon(Icons.Outlined.CloudSync, contentDescription = "官网更新中心")
                    }
                    IconButton(onClick = { showAdd = true }) {
                        Icon(Icons.Outlined.Add, contentDescription = "新增网点")
                    }
                },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            Column(Modifier.padding(horizontal = 14.dp, vertical = 6.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = searchInput,
                    onValueChange = { searchInput = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    placeholder = { Text("搜索名称 / 地址 / 邮编 / 电话 / 区县") },
                    leadingIcon = { Icon(Icons.Outlined.Search, contentDescription = null) },
                )
                Row(
                    Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FilterDropdown("省", province, provinces, {
                        province = it; city = ""; county = ""; page = 0
                    }, Modifier.width(104.dp))
                    FilterDropdown("市", city, cities, {
                        city = it; county = ""; page = 0
                    }, Modifier.width(104.dp))
                    FilterDropdown("区/县", county, counties, {
                        county = it; page = 0
                    }, Modifier.width(104.dp))
                }
                Row(
                    Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    listOf("" to "全部", "done" to "已完成", "partial" to "部分", "todo" to "未集",
                        "ri_done" to "日戳已集", "jing_done" to "景戳已集").forEach { (key, label) ->
                        FilterChip(selected = statusFilter == key, onClick = {
                            statusFilter = key; page = 0
                        }, label = { Text(label, fontSize = 12.sp) })
                    }
                    FilterChip(selected = favoriteOnly, onClick = {
                        favoriteOnly = !favoriteOnly; page = 0
                    }, label = { Text("★ 收藏", fontSize = 12.sp) })
                    FilterChip(selected = sort != "region", onClick = {
                        sort = when (sort) {
                            "region" -> "name"
                            "name" -> "updated"
                            else -> "region"
                        }
                        page = 0
                    }, label = {
                        Text("排序：" + when (sort) {
                            "name" -> "名称"
                            "updated" -> "最近更新"
                            else -> "地区"
                        }, fontSize = 12.sp)
                    })
                }
            }
            if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (rows.isEmpty() && !loading) {
                EmptyHint("暂无符合条件的网点。\n可点击右上角云图标打开「官网更新中心」，按省/市并发抓取官网数据；电脑端也可通过同步包或局域网直传。")
            } else {
                LazyColumn(
                    Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(rows, key = { it.id }) { office ->
                        OfficeCard(office, onClick = { onOpen(office.id) }, onFavorite = {
                            scope.launch {
                                withContext(Dispatchers.IO) { repo.setFavorite(office.id) }
                                onChanged()
                            }
                        })
                    }
                    item { Spacer(Modifier.height(6.dp)) }
                }
            }
            PageBar(
                page = page,
                totalPages = max(1, (total + pageSize - 1) / pageSize),
                total = total,
                pageSize = pageSize,
                onPrev = { if (page > 0) page-- },
                onNext = { if ((page + 1) * pageSize < total) page++ },
                onPageSize = { pageSize = it; page = 0 },
            )
        }
    }

    if (showAdd) {
        AddOfficeDialog(
            onDismiss = { showAdd = false },
            onConfirm = { p, c, co, name ->
                scope.launch {
                    withContext(Dispatchers.IO) { repo.addOffice(p, c, co, name) }
                    showAdd = false
                    onChanged()
                }
            },
        )
    }
}

@Composable
private fun OfficeCard(office: Office, onClick: () -> Unit, onFavorite: () -> Unit) {
    Card(
        onClick = onClick,
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Row(Modifier.fillMaxWidth().padding(14.dp), verticalAlignment = Alignment.Top) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (office.favorite) {
                        Icon(Icons.Filled.Star, contentDescription = null,
                            tint = MaterialTheme.colorScheme.tertiary, modifier = Modifier.width(16.dp).height(16.dp))
                        Spacer(Modifier.width(4.dp))
                    }
                    Text(
                        office.sitename ?: "未命名网点",
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 16.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                Text(
                    office.region.ifBlank { "未填写行政区划" },
                    fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                val extra = listOfNotNull(
                    office.zipcode?.takeIf { it.isNotBlank() }?.let { "邮编 $it" },
                    office.jinrong?.takeIf { it.isNotBlank() }?.let { "金融 $it" },
                ).joinToString(" · ")
                if (extra.isNotBlank()) Text(extra, fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                val addressText = office.address ?: ""
                if (addressText.isNotBlank()) {
                    Text(addressText, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                WeekScheduleBar(office.openDays, Modifier.padding(top = 3.dp), boxHeight = 24)
                val hours = Schedule.normalizeHours(office.openHours)
                val scheduleText = if (Schedule.flagsKnown(office.openDays) || hours.isNotBlank()) {
                    Schedule.summarize(office.openDays, hours)
                } else office.time.orEmpty()
                if (scheduleText.isNotBlank() && scheduleText != "未知") {
                    Text(scheduleText, fontSize = 11.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Column(horizontalAlignment = Alignment.End) {
                IconButton(onClick = onFavorite) {
                    Icon(
                        if (office.favorite) Icons.Filled.Star else Icons.Outlined.StarBorder,
                        contentDescription = if (office.favorite) "取消收藏" else "收藏",
                        tint = if (office.favorite) MaterialTheme.colorScheme.tertiary
                        else MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                StatusChip(office.statusRi, office.statusJing)
            }
        }
    }
}