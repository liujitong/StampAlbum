package com.liujitong.stampalbum.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.Achievement
import com.liujitong.stampalbum.data.AchievementEngine
import com.liujitong.stampalbum.data.AchievementSummary
import com.liujitong.stampalbum.data.Repository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AchievementsScreen(repo: Repository, version: Int, onBack: () -> Unit) {
    var summary by remember { mutableStateOf<AchievementSummary?>(null) }
    var categoryIndex by remember { mutableIntStateOf(0) }
    var statusIndex by remember { mutableIntStateOf(0) }

    LaunchedEffect(version) {
        summary = withContext(Dispatchers.IO) { repo.achievementSummary() }
    }

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("成就中心", fontWeight = FontWeight.Bold)
                Text("七大类 · 五档位 · 积分等级体系", fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }, navigationIcon = {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, "返回") }
        })
    }) { padding ->
        val s = summary
        if (s == null) {
            Box(Modifier.fillMaxSize().padding(padding), contentAlignment = Alignment.Center) {
                LinearProgressIndicator(Modifier.fillMaxWidth().padding(24.dp))
            }
            return@Scaffold
        }
        val catOptions = listOf("全部分类" to "") + AchievementEngine.CATEGORIES.map { it.second to it.first }
        val selectedCat = catOptions.getOrElse(categoryIndex) { "全部分类" to "" }.second
        val filtered = s.items.filter { item ->
            (selectedCat.isBlank() || item.category == selectedCat) &&
                when (statusIndex) {
                    1 -> item.unlocked
                    2 -> !item.unlocked
                    else -> true
                }
        }
        LazyColumn(
            Modifier.fillMaxSize().padding(padding).padding(horizontal = 14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item { Spacer(Modifier.height(2.dp)) }
            item { LevelHero(s) }
            // 分类进度
            item {
                SectionTitle("分类进度", "共 ${s.total} 项 · 满分 ${s.maxPoints} 积分")
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        s.categories.chunked(2).forEach { rowItems ->
                            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                rowItems.forEach { cat ->
                                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                        Row {
                                            Text("${cat.icon} ${cat.label}", fontSize = 13.sp, fontWeight = FontWeight.Medium,
                                                modifier = Modifier.weight(1f))
                                            Text("${cat.unlocked}/${cat.total}", fontSize = 11.sp,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                                        }
                                        LinearProgressIndicator(
                                            progress = { if (cat.total > 0) cat.unlocked.toFloat() / cat.total else 0f },
                                            modifier = Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(50)),
                                        )
                                    }
                                }
                                if (rowItems.size == 1) Spacer(Modifier.weight(1f))
                            }
                        }
                    }
                }
            }
            // 差一点解锁
            if (s.upcoming.isNotEmpty()) {
                item {
                    SectionTitle("差一点就能解锁", "")
                    Card(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            s.upcoming.take(4).forEach { item ->
                                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    Row(verticalAlignment = Alignment.CenterVertically) {
                                        Text("${item.icon} ${item.title} · ${item.tierLabel}",
                                            fontSize = 13.sp, fontWeight = FontWeight.Medium,
                                            maxLines = 1, overflow = TextOverflow.Ellipsis,
                                            modifier = Modifier.weight(1f))
                                        Text(fmtValue(item), fontSize = 10.sp,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            maxLines = 1)
                                    }
                                    Text(item.description, fontSize = 11.sp,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                                    LinearProgressIndicator(
                                        progress = { item.progress },
                                        modifier = Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(50)),
                                    )
                                }
                            }
                        }
                    }
                }
            }
            // 筛选
            item {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        catOptions.forEachIndexed { idx, (label, _) ->
                            FilterChip(selected = categoryIndex == idx, onClick = { categoryIndex = idx }, label = { Text(label) })
                        }
                    }
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("全部状态", "已解锁", "未解锁").forEachIndexed { idx, label ->
                            FilterChip(selected = statusIndex == idx, onClick = { statusIndex = idx }, label = { Text(label) })
                        }
                    }
                }
            }
            item { SectionTitle("成就墙", "显示 ${filtered.size} / ${s.total} 项") }
            if (filtered.isEmpty()) {
                item { EmptyHint("没有符合条件的成就，试试切换分类或状态") }
            } else {
                val grouped = filtered.chunked(2)
                items(grouped.size) { rowIndex ->
                    val rowItems = grouped[rowIndex]
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        rowItems.forEach { item -> AchievementCard(item, Modifier.weight(1f)) }
                        if (rowItems.size == 1) Spacer(Modifier.weight(1f))
                    }
                }
            }
            item { Spacer(Modifier.height(16.dp)) }
        }
    }
}

