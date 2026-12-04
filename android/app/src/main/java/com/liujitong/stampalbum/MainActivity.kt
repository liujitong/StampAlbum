package com.liujitong.stampalbum

import android.os.Bundle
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
import androidx.compose.material.icons.outlined.BarChart
import androidx.compose.material.icons.outlined.List
import androidx.compose.material.icons.outlined.PhotoLibrary
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Sync
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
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
import com.liujitong.stampalbum.ui.GalleryScreen
import com.liujitong.stampalbum.ui.OfficeDetailScreen
import com.liujitong.stampalbum.ui.OfficesScreen
import com.liujitong.stampalbum.ui.SettingsScreen
import com.liujitong.stampalbum.ui.StampAlbumTheme
import com.liujitong.stampalbum.ui.StatsScreen
import com.liujitong.stampalbum.ui.SyncScreen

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
    var detailId by rememberSaveable { mutableStateOf<Long?>(null) }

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
                    Triple("网点", Icons.Outlined.List, 0),
                    Triple("统计", Icons.Outlined.BarChart, 1),
                    Triple("画廊", Icons.Outlined.PhotoLibrary, 2),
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
                0 -> OfficesScreen(repo, version, onOpen = { detailId = it }, onChanged = onChanged)
                1 -> StatsScreen(repo, version)
                2 -> GalleryScreen(repo, version)
                3 -> SyncScreen(sync, repo, version, onChanged)
                else -> SettingsScreen(repo, themeMode, onThemeMode, version)
            }
        }
    }
}