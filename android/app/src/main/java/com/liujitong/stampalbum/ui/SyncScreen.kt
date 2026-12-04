package com.liujitong.stampalbum.ui

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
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
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.DbCounts
import com.liujitong.stampalbum.data.ExportResult
import com.liujitong.stampalbum.data.MergeReport
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.SyncManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SyncScreen(sync: SyncManager, repo: Repository, version: Int, onChanged: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var counts by remember { mutableStateOf(DbCounts(0, 0, 0)) }
    var dbSize by remember { mutableStateOf(0L) }
    var compress by remember { mutableStateOf(false) }
    var backup by remember { mutableStateOf(true) }
    var busy by remember { mutableStateOf(false) }
    var stage by remember { mutableStateOf("") }
    var progress by remember { mutableStateOf(0f) }
    var exportResult by remember { mutableStateOf<ExportResult?>(null) }
    var pendingFile by remember { mutableStateOf<File?>(null) }
    var preview by remember { mutableStateOf<MergeReport?>(null) }
    var importResult by remember { mutableStateOf<MergeReport?>(null) }
    var error by remember { mutableStateOf("") }
    var showLan by remember { mutableStateOf(false) }

    LaunchedEffect(version) {
        val result = withContext(Dispatchers.IO) {
            val counts = repo.counts()
            val size = File(repo.databaseFile()).length()
            counts to size
        }
        counts = result.first
        dbSize = result.second
    }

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
                val file = withContext(Dispatchers.IO) {
                    val out = File(context.cacheDir, "stampalbum_export.zip")
                    val result = sync.export(out, compress) { s, i, n ->
                        scope.launch(Dispatchers.Main) {
                            stage = s; progress = if (n > 0) i.toFloat() / n else 0f
                        }
                    }
                    context.contentResolver.openOutputStream(uri)?.use { os ->
                        out.inputStream().use { it.copyTo(os) }
                    }
                    out.delete()
                    result
                }
                exportResult = file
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
        busy = true; error = ""; preview = null; importResult = null; stage = "正在读取同步包…"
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
                val result = withContext(Dispatchers.IO) { repo.counts() to File(repo.databaseFile()).length() }
                counts = result.first; dbSize = result.second
                onChanged()
            } catch (e: Exception) {
                error = e.message ?: "导入失败"
            } finally {
                busy = false
            }
        }
    }

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("数据同步", fontWeight = FontWeight.SemiBold)
                Text("PC 与安卓通过 zip 快照对齐", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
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

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("导出数据快照", fontWeight = FontWeight.SemiBold)
                    Text("包含网点、跑戳记录和戳图，可在 PC 端导入；删除标记也会一起导出。",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(Modifier.clickable { compress = !compress }, verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(checked = compress, onCheckedChange = { compress = it })
                        Text("压缩图片（最长边 1600px，质量 85）", fontSize = 13.sp)
                    }
                    Button(onClick = { createZip.launch("邮戳集邮册_同步.zip") }, enabled = !busy) {
                        Text(if (busy) "处理中…" else "导出到文件")
                    }
                }
            }

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("导入并对齐数据", fontWeight = FontWeight.SemiBold)
                    Text("按 UID 与最后修改时间合并；先预览，再应用。",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    OutlinedButton(onClick = { openZip.launch(arrayOf("application/zip", "application/octet-stream", "*/*")) },
                        enabled = !busy) { Text("选择同步包") }
                    preview?.let { report ->
                        Text("来源：${report.deviceName} · ${report.exportedAt}")
                        Text("包内：网点 ${report.packCounts.offices} / 跑戳 ${report.packCounts.postmarks} / 图片 ${report.packCounts.images}",
                            fontSize = 12.sp)
                        Text("预计：网点 +${report.offices.added} ~${report.offices.updated} -${report.offices.deleted} · " +
                            "跑戳 +${report.postmarks.added} ~${report.postmarks.updated} · " +
                            "图片 +${report.images.added} ~${report.images.updated}",
                            fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
                        Row(Modifier.clickable { backup = !backup }, verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(checked = backup, onCheckedChange = { backup = it })
                            Text("导入前自动备份数据库", fontSize = 13.sp)
                        }
                        Button(onClick = { applyImport() }, enabled = !busy) { Text("应用导入") }
                    }
                    importResult?.let { report ->
                        Text("已导入：网点 +${report.offices.added} ~${report.offices.updated} -${report.offices.deleted} · " +
                            "跑戳 +${report.postmarks.added} ~${report.postmarks.updated} · 图片 +${report.images.added}",
                            fontSize = 12.sp, color = MaterialTheme.colorScheme.secondary)
                        if (report.backup.isNotBlank()) {
                            Text("备份：${report.backup}", fontSize = 10.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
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
                Text("导出完成：${"%.1f".format(it.size / 1024.0 / 1024.0)} MB（${it.imageMode}）",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.secondary)
            }

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("局域网互传", fontWeight = FontWeight.SemiBold)
                    Text("电脑与手机在同一 Wi-Fi 时，直接对比文字字段，逐项选择覆盖方向；不需要先导出文件。",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Button(onClick = { showLan = true }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                        Text("连接电脑，逐项互传")
                    }
                }
            }

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("说明", fontWeight = FontWeight.SemiBold)
                    Text("· 数据库 Post.db 是私有数据，不会进入 Git，也不会上传。", fontSize = 12.sp)
                    Text("· 两台设备都修改同一网点时，以最后修改时间为准。", fontSize = 12.sp)
                    Text("· 删除使用软删除标记，可跨设备传播；重复导入不会重复插入。", fontSize = 12.sp)
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
    if (showLan) {
        LanSyncDialog(repo = repo, onDismiss = { showLan = false }, onChanged = onChanged)
    }
}