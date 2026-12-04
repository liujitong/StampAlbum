package com.liujitong.stampalbum.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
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
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.GalleryImage
import com.liujitong.stampalbum.data.Repository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.max

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun GalleryScreen(repo: Repository, version: Int) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    var pageSize by rememberSaveable { mutableIntStateOf(12) }
    var total by remember { mutableIntStateOf(0) }
    var images by remember { mutableStateOf<List<GalleryImage>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var viewer by remember { mutableStateOf<GalleryImage?>(null) }

    LaunchedEffect(version, page, pageSize) {
        loading = true
        val result = withContext(Dispatchers.IO) {
            repo.gallery(pageSize, page * pageSize) to repo.galleryCount()
        }
        images = result.first
        total = result.second
        val pages = max(1, (total + pageSize - 1) / pageSize)
        if (page >= pages) page = pages - 1
        loading = false
    }

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text("戳卡画廊", fontWeight = FontWeight.SemiBold)
                Text("共 $total 张图片", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        })
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (images.isEmpty() && !loading) {
                EmptyHint("还没有戳卡图片")
            } else {
                LazyVerticalGrid(
                    columns = GridCells.Adaptive(150.dp),
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                    contentPadding = PaddingValues(10.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(images, key = { it.id }) { image ->
                        GalleryCard(image) { viewer = image }
                    }
                }
            }
            PageBar(
                page = page,
                totalPages = max(1, (total + pageSize - 1) / pageSize),
                total = total,
                pageSize = pageSize,
                onPrev = { if (page > 0) page-- },
                onNext = { if ((page + 1) * pageSize < total) page++ },
                onPageSize = { pageSize = it; page = 0 },
            )
        }
    }

    viewer?.let { image ->
        FullImageDialog(
            bitmap = rememberImage(image.bytes, 2200),
            title = image.sitename ?: "戳卡图片",
            subtitle = image.region,
            onDismiss = { viewer = null },
        )
    }
}

@Composable
private fun GalleryCard(image: GalleryImage, onClick: () -> Unit) {
    Card(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Column {
            Box(Modifier.fillMaxWidth().height(160.dp).background(MaterialTheme.colorScheme.surface),
                contentAlignment = Alignment.Center) {
                val bitmap = rememberImage(image.bytes, 520)
                if (bitmap != null) {
                    Image(bitmap, null, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
                }
            }
            Column(Modifier.padding(8.dp)) {
                Text(image.sitename ?: "-", fontSize = 13.sp, fontWeight = FontWeight.Medium,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(image.region, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}