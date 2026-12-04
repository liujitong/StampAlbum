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
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.DbCounts
import com.liujitong.stampalbum.data.Repository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    repo: Repository,
    themeMode: String,
    onThemeMode: (String) -> Unit,
    version: Int,
) {
    var counts by remember { mutableStateOf(DbCounts(0, 0, 0)) }
    var size by remember { mutableStateOf(0L) }
    LaunchedEffect(version) {
        val result = withContext(Dispatchers.IO) { repo.counts() to File(repo.databaseFile()).length() }
        counts = result.first; size = result.second
    }
    Scaffold(topBar = {
        TopAppBar(title = { Text("设置", fontWeight = FontWeight.SemiBold) })
    }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("外观", fontWeight = FontWeight.SemiBold)
                    Text("Material 3 主题；切换后立即生效。", fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("light" to "浅色", "dark" to "深色", "system" to "跟随系统").forEach { (key, label) ->
                            FilterChip(selected = themeMode == key, onClick = { onThemeMode(key) }, label = { Text(label) })
                        }
                    }
                }
            }
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("数据", fontWeight = FontWeight.SemiBold)
                    Text("数据库：${repo.databaseFile()}", fontSize = 11.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("大小：${"%.0f".format(size / 1024.0 / 1024.0)} MB · 网点 ${counts.offices} · 跑戳 ${counts.postmarks} · 戳图 ${counts.images}",
                        fontSize = 12.sp)
                    Text("备份目录：${File(repo.databaseFile()).parentFile?.parentFile?.absolutePath}/files/backups",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("数据库 Post.db 是私有数据，只保存在本机，不进入 Git、不上传。", fontSize = 11.sp)
                    Text("安卓端首次使用：在 PC 端“数据同步”导出同步包，复制到手机后在此应用导入。",
                        fontSize = 11.sp)
                }
            }
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                    Text("关于", fontWeight = FontWeight.SemiBold)
                    Text("邮戳集邮册 2.0 · 安卓端", fontSize = 13.sp)
                    Text("PC：PySide6 + QFluentWidgets（Fluent Design）", fontSize = 12.sp)
                    Text("安卓：Jetpack Compose + Material 3", fontSize = 12.sp)
                    Text("同步格式 v1 · UID + 最后修改时间合并 · 软删除", fontSize = 12.sp)
                    Text("功能对齐：网点检索/三级筛选/分页、官网导入与单条对比更新、跑戳记录、"
                        + "戳图（相册/拍照）、戳卡画廊、跑戳统计、完成度统计、导入导出。", fontSize = 12.sp)
                    Text("对旧实现的修正：外键级联、保存后保持选中、集邮状态列正常显示、"
                        + "网络请求不阻塞界面、统计排除孤儿记录。", fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}