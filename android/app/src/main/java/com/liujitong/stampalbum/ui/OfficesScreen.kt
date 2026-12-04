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
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.CloudDownload
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.Office
import com.liujitong.stampalbum.data.Repository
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
) {
    var searchInput by rememberSaveable { mutableStateOf("") }
    var search by rememberSaveable { mutableStateOf("") }
    var province by rememberSaveable { mutableStateOf("") }
    var city by rememberSaveable { mutableStateOf("") }
    var county by rememberSaveable { mutableStateOf("") }
    var page by rememberSaveable { mutableIntStateOf(0) }
    var pageSize by rememberSaveable { mutableIntStateOf(20) }
    var total by remember { mutableIntStateOf(0) }
    var rows by remember { mutableStateOf<List<Office>>(emptyList()) }
    var provinces by remember { mutableStateOf<List<String>>(emptyList()) }
    var cities by remember { mutableStateOf<List<String>>(emptyList()) }
    var counties by remember { mutableStateOf<List<String>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var showAdd by remember { mutableStateOf(false) }
    var showWebImport by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(searchInput) {
        delay(220)
        search = searchInput
        page = 0
    }

    LaunchedEffect(province) {
        val loaded = withContext(Dispatchers.IO) { repo.cities(province) }
        cities = loaded
        if (city.isNotBlank() && city !in loaded) city = ""
    }
    LaunchedEffect(province, city) {
        counties = withContext(Dispatchers.IO) { repo.counties(province, city) }
        if (county.isNotBlank() && county !in counties) county = ""
    }

    LaunchedEffect(version, search, province, city, county, page, pageSize) {
        loading = true
        val result = withContext(Dispatchers.IO) {
            val list = repo.offices(search, province, city, county, pageSize, page * pageSize)
            Triple(list, repo.countOffices(search, province, city, county), repo.provinces())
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
                        Text("网点管理", fontWeight = FontWeight.SemiBold)
                        Text("共 $total 个网点", fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                },
                actions = {
                    IconButton(onClick = { showWebImport = true }) {
                        Icon(Icons.Outlined.CloudDownload, contentDescription = "官网导入")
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
                    placeholder = { Text("搜索网点名称") },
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
            }
            if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (rows.isEmpty() && !loading) {
                EmptyHint("暂无网点。请先从 PC 端导出同步包，再在“数据同步”中导入。")
            } else {
                LazyColumn(
                    Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(rows, key = { it.id }) { office ->
                        OfficeCard(office) { onOpen(office.id) }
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
    if (showWebImport) {
        WebImportDialog(
            repo = repo,
            onDismiss = { showWebImport = false },
            onDone = { showWebImport = false; onChanged() },
        )
    }
}

@Composable
private fun OfficeCard(office: Office, onClick: () -> Unit) {
    Card(
        onClick = onClick,
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Row(Modifier.fillMaxWidth().padding(14.dp), verticalAlignment = Alignment.Top) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(
                    office.sitename ?: "未命名网点",
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 16.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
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
                if (!office.address.isNullOrBlank()) {
                    Text(office.address, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            StatusChip(office.statusRi, office.statusJing)
        }
    }
}