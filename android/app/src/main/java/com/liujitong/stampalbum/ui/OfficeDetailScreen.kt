package com.liujitong.stampalbum.ui

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.filled.Star
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.AddAPhoto
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.PhotoLibrary
import androidx.compose.material.icons.outlined.StarBorder
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import com.liujitong.stampalbum.data.ImageRecord
import com.liujitong.stampalbum.data.OfficialApi
import com.liujitong.stampalbum.data.Office
import com.liujitong.stampalbum.data.Postmark
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.SceneEntry
import com.liujitong.stampalbum.data.Scenes
import com.liujitong.stampalbum.data.Schedule
import com.liujitong.stampalbum.data.StampCaption
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun OfficeDetailScreen(repo: Repository, officeId: Long, onBack: () -> Unit, onChanged: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    var office by remember { mutableStateOf<Office?>(null) }
    var postmark by remember { mutableStateOf<Postmark?>(null) }
    var images by remember { mutableStateOf<List<ImageRecord>>(emptyList()) }
    var reloadKey by remember { mutableIntStateOf(0) }
    var downloading by remember { mutableStateOf(false) }
    var showDeleteOffice by remember { mutableStateOf(false) }
    var deleteImageId by remember { mutableStateOf<Long?>(null) }
    var renameImageId by remember { mutableStateOf<Long?>(null) }
    var renameText by remember { mutableStateOf("") }
    var viewer by remember { mutableStateOf<Pair<ByteArray, StampCaption>?>(null) }
    var diffs by remember { mutableStateOf<List<FieldDiff>?>(null) }
    var askSuspect by remember { mutableStateOf(false) }
    var officialValues by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var officialDays by remember { mutableStateOf(Schedule.emptyFlags()) }
    var officialHours by remember { mutableStateOf("") }

    var province by remember { mutableStateOf("") }
    var city by remember { mutableStateOf("") }
    var county by remember { mutableStateOf("") }
    var sitename by remember { mutableStateOf("") }
    var suffix by remember { mutableStateOf("") }
    var zipcode by remember { mutableStateOf("") }
    var address by remember { mutableStateOf("") }
    var jinrong by remember { mutableStateOf("否") }
    var phone by remember { mutableStateOf("") }
    var openDays by remember { mutableStateOf(Schedule.emptyFlags()) }
    var openHours by remember { mutableStateOf("") }
    var statusRi by remember { mutableIntStateOf(0) }
    var statusJing by remember { mutableIntStateOf(0) }
    var note by remember { mutableStateOf("") }
    var sceneRows by remember { mutableStateOf<List<SceneEntry>>(emptyList()) }
    var sceneLoadedOfficeId by remember { mutableStateOf(-1L) }
    var pickerIndex by remember { mutableStateOf<Int?>(null) }

    fun applyOffice(value: Office) {
        province = value.province.orEmpty(); city = value.city.orEmpty(); county = value.county.orEmpty()
        sitename = value.sitename.orEmpty(); suffix = value.suffix.orEmpty(); zipcode = value.zipcode.orEmpty()
        address = value.address.orEmpty(); jinrong = value.jinrong.orEmpty().ifBlank { "否" }
        phone = value.phone.orEmpty()
        openDays = value.openDays
        openHours = value.openHours.orEmpty()
    }

    LaunchedEffect(officeId, reloadKey) {
        val loaded = withContext(Dispatchers.IO) {
            val o = repo.office(officeId)
            val pm = repo.postmark(officeId)
            val imgs = repo.images(officeId)
            Triple(o, pm, imgs)
        }
        office = loaded.first
        postmark = loaded.second
        images = loaded.third
        loaded.first?.let { applyOffice(it) }
        loaded.second?.let {
            statusRi = it.statusRi; statusJing = it.statusJing
            note = it.note.orEmpty()
            if (sceneLoadedOfficeId != officeId) {
                val loadedEntries = Scenes.loadEntries(it.jingInfo, it.jingCards)
                sceneRows = if (Scenes.isStructured(it.jingCards)) loadedEntries
                else Scenes.resolveLegacyImages(loadedEntries, loaded.third)
                sceneLoadedOfficeId = officeId
            }
        }
        if (loaded.second == null && sceneLoadedOfficeId != officeId) {
            sceneRows = emptyList()
            sceneLoadedOfficeId = officeId
        }
    }

    fun saveInfo(extra: (() -> Unit)? = null) {
        scope.launch {
            val hours = Schedule.normalizeHours(openHours)
            val summary = Schedule.summarize(openDays, hours)
            withContext(Dispatchers.IO) {
                repo.saveOffice(officeId, province.trim(), city.trim(), county.trim(), sitename.trim(),
                    suffix.trim(), zipcode.trim(), address.trim(), jinrong, phone.trim(), summary, openDays, hours)
            }
            extra?.invoke()
            reloadKey++
            onChanged()
            snackbar.showSnackbar("邮局信息已保存")
        }
    }

    fun readUri(uri: Uri): ByteArray? = context.contentResolver.openInputStream(uri)?.use { it.readBytes() }

    val pickImages = rememberLauncherForActivityResult(ActivityResultContracts.GetMultipleContents()) { uris ->
        if (uris.isNotEmpty()) scope.launch {
            withContext(Dispatchers.IO) {
                uris.forEach { uri -> readUri(uri)?.let { repo.addImage(officeId, it) } }
            }
            reloadKey++
            onChanged()
            snackbar.showSnackbar("已添加 ${uris.size} 张图片")
        }
    }
    var cameraFile by remember { mutableStateOf<File?>(null) }
    val takePicture = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        if (ok) {
            cameraFile?.takeIf { it.exists() }?.readBytes()?.let { bytes ->
                scope.launch {
                    withContext(Dispatchers.IO) { repo.addImage(officeId, bytes) }
                    reloadKey++
                    onChanged()
                    snackbar.showSnackbar("已添加照片")
                }
            }
        }
    }
    fun capture() {
        val file = File(context.cacheDir, "camera_${System.currentTimeMillis()}.jpg")
        cameraFile = file
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
        takePicture.launch(uri)
    }

    val jingEditable = statusJing != 2
    fun updateSceneRow(index: Int, updated: SceneEntry) {
        if (index in sceneRows.indices) {
            val next = sceneRows.toMutableList()
            next[index] = updated
            sceneRows = next
        }
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            TopAppBar(
                title = { Text(sitename.ifBlank { "网点详情" }, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Outlined.ArrowBack, contentDescription = "返回")
                    }
                },
                actions = {
                    IconButton(onClick = {
                        scope.launch {
                            withContext(Dispatchers.IO) { repo.setFavorite(officeId) }
                            reloadKey++
                            onChanged()
                        }
                    }) {
                        Icon(
                            if (office?.favorite == true) Icons.Filled.Star else Icons.Outlined.StarBorder,
                            contentDescription = "收藏",
                            tint = if (office?.favorite == true) MaterialTheme.colorScheme.tertiary
                            else MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    IconButton(onClick = { showDeleteOffice = true }) {
                        Icon(Icons.Outlined.Delete, contentDescription = "删除", tint = MaterialTheme.colorScheme.error)
                    }
                },
            )
        },
    ) { padding ->
        if (office == null) {
            Box(Modifier.fillMaxSize().padding(padding), contentAlignment = Alignment.Center) {
                CircularProgressIndicator()
            }
            return@Scaffold
        }
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState())
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(office?.region.orEmpty().ifBlank { "未填写行政区划" }, fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Text("更新于 ${office?.updateTime ?: "-"}", fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        StatusChip(statusRi, statusJing)
                    }
                    WeekScheduleBar(
                        openDays = openDays,
                        onDayClick = { index ->
                            val next = openDays.toMutableList()
                            next[index] = when (next[index]) {
                                1 -> 0
                                0 -> null
                                else -> 1
                            }
                            openDays = next
                        },
                    )
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        ScheduleLegend()
                        Spacer(Modifier.width(8.dp))
                        Text(
                            Schedule.summarize(openDays, openHours),
                            fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.End,
                            maxLines = 2,
                            modifier = Modifier.weight(1f),
                        )
                    }
                    Text("点按色块切换：营业 → 休息 → 未知", fontSize = 11.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("邮局基本信息", fontWeight = FontWeight.SemiBold)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(province, { province = it }, label = { Text("省") }, singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(city, { city = it }, label = { Text("市") }, singleLine = true, modifier = Modifier.weight(1f))
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(county, { county = it }, label = { Text("县/区") }, singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(zipcode, { zipcode = it }, label = { Text("邮编") }, singleLine = true, modifier = Modifier.weight(1f))
                    }
                    OutlinedTextField(sitename, { sitename = it }, label = { Text("网点名称") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(suffix, { suffix = it }, label = { Text("名称后缀") }, singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(jinrong, { jinrong = it }, label = { Text("金融业务") }, singleLine = true, modifier = Modifier.weight(1f))
                    }
                    OutlinedTextField(address, { address = it }, label = { Text("地址") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(phone, { phone = it }, label = { Text("电话") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(
                        openHours, { openHours = it },
                        label = { Text("营业时间（官网自动下载，可手动修正）") },
                        minLines = 2, modifier = Modifier.fillMaxWidth(),
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { saveInfo() }, modifier = Modifier.weight(1f)) { Text("保存修改") }
                        OutlinedButton(
                            enabled = !downloading,
                            onClick = {
                                if (province.isBlank() || city.isBlank() || county.isBlank() || sitename.isBlank()) {
                                    scope.launch { snackbar.showSnackbar("请完善省、市、县、网点名称") }
                                } else {
                                    downloading = true
                                    scope.launch {
                                        val item = withContext(Dispatchers.IO) {
                                            OfficialApi.fetchSingle(province.trim(), city.trim(), county.trim(), sitename.trim())
                                        }
                                        downloading = false
                                        if (item == null) {
                                            askSuspect = true
                                        } else {
                                            val f = OfficialApi.fields(item)
                                            val hours = Schedule.normalizeHours(openHours)
                                            val current = mapOf(
                                                "province" to province.trim(), "city" to city.trim(),
                                                "county" to county.trim(), "sitename" to sitename.trim(),
                                                "sitesuffix" to suffix.trim(), "zipcode" to zipcode.trim(),
                                                "address" to address.trim(), "flagjr" to jinrong,
                                                "phone" to phone.trim(), "time" to Schedule.summarize(openDays, hours),
                                                "schedule" to Schedule.legacyText(openDays),
                                                "open_hours" to hours,
                                            )
                                            val official = mapOf(
                                                "province" to f.province, "city" to f.city, "county" to f.county,
                                                "sitename" to f.sitename, "sitesuffix" to f.suffix,
                                                "zipcode" to f.zipcode, "address" to f.address,
                                                "flagjr" to f.jinrong, "phone" to f.phone, "time" to f.time,
                                                "schedule" to Schedule.legacyText(f.openDays),
                                                "open_hours" to f.openHours,
                                            )
                                            val labels = mapOf(
                                                "province" to "省", "city" to "市", "county" to "县",
                                                "sitename" to "网点名称", "sitesuffix" to "名称后缀",
                                                "zipcode" to "邮编", "address" to "地址",
                                                "flagjr" to "金融业务", "phone" to "电话",
                                                "schedule" to "营业日程（周一至周日）",
                                                "open_hours" to "营业时间", "time" to "营业摘要",
                                            )
                                            val list = labels.mapNotNull { (k, label) ->
                                                if (k == "time") return@mapNotNull null
                                                FieldDiff(k, label, current[k].orEmpty().ifBlank { "（空）" },
                                                    official[k].orEmpty().ifBlank { "（空）" })
                                            }.filter { it.current != it.official }
                                            if (list.isEmpty()) {
                                                snackbar.showSnackbar("数据已是最新")
                                            } else {
                                                officialValues = official
                                                officialDays = f.openDays
                                                officialHours = f.openHours
                                                diffs = list
                                            }
                                        }
                                    }
                                }
                            },
                            modifier = Modifier.weight(1f),
                        ) {
                            if (downloading) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                            else Text("从官网下载")
                        }
                    }
                }
            }

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("跑戳记录", fontWeight = FontWeight.SemiBold)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FilterDropdown("日戳状态", if (statusRi == 1) "已集" else "未集",
                            listOf("未集", "已集"), { statusRi = if (it == "已集") 1 else 0 }, Modifier.weight(1f))
                        FilterDropdown("景戳状态",
                            when (statusJing) { 1 -> "已集"; 2 -> "本局无景戳"; else -> "未集" },
                            listOf("未集", "已集", "本局无景戳"), {
                                statusJing = when (it) { "已集" -> 1; "本局无景戳" -> 2; else -> 0 }
                            }, Modifier.weight(1f))
                    }
                    OutlinedTextField(note, { note = it }, label = { Text("备注") }, minLines = 2, modifier = Modifier.fillMaxWidth())
                    Column(
                        modifier = Modifier.fillMaxWidth().alpha(if (jingEditable) 1f else 0.45f),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("风景戳/文化日戳", fontWeight = FontWeight.SemiBold)
                            if (sceneRows.isNotEmpty()) {
                                Spacer(Modifier.width(8.dp))
                                Text("${sceneRows.size} 项", fontSize = 12.sp,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                        Text(
                            if (!jingEditable) "本局无景戳：风景戳/文化日戳已置灰，不可编辑。"
                            else "逐项填写风景戳/文化日戳名称，并选择对应的戳卡图片。",
                            fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        if (sceneRows.isEmpty()) {
                            Text(
                                if (!jingEditable) "本局无景戳，无需填写。"
                                else "还没有添加风景戳/文化日戳，点击下方「添加」逐项填写。",
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        sceneRows.forEachIndexed { index, row ->
                            SceneRowCard(
                                index = index,
                                row = row,
                                images = images,
                                enabled = jingEditable,
                                onNameChange = { value ->
                                    updateSceneRow(index, row.copy(name = value.take(Scenes.MAX_NAME)))
                                },
                                onPick = { pickerIndex = index },
                                onDelete = {
                                    sceneRows = sceneRows.filterIndexed { i, _ -> i != index }
                                    if (pickerIndex == index) pickerIndex = null
                                },
                            )
                        }
                        OutlinedButton(
                            onClick = { sceneRows = sceneRows + SceneEntry() },
                            enabled = jingEditable,
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Icon(Icons.Outlined.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(6.dp))
                            Text("添加一项风景戳/文化日戳")
                        }
                    }
                    Button(onClick = {
                        scope.launch {
                            val validUids = images.mapNotNull { it.uid }.toSet()
                            val cleanRows = Scenes.normalizeEntries(sceneRows, validUids)
                            val info = Scenes.entriesInfo(cleanRows)
                            val cardsRaw = Scenes.dumpEntries(cleanRows)
                            withContext(Dispatchers.IO) {
                                repo.savePostmark(officeId, statusRi, statusJing, note, info, cardsRaw)
                            }
                            sceneRows = cleanRows
                            sceneLoadedOfficeId = officeId
                            reloadKey++
                            onChanged()
                            snackbar.showSnackbar("跑戳记录已保存")
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Text("保存跑戳记录") }
                }
            }

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("戳记图片", fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                        Text("${images.size} 张", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (images.isEmpty()) {
                        Text("还没有图片", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else {
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            images.forEach { image ->
                                val caption = StampCaption.from(
                                    image.name, office?.sitename, office?.province,
                                    office?.city, office?.county, office?.suffix,
                                )
                                Column(
                                    Modifier.width(104.dp),
                                    verticalArrangement = Arrangement.spacedBy(3.dp),
                                ) {
                                    Box(Modifier.size(104.dp)) {
                                        val bitmap = rememberImage(image.bytes, 320)
                                        Box(
                                            Modifier.fillMaxSize().clip(RoundedCornerShape(12.dp))
                                                .background(MaterialTheme.colorScheme.surface)
                                                .clickable { viewer = image.bytes to caption },
                                        ) {
                                            if (bitmap != null) {
                                                Image(bitmap, null, contentScale = ContentScale.Fit,
                                                    modifier = Modifier.fillMaxSize().padding(2.dp))
                                            }
                                        }
                                        Row(
                                            Modifier.align(Alignment.TopEnd).padding(2.dp),
                                            horizontalArrangement = Arrangement.spacedBy(2.dp),
                                        ) {
                                            IconButton(
                                                onClick = {
                                                    renameImageId = image.id
                                                    renameText = image.name.orEmpty()
                                                },
                                                modifier = Modifier.size(28.dp)
                                                    .background(Color.Black.copy(alpha = 0.45f), RoundedCornerShape(50)),
                                            ) {
                                                Icon(Icons.Outlined.Edit, contentDescription = "重命名", tint = Color.White,
                                                    modifier = Modifier.size(15.dp))
                                            }
                                            IconButton(
                                                onClick = { deleteImageId = image.id },
                                                modifier = Modifier.size(28.dp)
                                                    .background(Color.Black.copy(alpha = 0.45f), RoundedCornerShape(50)),
                                            ) {
                                                Icon(Icons.Outlined.Close, contentDescription = "删除", tint = Color.White,
                                                    modifier = Modifier.size(16.dp))
                                            }
                                        }
                                    }
                                    // 三行展示：戳卡名称 / 网点全称 / 省·市·县，不省略，换行完整显示。
                                    Text(
                                        caption.cardName,
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.SemiBold,
                                        textAlign = TextAlign.Center,
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                    Text(
                                        caption.officeName,
                                        fontSize = 10.sp,
                                        textAlign = TextAlign.Center,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                    Text(
                                        caption.region,
                                        fontSize = 10.sp,
                                        textAlign = TextAlign.Center,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                }
                            }
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { pickImages.launch("image/*") }, modifier = Modifier.weight(1f)) {
                            Icon(Icons.Outlined.PhotoLibrary, contentDescription = null)
                            Spacer(Modifier.width(6.dp)); Text("相册")
                        }
                        OutlinedButton(onClick = { capture() }, modifier = Modifier.weight(1f)) {
                            Icon(Icons.Outlined.AddAPhoto, contentDescription = null)
                            Spacer(Modifier.width(6.dp)); Text("拍照")
                        }
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
        }
    }

    if (showDeleteOffice) {
        AlertDialog(
            onDismissRequest = { showDeleteOffice = false },
            title = { Text("删除网点") },
            text = { Text("将同时删除其跑戳记录和图片，并通过同步传播到其他设备。确定继续吗？") },
            confirmButton = {
                Button(onClick = {
                    showDeleteOffice = false
                    scope.launch {
                        withContext(Dispatchers.IO) { repo.deleteOffice(officeId) }
                        onChanged()
                        onBack()
                    }
                }) { Text("删除") }
            },
            dismissButton = { TextButton(onClick = { showDeleteOffice = false }) { Text("取消") } },
        )
    }
    deleteImageId?.let { imageId ->
        AlertDialog(
            onDismissRequest = { deleteImageId = null },
            title = { Text("删除图片") },
            text = { Text("确定删除这张图片吗？") },
            confirmButton = {
                Button(onClick = {
                    deleteImageId = null
                    scope.launch {
                        withContext(Dispatchers.IO) { repo.deleteImage(imageId) }
                        reloadKey++
                        onChanged()
                        snackbar.showSnackbar("图片已删除")
                    }
                }) { Text("删除") }
            },
            dismissButton = { TextButton(onClick = { deleteImageId = null }) { Text("取消") } },
        )
    }
    renameImageId?.let { imageId ->
        AlertDialog(
            onDismissRequest = { renameImageId = null },
            title = { Text("重命名图片") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("给这张戳图起一个好认的名字，例如“日戳”“风景戳·黄山迎客松”“纪念戳 2026”。",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    OutlinedTextField(
                        value = renameText,
                        onValueChange = { if (it.length <= 80) renameText = it },
                        label = { Text("图片名称（留空恢复未命名）") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(onClick = {
                    val target = imageId
                    val value = renameText
                    renameImageId = null
                    scope.launch {
                        withContext(Dispatchers.IO) { repo.renameImage(target, value) }
                        reloadKey++
                        onChanged()
                        snackbar.showSnackbar(if (value.isBlank()) "已恢复未命名" else "图片名称已保存")
                    }
                }) { Text("保存") }
            },
            dismissButton = { TextButton(onClick = { renameImageId = null }) { Text("取消") } },
        )
    }
    pickerIndex?.let { index ->
        val entry = sceneRows.getOrNull(index)
        AlertDialog(
            onDismissRequest = { pickerIndex = null },
            title = { Text("选择对应的戳卡图片") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        if (!entry?.name.isNullOrBlank()) "为「${entry?.name.orEmpty()}」选择对应的戳卡图片"
                        else "为第 ${index + 1} 项选择对应的戳卡图片",
                        fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    if (images.isEmpty()) {
                        Text("还没有戳卡图片，请先在页面下方「戳记图片」中上传或拍照后再选择。", fontSize = 13.sp)
                    } else {
                        LazyColumn(
                            modifier = Modifier.fillMaxWidth().heightIn(max = 360.dp),
                            verticalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            itemsIndexed(images, key = { _, image -> image.id }) { imgIndex, image ->
                                val selected = !image.uid.isNullOrBlank() && entry?.imageUid == image.uid
                                Surface(
                                    onClick = {
                                        if (entry != null) {
                                            updateSceneRow(index, entry.copy(imageUid = image.uid.orEmpty()))
                                        }
                                        pickerIndex = null
                                    },
                                    shape = RoundedCornerShape(12.dp),
                                    color = if (selected) MaterialTheme.colorScheme.primaryContainer
                                    else MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.45f),
                                    border = if (selected) BorderStroke(1.5.dp, MaterialTheme.colorScheme.primary) else null,
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth().padding(8.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    ) {
                                        val bitmap = rememberImage(image.bytes, 120)
                                        if (bitmap != null) {
                                            Image(
                                                bitmap, contentDescription = null,
                                                contentScale = ContentScale.Fit,
                                                modifier = Modifier.size(48.dp).clip(RoundedCornerShape(8.dp)),
                                            )
                                        } else {
                                            Box(
                                                Modifier.size(48.dp).clip(RoundedCornerShape(8.dp))
                                                    .background(MaterialTheme.colorScheme.surface)
                                            )
                                        }
                                        Text(
                                            "#${imgIndex + 1} ${Scenes.imageLabel(image)}",
                                            fontSize = 13.sp,
                                            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                                            modifier = Modifier.weight(1f),
                                        )
                                        if (selected) {
                                            Icon(Icons.Outlined.Check, contentDescription = "当前已选",
                                                tint = MaterialTheme.colorScheme.primary)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    if (!entry?.imageUid.isNullOrBlank()) {
                        TextButton(onClick = {
                            if (entry != null) updateSceneRow(index, entry.copy(imageUid = ""))
                            pickerIndex = null
                        }) { Text("不关联图片（清除选择）") }
                    }
                }
            },
            confirmButton = { TextButton(onClick = { pickerIndex = null }) { Text("关闭") } },
        )
    }
    viewer?.let { (bytes, caption) ->
        FullImageDialog(rememberImage(bytes, 2200), caption, { viewer = null })
    }
    if (askSuspect) {
        AlertDialog(
            onDismissRequest = { askSuspect = false },
            title = { Text("未查询到数据") },
            text = { Text("官网未查询到该网点。是否标记为疑似撤销（名称后缀添加“（疑似撤销）”）？") },
            confirmButton = {
                Button(onClick = {
                    askSuspect = false
                    if (!suffix.contains("（疑似撤销）")) suffix = suffix + "（疑似撤销）"
                    saveInfo()
                }) { Text("标记") }
            },
            dismissButton = { TextButton(onClick = { askSuspect = false }) { Text("取消") } },
        )
    }
    diffs?.let { list ->
        CompareDialog(list, onApply = { keys ->
            val official = officialValues
            keys.forEach { key ->
                val value = official[key].orEmpty()
                when (key) {
                    "province" -> province = value; "city" -> city = value; "county" -> county = value
                    "sitename" -> sitename = value; "sitesuffix" -> suffix = value
                    "zipcode" -> zipcode = value; "address" -> address = value
                    "flagjr" -> jinrong = value; "phone" -> phone = value
                    "schedule" -> openDays = officialDays
                    "open_hours" -> openHours = officialHours
                }
            }
            diffs = null
            saveInfo()
        }, onDismiss = { diffs = null })
    }
}

@Composable
private fun SceneRowCard(
    index: Int,
    row: SceneEntry,
    images: List<ImageRecord>,
    enabled: Boolean,
    onNameChange: (String) -> Unit,
    onPick: () -> Unit,
    onDelete: () -> Unit,
) {
    val linkedIndex = images.indexOfFirst { !row.imageUid.isBlank() && it.uid == row.imageUid }
    val linked = images.getOrNull(linkedIndex)
    Surface(
        shape = RoundedCornerShape(12.dp),
        color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.35f),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(10.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Text(
                    "${index + 1}、",
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 14.sp,
                    modifier = Modifier.widthIn(min = 24.dp),
                )
                OutlinedTextField(
                    value = row.name,
                    onValueChange = onNameChange,
                    enabled = enabled,
                    singleLine = true,
                    placeholder = { Text("风景戳/文化日戳名称", fontSize = 13.sp) },
                    modifier = Modifier.weight(1f),
                )
                IconButton(onClick = onDelete, enabled = enabled) {
                    Icon(
                        Icons.Outlined.Delete,
                        contentDescription = "删除第${index + 1}项",
                        tint = MaterialTheme.colorScheme.error,
                    )
                }
            }
            OutlinedButton(
                onClick = onPick,
                enabled = enabled,
                modifier = Modifier.fillMaxWidth(),
                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp),
                border = BorderStroke(
                    1.dp,
                    if (linked != null) MaterialTheme.colorScheme.primary
                    else MaterialTheme.colorScheme.outlineVariant,
                ),
            ) {
                if (linked != null) {
                    val bitmap = rememberImage(linked.bytes, 120)
                    if (bitmap != null) {
                        Image(
                            bitmap, contentDescription = null,
                            contentScale = ContentScale.Fit,
                            modifier = Modifier.size(34.dp).clip(RoundedCornerShape(6.dp)),
                        )
                        Spacer(Modifier.width(8.dp))
                    }
                    Text(
                        "#${linkedIndex + 1} ${Scenes.imageLabel(linked)}",
                        fontSize = 13.sp,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        textAlign = TextAlign.Start,
                        modifier = Modifier.weight(1f),
                    )
                } else {
                    Icon(Icons.Outlined.PhotoLibrary, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(
                        if (row.imageUid.isNotBlank()) "戳卡图片已删除，点击重新选择"
                        else "选择对应的戳卡图片",
                        fontSize = 13.sp,
                        textAlign = TextAlign.Start,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
            if (row.legacy.isNotBlank() && linked == null) {
                Text(
                    "旧版戳卡名：${row.legacy} · 请选择对应的戳卡图片",
                    fontSize = 11.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (row.qty > 1) {
                Text(
                    "旧版记录：${row.qty} 枚",
                    fontSize = 11.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}