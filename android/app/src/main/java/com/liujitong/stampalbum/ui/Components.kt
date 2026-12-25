package com.liujitong.stampalbum.ui

import android.graphics.BitmapFactory
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.MenuAnchorType
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.Schedule
import androidx.compose.foundation.Image

data class StatusStyle(val text: String, val container: Color, val content: Color)

@Composable
fun statusStyle(ri: Int, jing: Int): StatusStyle {
    val dark = MaterialTheme.colorScheme.background.luminanceIsDark()
    return when {
        ri == 1 && jing == 1 -> StatusStyle(
            "全集",
            if (dark) Color(0xFF1E3D2C) else Color(0xFFDFF6E4),
            if (dark) Color(0xFF9BE3B4) else Color(0xFF1F5B33)
        )
        ri == 1 && jing == 2 -> StatusStyle(
            "已集(无景)",
            if (dark) Color(0xFF1E3D2C) else Color(0xFFDFF6E4),
            if (dark) Color(0xFF9BE3B4) else Color(0xFF1F5B33)
        )
        (ri == 1 && jing == 0) || (ri == 0 && jing == 1) -> StatusStyle(
            "部分",
            if (dark) Color(0xFF3D3520) else Color(0xFFFFF4D6),
            if (dark) Color(0xFFF2CE7A) else Color(0xFF6B4E00)
        )
        else -> StatusStyle(
            "未集",
            if (dark) Color(0xFF402323) else Color(0xFFFFE3E3),
            if (dark) Color(0xFFF3A3A3) else Color(0xFF7A1F1F)
        )
    }
}

private fun Color.luminanceIsDark(): Boolean {
    val luminance = 0.299f * red + 0.587f * green + 0.114f * blue
    return luminance < 0.5f
}

@Composable
fun StatusChip(ri: Int, jing: Int, modifier: Modifier = Modifier) {
    val style = statusStyle(ri, jing)
    Text(
        text = style.text,
        color = style.content,
        fontSize = 12.sp,
        fontWeight = FontWeight.SemiBold,
        modifier = modifier
            .clip(RoundedCornerShape(50))
            .background(style.container)
            .padding(horizontal = 10.dp, vertical = 4.dp),
    )
}

@Composable
fun StatCard(label: String, value: String, accent: Color, modifier: Modifier = Modifier) {
    androidx.compose.material3.Card(
        modifier = modifier,
        shape = RoundedCornerShape(16.dp),
    ) {
        Column(Modifier.padding(14.dp)) {
            Text(label, style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, fontSize = 26.sp, fontWeight = FontWeight.Bold, color = accent)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FilterDropdown(
    label: String,
    selected: String,
    options: List<String>,
    onSelected: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    var expanded by remember { mutableStateOf(false) }
    ExposedDropdownMenuBox(
        expanded = expanded,
        onExpandedChange = { expanded = it },
        modifier = modifier,
    ) {
        OutlinedTextField(
            value = selected.ifBlank { "全部" },
            onValueChange = {},
            readOnly = true,
            label = { Text(label, fontSize = 12.sp) },
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = expanded) },
            singleLine = true,
            modifier = Modifier
                .menuAnchor(MenuAnchorType.PrimaryNotEditable)
                .fillMaxWidth(),
        )
        ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            DropdownMenuItem(text = { Text("全部") }, onClick = {
                onSelected(""); expanded = false
            })
            options.forEach { value ->
                DropdownMenuItem(text = { Text(value) }, onClick = {
                    onSelected(value); expanded = false
                })
            }
        }
    }
}

@Composable
fun EmptyHint(text: String) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 18.dp, vertical = 48.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = androidx.compose.ui.text.style.TextAlign.Center)
    }
}

@Composable
fun PageBar(
    page: Int, totalPages: Int, total: Int,
    pageSize: Int, onPrev: () -> Unit, onNext: () -> Unit,
    onPageSize: (Int) -> Unit,
) {
    androidx.compose.material3.Surface(color = MaterialTheme.colorScheme.background) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 6.dp, vertical = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            androidx.compose.material3.IconButton(onClick = onPrev, enabled = page > 0) {
                Text("‹", fontSize = 26.sp)
            }
            Text(
                "第 ${page + 1} / $totalPages 页 · $total 条",
                fontSize = 12.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                modifier = Modifier.weight(1f),
            )
            androidx.compose.material3.IconButton(onClick = onNext, enabled = page + 1 < totalPages) {
                Text("›", fontSize = 26.sp)
            }
            androidx.compose.material3.TextButton(onClick = {
                val sizes = listOf(10, 20, 30, 50)
                val next = sizes[(sizes.indexOf(pageSize).coerceAtLeast(0) + 1) % sizes.size]
                onPageSize(next)
            }) { Text("$pageSize/页", fontSize = 12.sp) }
        }
    }
}

fun decodeSampled(bytes: ByteArray, maxSize: Int): ImageBitmap? {
    return try {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
        var sample = 1
        while (bounds.outWidth / sample > maxSize || bounds.outHeight / sample > maxSize) sample *= 2
        val bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size,
            BitmapFactory.Options().apply { inSampleSize = sample }) ?: return null
        bitmap.asImageBitmap()
    } catch (_: Throwable) {
        null
    }
}

@Composable
fun rememberImage(bytes: ByteArray?, maxSize: Int = 600): ImageBitmap? {
    return remember(bytes, maxSize) { bytes?.let { decodeSampled(it, maxSize) } }
}

@Composable
fun Thumb(bytes: ByteArray?, modifier: Modifier = Modifier, maxSize: Int = 600) {
    val bitmap = rememberImage(bytes, maxSize)
    Box(modifier = modifier.clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.surfaceVariant)) {
        if (bitmap != null) {
            Image(bitmap = bitmap, contentDescription = null, contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxWidth().size(120.dp))
        }
    }
}

/** 周一至周日七色块：营业=绿、休息=红、未知=灰。 */
@Composable
fun WeekScheduleBar(
    openDays: List<Int?>,
    modifier: Modifier = Modifier,
    boxHeight: Int = 38,
    onDayClick: ((Int) -> Unit)? = null,
) {
    Row(modifier = modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        for (i in 0 until 7) {
            val flag = openDays.getOrNull(i)
            val bg = when (flag) {
                1 -> Color(0xFF2E9E5B)
                0 -> Color(0xFFD9534F)
                else -> Color(0xFF9AA0A6)
            }
            val base = Modifier.weight(1f).height(boxHeight.dp).clip(RoundedCornerShape(9.dp)).background(bg)
            Box(
                modifier = if (onDayClick != null) base.clickable { onDayClick(i) } else base,
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = Schedule.DAY_LABELS[i].removePrefix("周"),
                    color = Color.White,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
    }
}

@Composable
fun ScheduleLegend(modifier: Modifier = Modifier) {
    Row(modifier = modifier, horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
        listOf("营业" to Color(0xFF2E9E5B), "休息" to Color(0xFFD9534F), "未知" to Color(0xFF9AA0A6)).forEach { (label, color) ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                Box(Modifier.size(10.dp).clip(RoundedCornerShape(50)).background(color))
                Text(label, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}
