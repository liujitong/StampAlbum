package com.liujitong.stampalbum.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Divider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.liujitong.stampalbum.data.OfficialApi
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.StampCaption
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun AddOfficeDialog(
    onDismiss: () -> Unit,
    onConfirm: (String, String, String, String) -> Unit,
) {
    var province by remember { mutableStateOf("") }
    var city by remember { mutableStateOf("") }
    var county by remember { mutableStateOf("") }
    var sitename by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("新增邮局") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(province, { province = it }, label = { Text("省") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(city, { city = it }, label = { Text("市") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(county, { county = it }, label = { Text("县/区") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(sitename, { sitename = it }, label = { Text("网点名称") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
            }
        },
        confirmButton = {
            Button(onClick = {
                if (sitename.isBlank()) error = "网点名称不能为空"
                else onConfirm(province.trim(), city.trim(), county.trim(), sitename.trim())
            }) { Text("新增") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("取消") } },
    )
}

@Composable
fun WebImportDialog(repo: Repository, onDismiss: () -> Unit, onDone: () -> Unit) {
    var text by remember { mutableStateOf("") }
    val log = remember { mutableStateListOf<String>() }
    var running by remember { mutableStateOf(false) }
    var stopRequested by remember { mutableStateOf(false) }
    var progress by remember { mutableStateOf(0f) }
    var summary by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val scroll = rememberScrollState()

    LaunchedEffect(log.size) {
        if (log.isNotEmpty()) scroll.animateScrollTo(scroll.maxValue)
    }

    Dialog(
        onDismissRequest = { if (!running) onDismiss() },
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(Modifier.fillMaxWidth().padding(16.dp), shape = MaterialTheme.shapes.large) {
            Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("从官网导入新网点", fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
                Text("每行格式：省 市 县（空格分隔），输入 # 结束；已存在的县会跳过。",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedTextField(
                    value = text, onValueChange = { text = it },
                    modifier = Modifier.fillMaxWidth().height(120.dp),
                    placeholder = { Text("江西省 南昌市 东湖区\n#") },
                )
                if (running) {
                    LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth())
                }
                Box(
                    Modifier.fillMaxWidth().height(190.dp)
                        .background(MaterialTheme.colorScheme.surfaceVariant, MaterialTheme.shapes.small)
                        .padding(8.dp)
                ) {
                    Column(Modifier.verticalScroll(scroll)) {
                        Text(
                            if (log.isEmpty()) "导入日志" else log.joinToString("\n"),
                            fontSize = 11.sp,
                            color = if (log.isEmpty()) MaterialTheme.colorScheme.onSurfaceVariant else Color.Unspecified,
                        )
                    }
                }
                if (summary.isNotBlank()) Text(summary, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Button(
                        enabled = !running,
                        onClick = {
                            val regions = text.lines().mapNotNull { line ->
                                val clean = line.trim()
                                if (clean.isBlank() || clean == "#") null else {
                                    val p = clean.split(Regex("\\s+"))
                                    Triple(p.getOrElse(0) { "" }, p.getOrElse(1) { "" }, p.getOrElse(2) { "" })
                                }
                            }.filter { it.first.isNotBlank() }
                            if (regions.isEmpty()) {
                                summary = "请输入有效的地区"
                                return@Button
                            }
                            running = true; stopRequested = false; log.clear(); summary = ""
                            scope.launch {
                                val stats = withContext(Dispatchers.IO) {
                                    OfficialApi.importRegions(
                                        repo.sqlite(), regions,
                                        log = { msg -> scope.launch(Dispatchers.Main) { log.add(msg) } },
                                        progress = { i, n -> scope.launch(Dispatchers.Main) {
                                            progress = i.toFloat() / maxOf(n, 1)
                                        } },
                                        shouldStop = { stopRequested },
                                    )
                                }
                                running = false
                                summary = "完成：新增 ${stats.imported} 条，跳过 ${stats.skipped} 条"
                                onDone()
                            }
                        },
                    ) { Text(if (running) "导入中…" else "开始导入") }
                    OutlinedButton(
                        enabled = running,
                        onClick = { stopRequested = true; summary = "正在停止…" },
                    ) { Text("停止") }
                    Spacer(Modifier.weight(1f))
                    TextButton(onClick = onDismiss, enabled = !running) { Text("关闭") }
                    if (running) CircularProgressIndicator(Modifier.width(20.dp).height(20.dp), strokeWidth = 2.dp)
                }
            }
        }
    }
}

data class FieldDiff(val key: String, val label: String, val current: String, val official: String)

@Composable
fun CompareDialog(
    differences: List<FieldDiff>,
    onApply: (List<String>) -> Unit,
    onDismiss: () -> Unit,
) {
    var selecting by remember { mutableStateOf(false) }
    var all by remember { mutableStateOf(true) }
    val selected = remember { mutableStateListOf<String>().apply { addAll(differences.map { it.key }) } }
    if (selecting) {
        AlertDialog(
            onDismissRequest = { selecting = false },
            title = { Text("选择要更新的字段") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    differences.forEach { diff ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(
                                checked = diff.key in selected,
                                onCheckedChange = { checked ->
                                    if (checked) selected.add(diff.key) else selected.remove(diff.key)
                                },
                            )
                            Text("${diff.label}：${diff.current} → ${diff.official}", fontSize = 13.sp)
                        }
                    }
                }
            },
            confirmButton = {
                Button(onClick = { selecting = false; onApply(selected.toList()) }) { Text("更新选中") }
            },
            dismissButton = { TextButton(onClick = { selecting = false }) { Text("取消") } },
        )
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("与官网数据对比") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                differences.forEach { diff ->
                    Column(Modifier.fillMaxWidth().padding(vertical = 2.dp)) {
                        Text(diff.label, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                        Text("当前：${diff.current}", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text("官网：${diff.official}", fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
                    }
                    Divider()
                }
            }
        },
        confirmButton = {
            Button(onClick = { onApply(differences.map { it.key }) }) { Text("全部更新") }
        },
        dismissButton = {
            Row {
                TextButton(onClick = { selecting = true }) { Text("选择更新") }
                TextButton(onClick = onDismiss) { Text("取消") }
            }
        },
    )
}

@Composable
fun FullImageDialog(
    bitmap: androidx.compose.ui.graphics.ImageBitmap?,
    caption: StampCaption,
    onDismiss: () -> Unit,
) {
    var scale by remember { mutableStateOf(1f) }
    var offsetX by remember { mutableStateOf(0f) }
    var offsetY by remember { mutableStateOf(0f) }
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false),
    ) {
        Box(Modifier.fillMaxSize().background(Color.Black)) {
            if (bitmap != null) {
                androidx.compose.foundation.Image(
                    bitmap = bitmap,
                    contentDescription = null,
                    contentScale = ContentScale.Fit,
                    modifier = Modifier
                        .fillMaxSize()
                        .graphicsLayer(scaleX = scale, scaleY = scale, translationX = offsetX, translationY = offsetY)
                        .pointerInput(Unit) {
                            detectTransformGestures { _, pan, zoom, _ ->
                                scale = (scale * zoom).coerceIn(1f, 6f)
                                offsetX += pan.x
                                offsetY += pan.y
                            }
                        },
                )
            }
            Column(
                Modifier.fillMaxWidth()
                    .background(Color.Black.copy(alpha = 0.50f))
                    .padding(16.dp),
            ) {
                Row(verticalAlignment = Alignment.Top) {
                    Column(
                        Modifier.weight(1f),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        Text(
                            caption.cardName,
                            color = Color.White,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 16.sp,
                            lineHeight = 21.sp,
                        )
                        Text(
                            caption.officeName,
                            color = Color.White.copy(alpha = 0.92f),
                            fontSize = 13.sp,
                            lineHeight = 18.sp,
                        )
                        Text(
                            caption.region,
                            color = Color.White.copy(alpha = 0.74f),
                            fontSize = 12.sp,
                            lineHeight = 17.sp,
                        )
                    }
                    IconButton(onClick = onDismiss) {
                        Icon(Icons.Outlined.Close, contentDescription = "关闭", tint = Color.White)
                    }
                }
            }
        }
    }
}
