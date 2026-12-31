package com.liujitong.stampalbum.ui

import com.liujitong.stampalbum.data.textOrEmpty
import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.DbCounts
import com.liujitong.stampalbum.data.ExportResult
import com.liujitong.stampalbum.data.LanClient
import com.liujitong.stampalbum.data.LanPeer
import com.liujitong.stampalbum.data.LanSyncReport
import com.liujitong.stampalbum.data.MergeReport
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.SyncManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/**
 * 数据同步（与 PC 端布局对应：同一页面内切换“同步包”与“局域网直传”）。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SyncScreen(sync: SyncManager, repo: Repository, version: Int, onChanged: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var tab by remember { mutableStateOf(0) }
    var counts by remember { mutableStateOf(DbCounts(0, 0, 0)) }
    var dbSize by remember { mutableStateOf(0L) }

    LaunchedEffect(version) {
        val result = withContext(Dispatchers.IO) {
            repo.counts() to File(repo.databaseFile()).length()
        }
        counts = result.first; dbSize = result.second
    }

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("数据同步", fontWeight = FontWeight.Bold)
                Text("同步包 · 局域网直传 · 同一 Wi-Fi 秒级对齐", fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        })
    }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatCard("网点", counts.offices.toString(), MaterialTheme.colorScheme.primary, Modifier.weight(1f))
                StatCard("跑戳", counts.postmarks.toString(), MaterialTheme.colorScheme.secondary, Modifier.weight(1f))
                StatCard("戳图", counts.images.toString(), MaterialTheme.colorScheme.tertiary, Modifier.weight(1f))
            }
            Text("数据库 ${"%.0f".format(dbSize / 1024.0 / 1024.0)} MB · 私有数据仅保存在本机",
                fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = tab == 0, onClick = { tab = 0 }, label = { Text("同步包") })
                FilterChip(selected = tab == 1, onClick = { tab = 1 }, label = { Text("局域网直传") })
            }
            if (tab == 0) {
                PackagePane(sync, context, onChanged = {
                    scope.launch {
                        val result = withContext(Dispatchers.IO) { repo.counts() to File(repo.databaseFile()).length() }
                        counts = result.first; dbSize = result.second
                        onChanged()
                    }
                })
            } else {
                LanPane(repo, onChanged)
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
private fun PackagePane(sync: SyncManager, context: Context, onChanged: () -> Unit) {
    val scope = rememberCoroutineScope()
    var compress by remember { mutableStateOf(false) }
    var incremental by remember { mutableStateOf(false) }
    var since by remember { mutableStateOf("") }
    var backup by remember { mutableStateOf(true) }
    var busy by remember { mutableStateOf(false) }
    var stage by remember { mutableStateOf("") }
    var progress by remember { mutableStateOf(0f) }
    var exportResult by remember { mutableStateOf<ExportResult?>(null) }
    var pendingFile by remember { mutableStateOf<File?>(null) }
    var preview by remember { mutableStateOf<MergeReport?>(null) }
    var importResult by remember { mutableStateOf<MergeReport?>(null) }
    var error by remember { mutableStateOf("") }

    fun copyToCache(uri: Uri, name: String): File {
        val file = File(context.cacheDir, name)
        context.contentResolver.openInputStream(uri)?.use { input ->
            file.outputStream().use { output -> input.copyTo(output) }
        } ?: throw IllegalStateException("无法读取同步包")
        return file
    }

    val createZip = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/zip")) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        busy = true; error = ""; exportResult = null; stage = "正在准备导出…"; progress = 0f
        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    val out = File(context.cacheDir, "stampalbum_export.zip")
                    val sinceValue = if (incremental) since.trim().ifBlank { "1970-01-01T00:00:00.000Z" } else ""
                    val exported = sync.export(out, compress, sinceValue) { s, i, n ->
                        scope.launch(Dispatchers.Main) {
                            stage = s; progress = if (n > 0) i.toFloat() / n else 0f
                        }
                    }
                    context.contentResolver.openOutputStream(uri)?.use { os ->
                        out.inputStream().use { it.copyTo(os) }
                    }
                    out.delete()
                    exported
                }
                exportResult = result
                stage = "导出完成"
                progress = 1f
            } catch (e: Exception) {
                error = e.message ?: "导出失败"
            } finally {
                busy = false
            }
        }
    }

    val openZip = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        busy = true; error = ""; preview = null; importResult = null; stage = "正在校验并读取同步包…"
        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    val cached = copyToCache(uri, "stampalbum_import.zip")
                    val report = sync.merge(cached, null, false) { s, i, n ->
                        scope.launch(Dispatchers.Main) {
                            stage = s; progress = if (n > 0) i.toFloat() / n else 0f
                        }
                    }
                    cached to report
                }
                pendingFile = result.first
                preview = result.second
                stage = "已生成合并预览"
            } catch (e: Exception) {
                error = e.message ?: "无法读取同步包"
            } finally {
                busy = false
            }
        }
    }

    fun applyImport() {
        val file = pendingFile ?: return
        busy = true; error = ""; stage = "正在导入…"; progress = 0f
        scope.launch {
            try {
                val report = withContext(Dispatchers.IO) {
                    sync.merge(file, if (backup) File(context.filesDir, "backups") else null, true) { s, i, n ->
                        scope.launch(Dispatchers.Main) {
                            stage = s; progress = if (n > 0) i.toFloat() / n else 0f
                        }
                    }
                }
                importResult = report
                preview = null
                pendingFile = null
                stage = "导入完成"
                progress = 1f
                onChanged()
            } catch (e: Exception) {
                error = e.message ?: "导入失败"
            } finally {
                busy = false
            }
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("导出同步包 v2", fontWeight = FontWeight.SemiBold)
                Text("包含网点、跑戳记录、坐标、收藏与戳图；清单带 SHA-256 校验，兼容 PC v3。",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(Modifier.clickable { compress = !compress }, verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(checked = compress, onCheckedChange = { compress = it })
                    Text("压缩图片（最长边 1600px，质量 85）", fontSize = 13.sp)
                }
                Row(Modifier.clickable { incremental = !incremental }, verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(checked = incremental, onCheckedChange = { incremental = it })
                    Text("仅导出增量（按更新时间起点）", fontSize = 13.sp)
                }
                if (incremental) {
                    OutlinedTextField(since, { since = it }, label = { Text("起点时间（UTC，如 2026-12-01T00:00:00.000Z）") },
                        singleLine = true, modifier = Modifier.fillMaxWidth())
                }
                Button(onClick = { createZip.launch("邮戳集邮册_同步_v2.zip") }, enabled = !busy) {
                    Text(if (busy) "处理中…" else "导出到文件")
                }
            }
        }

        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("导入并对齐数据", fontWeight = FontWeight.SemiBold)
                Text("校验成员白名单与 SHA-256；按 UID 与最后修改时间合并，同毫秒按设备 ID 确定性裁决；先预览，再应用。",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedButton(onClick = { openZip.launch(arrayOf("application/zip", "application/octet-stream", "*/*")) },
                    enabled = !busy) { Text("选择同步包") }
                preview?.let { report ->
                    Text("来源：${report.deviceName} · ${report.exportedAt}")
                    if (report.incrementalSince.isNotBlank()) Text("增量包：起点 ${report.incrementalSince}", fontSize = 11.sp)
                    Text("包内：网点 ${report.packCounts.offices} / 跑戳 ${report.packCounts.postmarks} / 图片 ${report.packCounts.images}",
                        fontSize = 12.sp)
                    Text("预计：网点 +${report.offices.added} ~${report.offices.updated} -${report.offices.deleted} · " +
                        "跑戳 +${report.postmarks.added} ~${report.postmarks.updated} · " +
                        "图片 +${report.images.added} ~${report.images.updated}",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
                    if (report.conflicts > 0) Text("同时间戳冲突：${report.conflicts}（已按设备 ID 裁决）", fontSize = 11.sp)
                    Row(Modifier.clickable { backup = !backup }, verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(checked = backup, onCheckedChange = { backup = it })
                        Text("导入前自动备份数据库", fontSize = 13.sp)
                    }
                    Button(onClick = { applyImport() }, enabled = !busy) { Text("应用导入") }
                }
                importResult?.let { report ->
                    Text("已导入：网点 +${report.offices.added} ~${report.offices.updated} -${report.offices.deleted} · " +
                        "跑戳 +${report.postmarks.added} ~${report.postmarks.updated} · 图片 +${report.images.added} ~${report.images.updated}",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.secondary)
                    if (report.backup.isNotBlank()) {
                        Text("备份：${report.backup}", fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }

        if (busy || stage.isNotBlank()) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                if (busy && progress <= 0f) LinearProgressIndicator(Modifier.fillMaxWidth())
                else LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth())
                Text(stage, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
        exportResult?.let {
            Text("导出完成：${"%.1f".format(it.size / 1024.0 / 1024.0)} MB（${it.imageMode}，网点 ${it.counts.offices} / 跑戳 ${it.counts.postmarks} / 图片 ${it.counts.imageFiles}）",
                fontSize = 12.sp, color = MaterialTheme.colorScheme.secondary)
        }
    }
}

@Composable
private fun LanPane(repo: Repository, onChanged: () -> Unit) {
    val context = LocalContext.current
    val appContext = context.applicationContext
    val scope = rememberCoroutineScope()
    val prefs = remember { appContext.getSharedPreferences("stampalbum", Context.MODE_PRIVATE) }
    var ip by remember { mutableStateOf(prefs.getString("lan_ip", "") ?: "") }
    var pin by remember { mutableStateOf("") }
    var peers by remember { mutableStateOf<List<LanPeer>>(emptyList()) }
    var busy by remember { mutableStateOf(false) }
    var stage by remember { mutableStateOf("未连接") }
    var lanProgress by remember { mutableStateOf(-1f) }
    var error by remember { mutableStateOf("") }
    var report by remember { mutableStateOf<LanSyncReport?>(null) }
    var pendingAction by remember { mutableStateOf<(() -> Unit)?>(null) }
    val permissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val action = pendingAction
        pendingAction = null
        if (granted) {
            action?.invoke()
        } else {
            stage = "未授予本地网络权限"
            error = "局域网互传需要「附近的设备」权限，请在系统设置中允许后重试"
        }
    }

    fun trustedNames(): List<String> = LanClient.trustedRecords(appContext).map {
        it.textOrEmpty("name").ifBlank { it.textOrEmpty("host") }.ifBlank { "已信任电脑" }
    }
    var trusted by remember { mutableStateOf(trustedNames()) }

    fun splitHostPort(raw: String): Pair<String, Int> {
        val clean = raw.trim().removePrefix("http://").substringBefore("/")
        if (clean.count { it == ':' } == 1) {
            return clean.substringBefore(":") to (clean.substringAfter(":").toIntOrNull() ?: 8765)
        }
        return clean to 8765
    }

    fun runSync(hostInput: String, portInput: Int, pinInput: String) {
        if (hostInput.isBlank()) { error = "请输入电脑 IP 或先自动发现"; return }
        if (pinInput.isNotBlank() && pinInput.length != 6) {
            error = "配对码应为 6 位数字（已信任电脑可留空）"; return
        }
        busy = true; error = ""; report = null; stage = "正在连接电脑…"; lanProgress = -1f
        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    LanClient.syncAll(appContext, repo, hostInput, portInput, pinInput) { s, p ->
                        scope.launch(Dispatchers.Main) { stage = s; lanProgress = p }
                    }
                }
                report = result
                stage = result.message
                lanProgress = 1f
                prefs.edit().putString(
                    "lan_ip", if (portInput == 8765) hostInput else "$hostInput:$portInput",
                ).apply()
                pin = ""
                trusted = trustedNames()
                onChanged()
            } catch (e: Exception) {
                error = e.message ?: "同步失败"
                stage = "同步失败"
                lanProgress = -1f
            } finally {
                busy = false
            }
        }
    }

    fun discoverAndMaybeSync(autoSync: Boolean) {
        if (busy) return
        busy = true; error = ""; stage = "正在自动发现电脑…"; lanProgress = -1f
        scope.launch {
            val found = withContext(Dispatchers.IO) { LanClient.discover(appContext) }
            peers = found
            if (found.isEmpty()) {
                busy = false; stage = "未发现电脑"
                error = "未发现电脑：请确认电脑端已打开「邮戳集邮册」，且手机热点已共享给电脑或两者连接同一 Wi-Fi"
                return@launch
            }
            val trustedIds = LanClient.trustedIds(appContext)
            val savedHost = splitHostPort(ip).first
            val preferred = found.firstOrNull { it.deviceId.isNotBlank() && it.deviceId in trustedIds }
                ?: found.firstOrNull { savedHost.isNotBlank() && it.ip == savedHost }
                ?: found.first()
            ip = if (preferred.port == 8765) preferred.ip else "${preferred.ip}:${preferred.port}"
            val trustedPeer = preferred.deviceId.isNotBlank() && preferred.deviceId in trustedIds
            val readyPin = if (pin.isNotBlank() && pin.length == 6) pin else ""
            busy = false
            if (autoSync && (trustedPeer || readyPin.isNotBlank())) {
                stage = if (trustedPeer) "已发现受信任电脑 ${preferred.name}，自动同步中…"
                else "已发现 ${preferred.name}，使用配对码同步中…"
                runSync(preferred.ip, preferred.port, if (trustedPeer) "" else readyPin)
            } else {
                stage = if (trustedPeer) "已发现受信任电脑 ${preferred.name}，点击「一键同步」即可免配对码传输"
                else "已发现 ${preferred.name}，首次连接请输入电脑端 6 位配对码"
            }
        }
    }

    fun withLocalNetworkPermission(action: () -> Unit) {
        val needsPermission = Build.VERSION.SDK_INT >= 37 &&
            context.checkSelfPermission(Manifest.permission.ACCESS_LOCAL_NETWORK) != PackageManager.PERMISSION_GRANTED
        if (needsPermission) {
            pendingAction = action
            error = ""
            stage = "正在请求本地网络权限…"
            permissionLauncher.launch(Manifest.permission.ACCESS_LOCAL_NETWORK)
        } else {
            action()
        }
    }

    LaunchedEffect(Unit) {
        // 进入局域网页即自动发现；Android 17+ 先申请本地网络权限；已信任电脑直接自动同步
        withLocalNetworkPermission { discoverAndMaybeSync(autoSync = true) }
    }

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("局域网直传 · 互传模式", fontWeight = FontWeight.SemiBold)
                Text("手机开热点给电脑，或连接同一 Wi-Fi；电脑端打开程序即自动开启服务。进入本页自动发现电脑，已信任设备直接同步并补齐戳图；首次仅需输入一次 6 位配对码，之后免配对码。",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (trusted.isNotEmpty()) {
                    Text("已信任：${trusted.joinToString("、")} · 打开本页自动同步",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
                } else {
                    Text("尚未建立信任：首次连接需输入电脑端显示的 6 位配对码",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                OutlinedTextField(ip, { ip = it }, label = { Text("电脑 IP（自动发现失败时可手填，如 192.168.43.20:8765）") },
                    singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(pin, { pin = it.filter { ch -> ch.isDigit() }.take(6) },
                    label = { Text("配对码（首次填写；已信任可留空）") }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                    modifier = Modifier.fillMaxWidth())
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = {
                        withLocalNetworkPermission { discoverAndMaybeSync(true) }
                    }, enabled = !busy) {
                        if (busy) CircularProgressIndicator(Modifier.width(18.dp).height(18.dp), strokeWidth = 2.dp)
                        else Text("自动发现")
                    }
                    Button(onClick = {
                        withLocalNetworkPermission {
                            val (host, port) = splitHostPort(ip)
                            runSync(host, port, pin.trim())
                        }
                    }, enabled = !busy, modifier = Modifier.weight(1f)) {
                        if (busy) CircularProgressIndicator(Modifier.width(18.dp).height(18.dp), strokeWidth = 2.dp)
                        else Text("一键同步")
                    }
                }
                if (trusted.isNotEmpty()) {
                    TextButton(onClick = {
                        LanClient.clearAllTrust(appContext)
                        trusted = trustedNames()
                        stage = "已清除本机信任记录，下次需重新配对"
                    }, enabled = !busy) {
                        Text("清除本机信任")
                    }
                }
                if (stage.isNotBlank() && stage != "未连接") {
                    Text(stage, fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
                }
                if (busy) {
                    if (lanProgress in 0f..1f) {
                        LinearProgressIndicator(progress = { lanProgress }, modifier = Modifier.fillMaxWidth())
                        Text("${(lanProgress * 100).toInt()}%", fontSize = 11.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else {
                        LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                    }
                }
                if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
            }
        }
        if (peers.isNotEmpty()) {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("发现附近的电脑", fontWeight = FontWeight.SemiBold)
                    peers.forEach { peer ->
                        Row(Modifier.fillMaxWidth().clickable {
                            ip = "${peer.ip}:${peer.port}"
                            stage = "已选择 ${peer.name}"
                        }
                            .padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text(peer.name, fontWeight = FontWeight.Medium)
                                Text("${peer.ip}:${peer.port}", fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            Text("使用", color = MaterialTheme.colorScheme.primary, fontSize = 12.sp)
                        }
                    }
                }
            }
        }
        report?.let { r ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("同步完成", fontWeight = FontWeight.SemiBold)
                    Text("与 ${r.remoteName} 对齐：拉取 ${r.pulled} 条 · 推送 ${r.pushed} 条", fontSize = 12.sp)
                    Text("戳图：下载 ${r.imagesDown} 张 · 上传 ${r.imagesUp} 张 · 同毫秒冲突 ${r.conflicts}", fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("安全与合并规则", fontWeight = FontWeight.SemiBold)
                Text("· 首次 6 位配对码配对，之后使用电脑端保存哈希的信任密钥免码连接；连续 5 次输错锁定来源 60 秒。", fontSize = 12.sp)
                Text("· 可在电脑端「清除信任设备」或本页「清除本机信任」随时撤销自动连接权限。", fontSize = 12.sp)
                Text("· 写操作使用 HMAC-SHA256 签名；戳图传输双向校验 SHA-256。", fontSize = 12.sp)
                Text("· 合并：修改时间新者胜；同毫秒按设备 ID 字典序确定性裁决；删除以墓碑传播。", fontSize = 12.sp)
            }
        }
    }
}