private fun fmtValue(item: Achievement): String {
    val cur = if (item.current == item.current.toLong().toDouble()) item.current.toLong().toString() else "%.1f".format(item.current)
    return "$cur / ${item.target}${item.unit}"
}

@Composable
private fun LevelHero(s: AchievementSummary) {
    val lv = s.level
    Box(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(24.dp)).background(
            Brush.linearGradient(listOf(
                MaterialTheme.colorScheme.primary,
                MaterialTheme.colorScheme.primary.copy(alpha = 0.86f),
                MaterialTheme.colorScheme.tertiary.copy(alpha = 0.9f),
            ))
        ).padding(18.dp)
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("集邮等级", color = MaterialTheme.colorScheme.onPrimary, fontSize = 12.sp)
            Text("Lv.${lv.level} ${lv.title}", color = MaterialTheme.colorScheme.onPrimary,
                fontSize = 26.sp, fontWeight = FontWeight.Bold)
            Text("${s.points} / ${s.maxPoints} 积分 · 已解锁 ${s.unlocked} / ${s.total} 项（%.1f%%）".format(s.completion),
                color = MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.92f), fontSize = 12.sp)
            LinearProgressIndicator(
                progress = { lv.progress },
                modifier = Modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(50)),
                color = MaterialTheme.colorScheme.onPrimary,
                trackColor = MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.25f),
            )
            Text(
                if (lv.level >= 6) "已达到最高等级，继续收集点亮更多成就吧"
                else "距离「${lv.nextTitle}」还需 ${maxOf(0, lv.nextPoints - s.points)} 积分",
                color = MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.88f), fontSize = 12.sp,
            )
        }
    }
}

@Composable
private fun AchievementCard(item: Achievement, modifier: Modifier = Modifier) {
    val unlocked = item.unlocked
    val container = when {
        !unlocked -> MaterialTheme.colorScheme.surfaceContainerHigh
        item.tier >= 5 -> MaterialTheme.colorScheme.errorContainer
        item.tier == 4 -> MaterialTheme.colorScheme.tertiaryContainer
        item.tier == 3 -> MaterialTheme.colorScheme.secondaryContainer
        else -> MaterialTheme.colorScheme.primaryContainer
    }
    Card(modifier.height(182.dp), colors = CardDefaults.cardColors(containerColor = container)) {
        Column(Modifier.fillMaxSize().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(item.icon, fontSize = 22.sp)
                Spacer(Modifier.padding(3.dp))
                Column(Modifier.weight(1f)) {
                    Text(item.title, fontSize = 14.sp, fontWeight = FontWeight.SemiBold,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text("${item.categoryLabel} · ${item.tierLabel} · ${item.points}分",
                        fontSize = 10.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (unlocked) Text("✓", fontSize = 16.sp, color = MaterialTheme.colorScheme.primary,
                    fontWeight = FontWeight.Bold)
            }
            if (item.secret && !unlocked) {
                Text("隐藏成就 · 达成后揭晓", fontSize = 11.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f))
            } else {
                Text(item.description, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 3, minLines = 3, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.height(48.dp))
                Spacer(Modifier.weight(1f))
                LinearProgressIndicator(
                    progress = { item.progress },
                    modifier = Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(50)),
                )
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(fmtValue(item), fontSize = 10.sp, maxLines = 1,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.weight(1f))
                    if (unlocked) Text("已达成", fontSize = 10.sp, maxLines = 1,
                        color = MaterialTheme.colorScheme.primary)
                }
            }
        }
    }
}

@Composable
private fun SectionTitle(title: String, trailing: String) {
    Row(Modifier.fillMaxWidth().padding(top = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, fontSize = 16.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
        if (trailing.isNotBlank()) Text(trailing, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}