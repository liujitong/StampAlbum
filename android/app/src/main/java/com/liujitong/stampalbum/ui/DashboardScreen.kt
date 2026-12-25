package com.liujitong.stampalbum.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.BarChart
import androidx.compose.material.icons.outlined.CloudSync
import androidx.compose.material.icons.outlined.PhotoLibrary
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.DashboardData
import com.liujitong.stampalbum.data.Repository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(
    repo: Repository,
    version: Int,
    onOpenUpdate: () -> Unit,
    onOpenStats: () -> Unit,
    onOpenGallery: () -> Unit,
    onOpenAchievements: () -> Unit = {},
) {
    val context = LocalContext.current
    var data by remember { mutableStateOf<DashboardData?>(null) }
    var runningInfo by remember { mutableStateOf("") }

    LaunchedEffect(version) {
        val loaded = withContext(Dispatchers.IO) { repo.dashboard() }
        data = loaded
    }
    LaunchedEffect(version) {
        while (true) {
            val st = withContext(Dispatchers.IO) {
                com.liujitong.stampalbum.data.UpdateManager.load(context.applicationContext, repo)
            }
            runningInfo = if (st.status == "running") "官网更新进行中 ${st.doneJobs}/${st.totalJobs}" else ""
            kotlinx.coroutines.delay(1200)
        }
    }

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("邮戳集邮册", fontWeight = FontWeight.Bold)
                Text("工作台 · 每一次跑戳都值得记录", fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        })
    }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            val d = data
            if (d == null) {
                LinearProgressIndicator(Modifier.fillMaxWidth())
                return@Column
            }
            // Hero 完成度卡片
            Box(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(26.dp)).background(
                    Brush.linearGradient(listOf(
                        MaterialTheme.colorScheme.primary,
                        MaterialTheme.colorScheme.primary.copy(alpha = 0.86f),
                        MaterialTheme.colorScheme.tertiary.copy(alpha = 0.9f),
                    ))
                ).padding(20.dp)
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("集戳完成度", color = MaterialTheme.colorScheme.onPrimary, fontSize = 13.sp)
                    Row(verticalAlignment = Alignment.Bottom) {
                        Text("%.1f".format(d.completion.rate), color = MaterialTheme.colorScheme.onPrimary,
                            fontSize = 44.sp, fontWeight = FontWeight.Bold)
                        Text("%", color = MaterialTheme.colorScheme.onPrimary, fontSize = 20.sp,
                            modifier = Modifier.padding(bottom = 8.dp, start = 2.dp))
                        Spacer(Modifier.weight(1f))
                        Text("已完成 ${d.completion.completed} / ${d.completion.total}",
                            color = MaterialTheme.colorScheme.onPrimary, fontSize = 14.sp,
                            modifier = Modifier.padding(bottom = 8.dp))
                    }
                    LinearProgressIndicator(
                        progress = { (d.completion.rate / 100.0).toFloat().coerceIn(0f, 1f) },
                        modifier = Modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(50)),
                        color = MaterialTheme.colorScheme.onPrimary,
                        trackColor = MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.25f),
                    )
                    Text("部分完成 ${d.completion.partial} · 未开始 ${d.completion.notCompleted}",
                        color = MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.9f), fontSize = 12.sp)
                }
            }

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatCard("网点", d.counts.offices.toString(), MaterialTheme.colorScheme.primary, Modifier.weight(1f))
                StatCard("已集", d.completion.completed.toString(), MaterialTheme.colorScheme.tertiary, Modifier.weight(1f))
                StatCard("戳图", d.counts.images.toString(), MaterialTheme.colorScheme.secondary, Modifier.weight(1f))
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatCard("日戳已集", d.postmark.riDone.toString(), MaterialTheme.colorScheme.primary, Modifier.weight(1f))
                StatCard("景戳已集", d.postmark.jingDone.toString(), MaterialTheme.colorScheme.tertiary, Modifier.weight(1f))
                StatCard("收藏", d.favorites.toString(), MaterialTheme.colorScheme.secondary, Modifier.weight(1f))
            }

            if (runningInfo.isNotBlank()) {
                Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)) {
                    Text(runningInfo, Modifier.fillMaxWidth().padding(14.dp),
                        color = MaterialTheme.colorScheme.onPrimaryContainer, fontWeight = FontWeight.SemiBold)
                }
            }

            // 快捷入口
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilledTonalButton(onClick = onOpenUpdate, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Outlined.CloudSync, null); Spacer(Modifier.padding(3.dp)); Text("官网更新")
                }
                FilledTonalButton(onClick = onOpenStats, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Outlined.BarChart, null); Spacer(Modifier.padding(3.dp)); Text("统计")
                }
                FilledTonalButton(onClick = onOpenGallery, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Outlined.PhotoLibrary, null); Spacer(Modifier.padding(3.dp)); Text("画廊")
                }
            }

            // 等级总览
            d.achievementSummary?.let { summary ->
                val lv = summary.level
                Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer)) {
                    Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text("Lv.${lv.level} ${lv.title}", fontSize = 17.sp, fontWeight = FontWeight.Bold,
                                    color = MaterialTheme.colorScheme.onSecondaryContainer)
                                Text("${summary.points} / ${summary.maxPoints} 积分 · 成就 ${summary.unlocked}/${summary.total}",
                                    fontSize = 11.sp, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.8f))
                            }
                            Text("连续 ${d.streakCurrent} 天", fontSize = 12.sp, fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.onSecondaryContainer)
                        }
                        LinearProgressIndicator(
                            progress = { lv.progress },
                            modifier = Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(50)),
                        )
                        Text(
                            if (lv.level >= 6) "已达到最高等级" else "距离「${lv.nextTitle}」还需 ${maxOf(0, lv.nextPoints - summary.points)} 积分",
                            fontSize = 11.sp, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.8f),
                        )
                    }
                }
            }

            SectionTitle("成就徽章", "${d.achievements.count { it.unlocked }} / ${d.achievements.size} 已解锁")
            FilledTonalButton(onClick = onOpenAchievements, modifier = Modifier.fillMaxWidth()) {
                Text("查看全部成就与等级详情")
            }
            val highlight = (d.achievements.filter { it.unlocked }.take(3) +
                (d.achievementSummary?.upcoming ?: emptyList()).filter { u -> d.achievements.none { it.unlocked && it.key == u.key } }.take(3))
                .distinctBy { it.key }
            highlight.chunked(3).forEach { rowItems ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    rowItems.forEach { item ->
                        val unlocked = item.unlocked
                        Card(
                            Modifier.weight(1f).height(136.dp),
                            colors = CardDefaults.cardColors(
                                containerColor = if (unlocked) MaterialTheme.colorScheme.primaryContainer
                                else MaterialTheme.colorScheme.surfaceContainerHigh
                            ),
                        ) {
                            Column(Modifier.fillMaxWidth().height(136.dp).padding(8.dp),
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                Text(item.icon, fontSize = 22.sp)
                                Text(item.title, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, maxLines = 1,
                                    overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center,
                                    color = if (unlocked) MaterialTheme.colorScheme.onPrimaryContainer
                                    else MaterialTheme.colorScheme.onSurfaceVariant)
                                Text("${item.tierLabel} · ${item.points}分 · ${if (unlocked) "已达成" else "进行中"}",
                                    fontSize = 9.sp, maxLines = 1, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                Spacer(Modifier.weight(1f))
                                if (!(item.secret && !unlocked)) {
                                    Text(item.description, fontSize = 10.sp, maxLines = 2, minLines = 2,
                                        overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    Text("${item.current.toInt()}/${item.target}${item.unit}", fontSize = 9.sp,
                                        maxLines = 1, color = MaterialTheme.colorScheme.primary)
                                } else {
                                    Text("隐藏成就", fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                            }
                        }
                    }
                    repeat(3 - rowItems.size) { Spacer(Modifier.weight(1f)) }
                }
            }

            if (d.provinces.isNotEmpty()) {
                SectionTitle("省份进度", "已收录营业日程 ${d.scheduleKnown} 个 · 营业时间 ${d.hoursKnown} 个")
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        d.provinces.take(8).forEach { p ->
                            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                Row {
                                    Text(p.province, fontSize = 13.sp, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
                                    Text("${p.completed}/${p.total} · %.0f%%".format(p.rate), fontSize = 12.sp,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                                LinearProgressIndicator(
                                    progress = { (p.rate / 100.0).toFloat().coerceIn(0f, 1f) },
                                    modifier = Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(50)),
                                )
                            }
                        }
                    }
                }
            }

            if (d.logs.isNotEmpty()) {
                SectionTitle("最近动态", "")
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        d.logs.take(8).forEach { log ->
                            Row(verticalAlignment = Alignment.Top) {
                                Text(log.category, fontSize = 11.sp,
                                    color = MaterialTheme.colorScheme.primary,
                                    modifier = Modifier.padding(end = 8.dp, top = 2.dp))
                                Text(log.summary, fontSize = 12.sp, modifier = Modifier.weight(1f))
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
private fun SectionTitle(title: String, trailing: String) {
    Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, fontSize = 16.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
        if (trailing.isNotBlank()) Text(trailing, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}