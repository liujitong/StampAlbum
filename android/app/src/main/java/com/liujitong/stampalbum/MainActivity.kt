package com.liujitong.stampalbum

import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.List
import androidx.compose.material.icons.outlined.EmojiEvents
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Sync
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import com.liujitong.stampalbum.data.Repository
import com.liujitong.stampalbum.data.StampDb
import com.liujitong.stampalbum.data.SyncManager
import com.liujitong.stampalbum.data.UpdateManager
import com.liujitong.stampalbum.data.UpdateScheduler
import com.liujitong.stampalbum.ui.AchievementsScreen
import com.liujitong.stampalbum.ui.DashboardScreen
import com.liujitong.stampalbum.ui.GalleryScreen
import com.liujitong.stampalbum.ui.OfficeDetailScreen
import com.liujitong.stampalbum.ui.OfficesScreen
import com.liujitong.stampalbum.ui.SettingsScreen
import com.liujitong.stampalbum.ui.StampAlbumTheme
import com.liujitong.stampalbum.ui.StatsScreen
import com.liujitong.stampalbum.ui.SyncScreen
import com.liujitong.stampalbum.ui.UpdateScreen
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val prefs = getSharedPreferences("stampalbum", MODE_PRIVATE)
        setContent {
            var themeMode by rememberSaveable {
                mutableStateOf(prefs.getString("theme", "system") ?: "system")
            }
            val systemDark = isSystemInDarkTheme()
            val dark = when (themeMode) {
                "dark" -> true
                "light" -> false
                else -> systemDark
            }
            StampAlbumTheme(darkTheme = dark) {
                val context = LocalContext.current
                val db = remember { StampDb(context) }
                val repo = remember { Repository(db) }
                val sync = remember { SyncManager(db, repo) }
                var version by remember { mutableIntStateOf(0) }
                LaunchedEffect(Unit) {
                    // 恢复被中断的更新状态；安排月度定时；全新库/缺省数据自动补齐全国网点；到点自动更新
                    var autoFillStarted = false
                    withContext(Dispatchers.IO) {
                        runCatching {
                            UpdateManager.load(context.applicationContext, repo)
                            UpdateScheduler.scheduleNext(context.applicationContext)
                            autoFillStarted = UpdateManager.maybeRunAutoFill(
                                context.applicationContext, repo,
                                prefs.getInt("update_concurrency", 4),
                            )
                            val started = if (autoFillStarted) false else UpdateManager.maybeRunScheduled(
                                context.applicationContext, repo,
                                prefs.getString("update_mode", "smart") ?: "smart",
                                prefs.getInt("update_concurrency", 4),
                            )
                            if (autoFillStarted || started) version++
                        }
                    }
                    if (autoFillStarted) {
                        Toast.makeText(
                            context.applicationContext,
                            "检测到全新数据库或省份不完整，正在后台补齐全国 31 省网点（仅新增，不覆盖已有记录）",
                            Toast.LENGTH_LONG,
                        ).show()
                    }
                }
                StampAlbumApp(
                    repo = repo,
                    sync = sync,
                    themeMode = themeMode,
                    onThemeMode = {
                        themeMode = it
                        prefs.edit().putString("theme", it).apply()
                    },
                    version = version,
                    onChanged = { version++ },
                )
            }
        }
    }
}

@Composable
private fun StampAlbumApp(
    repo: Repository,
    sync: SyncManager,
    themeMode: String,
    onThemeMode: (String) -> Unit,
    version: Int,
    onChanged: () -> Unit,
) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    var sub by rememberSaveable { mutableStateOf("") }   // stats / gallery / update
    var detailId by rememberSaveable { mutableStateOf<Long?>(null) }

    if (sub.isNotBlank()) {
        BackHandler { sub = "" }
        when (sub) {
            "stats" -> StatsScreen(repo, version)
            "achievements" -> AchievementsScreen(repo, version, onBack = { sub = "" })
            "gallery" -> GalleryScreen(repo, version)
            else -> UpdateScreen(repo, onBack = { sub = "" }, onChanged = onChanged)
        }
        return
    }

    if (detailId != null) {
        BackHandler { detailId = null }
        OfficeDetailScreen(
            repo = repo,
            officeId = detailId!!,
            onBack = { detailId = null },
            onChanged = onChanged,
        )
        return
    }

    Scaffold(
        bottomBar = {
            NavigationBar {
                val items = listOf(
                    Triple("工作台", Icons.Outlined.Home, 0),
                    Triple("网点", Icons.Outlined.List, 1),
                    Triple("成就", Icons.Outlined.EmojiEvents, 2),
                    Triple("同步", Icons.Outlined.Sync, 3),
                    Triple("设置", Icons.Outlined.Settings, 4),
                )
                items.forEach { (label, icon, index) ->
                    NavigationBarItem(
                        selected = tab == index,
                        onClick = { tab = index },
                        icon = { Icon(icon, contentDescription = label) },
                        label = { Text(label) },
                    )
                }
            }
        },
        contentWindowInsets = WindowInsets(0),
    ) { padding ->
        Box(
            Modifier.fillMaxSize().padding(bottom = padding.calculateBottomPadding())
        ) {
            when (tab) {
                0 -> DashboardScreen(
                    repo = repo, version = version,
                    onOpenUpdate = { sub = "update" },
                    onOpenStats = { sub = "stats" },
                    onOpenGallery = { sub = "gallery" },
                    onOpenAchievements = { sub = "achievements" },
                )
                1 -> OfficesScreen(
                    repo, version, onOpen = { detailId = it }, onChanged = onChanged,
                    onOpenUpdate = { sub = "update" },
                )
                2 -> AchievementsScreen(repo, version, onBack = { tab = 0 })
                3 -> SyncScreen(sync, repo, version, onChanged)
                else -> SettingsScreen(
                    repo = repo, themeMode = themeMode, onThemeMode = onThemeMode, version = version,
                    onOpenUpdate = { sub = "update" }, onChanged = onChanged,
                )
            }
        }
    }
}