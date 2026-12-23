package com.liujitong.stampalbum.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.DbCounts
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.UpdateManager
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
    var amapKey by remember { mutableStateOf(prefs.getString("amap_key", "") ?: "") }
    var keySaved by remember { mutableStateOf(false) }
    var dataStatus by remember { mutableStateOf("") }
    var backups by remember { mutableStateOf<List<File>>(emptyList()) }
    var busy by remember { mutableStateOf(false) }
    var geo by remember { mutableStateOf(0 to 0) }

    fun refresh() {
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                Triple(repo.counts(), File(repo.databaseFile()).length(), repo.geoCounts())
            }
            counts = result.first; size = result.second; geo = result.third
            backups = withContext(Dispatchers.IO) { runCatching { repo.listBackups() }.getOrElse { emptyList() } }
        }
    }
    LaunchedEffect(version) { refresh() }

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("设置", fontWeight = FontWeight.Bold)
                Text("外观 · 地图 · 数据与安全", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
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

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("地图与定位", fontWeight = FontWeight.SemiBold)
                    Text("底图使用高德免 Key 瓦片（矢量/卫星），离线定位基于内置 34 省 / 369 市 / 2840 区县中心点，无需任何密钥。",
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("已定位 ${geo.first} / ${geo.second} 个网点。如需门牌级精确校准，可填写自备的高德 Web 服务 Key（仅保存在本机）。",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    OutlinedTextField(
                        value = amapKey, onValueChange = { amapKey = it.trim(); keySaved = false },
                        label = { Text("高德 Web 服务 Key（可选）") }, singleLine = true,
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = {
                            prefs.edit().putString("amap_key", amapKey).apply()
                            keySaved = true
                        }) { Text("保存 Key") }
                        if (keySaved) Text("已保存", color = MaterialTheme.colorScheme.primary, fontSize = 12.sp)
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
                    Text("邮戳集邮册 3.0 · 安卓端", fontSize = 13.sp)
                    Text("PC：PySide6 + QFluentWidgets（Fluent Design）；安卓：Jetpack Compose + Material 3 Expressive",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("同步格式 v2 · 同步包 SHA-256 校验 · 局域网直传 v2（HMAC + 智能双向合并 + 戳图）",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("v3 新功能：工作台、地图寻戳（高德免 Key 瓦片 + 离线区县定位）、官网更新中心（按省/市并发、后台、月度定时）、收藏与坐标同步、成就徽章、备份体检。",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("数据来源：中国邮政官网网点查询接口。底图 © 高德地图（GCJ-02），仅用于个人集邮记录。",
                        fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}