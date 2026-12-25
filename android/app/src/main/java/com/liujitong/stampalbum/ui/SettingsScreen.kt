package com.liujitong.stampalbum.ui

import android.content.Intent
import android.net.Uri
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
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.AppUpdater
import com.liujitong.stampalbum.data.DbCounts
import com.liujitong.stampalbum.data.Repository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    repo: Repository,
    themeMode: String,
    onThemeMode: (String) -> Unit,
    version: Int,
    onOpenUpdate: (() -> Unit)? = null,
    onChanged: (() -> Unit)? = null,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val prefs = remember { context.getSharedPreferences("stampalbum", android.content.Context.MODE_PRIVATE) }
    var counts by remember { mutableStateOf(DbCounts(0, 0, 0)) }
    var size by remember { mutableStateOf(0L) }
    var dataStatus by remember { mutableStateOf("") }
    var backups by remember { mutableStateOf<List<File>>(emptyList()) }
    var busy by remember { mutableStateOf(false) }

    var updateSource by remember { mutableStateOf(prefs.getString("app_update_source", "auto") ?: "auto") }
    var autoCheck by remember { mutableStateOf(prefs.getBoolean("app_auto_check", true)) }
    var checking by remember { mutableStateOf(false) }
    var downloading by remember { mutableStateOf(false) }
    var progress by remember { mutableFloatStateOf(0f) }
    var updateInfo by remember { mutableStateOf<AppUpdater.UpdateInfo?>(null) }
    var updateStatus by remember { mutableStateOf("") }
    var downloadedApk by remember { mutableStateOf<File?>(null) }

    fun refresh() {
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                Triple(repo.counts(), File(repo.databaseFile()).length(), runCatching { repo.listBackups() }.getOrElse { emptyList() })
            }
            counts = result.first; size = result.second; backups = result.third
        }
    }

    fun checkUpdate() {
        if (checking || downloading) return
        checking = true
        updateStatus = "正在检查更新…"
        scope.launch {
            val info = withContext(Dispatchers.IO) { AppUpdater.checkForUpdate(context, updateSource) }
            checking = false
            updateInfo = info
            downloadedApk = null
            progress = 0f
            updateStatus = when {
                !info.ok -> "检查失败：${info.errors.joinToString("；").ifBlank { "无法连接更新源" }}"
                info.available -> "发现新版本 v${info.latest}"
                else -> "已是最新版本 v${info.current}"
            }
        }
    }

    LaunchedEffect(version) {
        // v3.2 起清理旧版本遗留的外部配置键。
        prefs.edit().remove("amap_key").remove("map_style").apply()
        refresh()
        if (autoCheck) checkUpdate()
    }

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("设置", fontWeight = FontWeight.Bold)
                Text("外观 · 应用更新 · 数据与安全", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        })
    }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("外观", fontWeight = FontWeight.SemiBold)
                    Text("Material 3 Expressive 品牌配色（青绿 + 朱砂）；切换后立即生效。", fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("light" to "浅色", "dark" to "深色", "system" to "跟随系统").forEach { (key, label) ->
                            FilterChip(selected = themeMode == key, onClick = { onThemeMode(key) }, label = { Text(label) })
                        }
                    }
                }
            }

            // 应用更新：Gitee / GitHub Release
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("应用更新", fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                        Text(
                            "当前 v${AppUpdater.currentVersion(context)}",
                            fontSize = 11.sp,
                            color = MaterialTheme.colorScheme.primary,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                    Text("从 Gitee / GitHub 的 Release 发现新版本，下载 APK 后校验 SHA-256，再交给系统安装。",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("auto" to "自动", "gitee" to "Gitee", "github" to "GitHub").forEach { (key, label) ->
                            FilterChip(
                                selected = updateSource == key,
                                onClick = {
                                    updateSource = key
                                    prefs.edit().putString("app_update_source", key).apply()
                                    updateInfo = null; downloadedApk = null; updateStatus = ""
                                },
                                label = { Text(label, fontSize = 12.sp) },
                            )
                        }
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        Checkbox(
                            checked = autoCheck,
                            onCheckedChange = {
                                autoCheck = it
                                prefs.edit().putBoolean("app_auto_check", it).apply()
                            },
                        )
                        Text("打开设置时自动检查更新", fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Button(onClick = { checkUpdate() }, enabled = !checking && !downloading) {
                            Text(if (checking) "检查中…" else "检查更新")
                        }
                        OutlinedButton(onClick = {
                            runCatching {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(AppUpdater.releasePage(updateSource)))
                                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                            }
                        }) { Text("打开发布页") }
                    }
                    if (updateStatus.isNotBlank()) {
                        Text(
                            updateStatus, fontSize = 12.sp,
                            color = if (updateInfo?.ok == false) MaterialTheme.colorScheme.error
                            else MaterialTheme.colorScheme.primary,
                        )
                    }
                    updateInfo?.takeIf { it.ok && it.available && it.asset != null }?.let { info ->
                        val asset = info.asset!!
                        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text("新版本 v${info.latest}${if (info.source.isNotBlank()) "（来自 ${if (info.source == "github") "GitHub" else "Gitee"}）" else ""}",
                                fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                            if (info.releaseName.isNotBlank() && info.releaseName != info.latest) {
                                Text(info.releaseName, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 2, overflow = TextOverflow.Ellipsis)
                            }
                            if (info.asset.size > 0) {
                                Text("安装包：${asset.name} · ${"%.1f".format(asset.size / 1024.0 / 1024.0)} MB",
                                    fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            if (info.notes.isNotBlank()) {
                                Text("更新说明", fontSize = 12.sp, fontWeight = FontWeight.Medium)
                                Text(info.notes, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 12, overflow = TextOverflow.Ellipsis)
                            }
                            if (downloading) {
                                LinearProgressIndicator(progress = { progress.coerceIn(0f, 1f) },
                                    modifier = Modifier.fillMaxWidth().height(6.dp))
                                Text("正在下载并校验… ${(progress.coerceIn(0f, 1f) * 100).toInt()}%",
                                    fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                if (downloadedApk == null) {
                                    Button(
                                        enabled = !downloading,
                                        onClick = {
                                            downloading = true; progress = 0f
                                            updateStatus = "正在下载安装包…"
                                            var lastPct = -1
                                            scope.launch {
                                                val result = withContext(Dispatchers.IO) {
                                                    runCatching {
                                                        AppUpdater.downloadUpdate(info, AppUpdater.updatesDir(context)) { done, total ->
                                                            val p = if (total > 0) (done.toFloat() / total).coerceIn(0f, 1f) else 0f
                                                            val pct = (p * 100).toInt()
                                                            if (pct != lastPct) { lastPct = pct; progress = p }
                                                        }
                                                    }
                                                }
                                                downloading = false
                                                result.onSuccess {
                                                    downloadedApk = it
                                                    progress = 1f
                                                    updateStatus = "已下载并通过完整性校验，可以安装。"
                                                }.onFailure {
                                                    downloadedApk = null
                                                    updateStatus = "下载失败：${it.message ?: "未知错误"}"
                                                }
                                            }
                                        },
                                    ) { Text("下载并校验") }
                                } else {
                                    Button(onClick = {
                                        runCatching { AppUpdater.installApk(context, downloadedApk!!) }
                                            .onSuccess { started ->
                                                updateStatus = if (started) "已调起系统安装界面，请按提示完成安装。"
                                                else "请先允许本应用“安装未知应用”，返回后再点一次“安装更新”。"
                                            }
                                            .onFailure { updateStatus = "无法启动安装：${it.message}" }
                                    }) { Text("安装更新") }
                                }
                                if (downloadedApk != null) {
                                    OutlinedButton(onClick = { checkUpdate() }, enabled = !downloading) { Text("重新检查") }
                                }
                            }
                        }
                    }
                }
            }

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("数据、备份与安全", fontWeight = FontWeight.SemiBold)
                    Text("大小 ${"%.1f".format(size / 1024.0 / 1024.0)} MB · 网点 ${counts.offices} · 跑戳 ${counts.postmarks} · 戳图 ${counts.images}",
                        fontSize = 12.sp)
                    Text("数据库：${repo.databaseFile()}", fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = {
                            if (busy) return@Button
                            busy = true
                            scope.launch {
                                val result = withContext(Dispatchers.IO) { runCatching { repo.backupNow("手动") } }
                                busy = false
                                dataStatus = result.getOrNull()?.let { "已备份到 ${it.name}" } ?: "备份失败"
                                refresh()
                            }
                        }, enabled = !busy) { Text("立即备份") }
                        OutlinedButton(onClick = {
                            if (busy) return@OutlinedButton
                            busy = true
                            scope.launch {
                                val result = withContext(Dispatchers.IO) {
                                    val (ok, msg) = repo.integrityCheck()
                                    val orphans = repo.orphanCounts()
                                    Triple(ok, msg, orphans)
                                }
                                busy = false
                                dataStatus = if (result.first) "体检通过：数据库完整；孤儿跑戳 ${result.third.first} 条、孤儿戳图 ${result.third.second} 张。"
                                else "体检异常：${result.second}"
                            }
                        }, enabled = !busy) { Text("数据库体检") }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = {
                            if (busy) return@OutlinedButton
                            busy = true
                            scope.launch {
                                val result = withContext(Dispatchers.IO) {
                                    runCatching {
                                        repo.backupNow("清理前")
                                        repo.cleanupOrphans()
                                    }
                                }
                                busy = false
                                val removed = result.getOrNull()
                                dataStatus = if (removed != null) "已清理孤儿跑戳 ${removed.first} 条、孤儿戳图 ${removed.second} 张（清理前已自动备份）。"
                                else "清理失败"
                                onChanged?.invoke()
                                refresh()
                            }
                        }, enabled = !busy) { Text("清理孤儿记录") }
                        if (onOpenUpdate != null) {
                            OutlinedButton(onClick = onOpenUpdate) { Text("官网更新中心") }
                        }
                    }
                    if (dataStatus.isNotBlank()) Text(dataStatus, fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
                    if (backups.isNotEmpty()) {
                        Text("本机备份（${backups.size}，保留最近 12 份）", fontSize = 12.sp, fontWeight = FontWeight.Medium)
                        backups.take(5).forEach { f ->
                            Text("· ${f.name}（${"%.1f".format(f.length() / 1024.0 / 1024.0)} MB）",
                                fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    Text("· 数据库 Post.db 是私有数据，不会进入 Git，也不会上传；局域网服务只在电脑端监听，配对码 5 次错误锁定、写操作 HMAC 签名。",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                    Text("关于", fontWeight = FontWeight.SemiBold)
                    Text("邮戳集邮册 3.2 · 安卓端", fontSize = 13.sp)
                    Text("PC：PySide6 + Fluent Design；安卓：Jetpack Compose + Material 3 Expressive",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("同步格式 v2 · 同步包 SHA-256 校验 · 局域网直传 v2（HMAC + 智能双向合并 + 戳图）",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("v3.2 新功能：周一至周日七色营业日程、官网营业时间下载、旧库无损升级、景图拆分计数与戳卡命名、图片重命名、Gitee/GitHub 应用内更新。",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("数据来源：中国邮政官网网点查询接口。所有数据保存在本应用私有目录，仅用于个人集邮记录。",
                        fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}