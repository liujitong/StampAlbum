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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.Card
import androidx.compose.material3.Icon
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liujitong.stampalbum.data.GalleryImage
import com.liujitong.stampalbum.data.Repository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.max

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun GalleryScreen(repo: Repository, version: Int) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    var pageSize by rememberSaveable { mutableIntStateOf(12) }
    var total by remember { mutableIntStateOf(0) }
    var images by remember { mutableStateOf<List<GalleryImage>>(emptyList()) }
    var thumbs by remember { mutableStateOf<Map<Long, androidx.compose.ui.graphics.ImageBitmap?>>(emptyMap()) }
    var loading by remember { mutableStateOf(false) }
    var searchInput by rememberSaveable { mutableStateOf("") }
    var search by rememberSaveable { mutableStateOf("") }
    var viewer by remember { mutableStateOf<Pair<GalleryImage, androidx.compose.ui.graphics.ImageBitmap?>?>(null) }
    val scope = androidx.compose.runtime.rememberCoroutineScope()

    LaunchedEffect(searchInput) {
        delay(220)
        search = searchInput.trim()
        page = 0
    }

    LaunchedEffect(version, page, pageSize, search) {
        loading = true
        val count = withContext(Dispatchers.IO) { repo.galleryCountSearch(search) }
        total = count
        val pages = max(1, (count + pageSize - 1) / pageSize)
        if (page >= pages) page = pages - 1
        images = withContext(Dispatchers.IO) { repo.gallery(pageSize, page * pageSize, search) }
        thumbs = emptyMap()
        loading = false
    }

    LaunchedEffect(images) {
        // 单张顺序读取大图，避免 12 张原图同时进入内存；缩略图会逐步出现。
        for (image in images) {
            val bitmap = withContext(Dispatchers.IO) {
                repo.imageBytes(image.id)?.let { decodeSampled(it, 420) }
            }
            thumbs = thumbs + (image.id to bitmap)
        }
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
            OutlinedTextField(
                value = searchInput,
                onValueChange = { searchInput = it },
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp),
                singleLine = true,
                placeholder = { Text("搜索图片名称 / 网点 / 地区 / 备注") },
                leadingIcon = { Icon(Icons.Outlined.Search, contentDescription = null) },
            )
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
                        GalleryCard(image, thumbs[image.id]) {
                            scope.launch {
                                val bitmap = withContext(Dispatchers.IO) {
                                    repo.image(image.id)?.let { decodeSampled(it, 2000) }
                                }
                                viewer = image to bitmap
                            }
                        }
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

    viewer?.let { (image, bitmap) ->
        FullImageDialog(
            bitmap = bitmap,
            title = image.name?.takeIf { it.isNotBlank() } ?: image.sitename ?: "戳卡图片",
            subtitle = listOfNotNull(image.sitename, image.region).filter { it.isNotBlank() }.joinToString(" · "),
            onDismiss = { viewer = null },
        )
    }
}

@Composable
private fun GalleryCard(image: GalleryImage, bitmap: androidx.compose.ui.graphics.ImageBitmap?, onClick: () -> Unit) {
    Card(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Column {
            Box(Modifier.fillMaxWidth().height(160.dp).background(MaterialTheme.colorScheme.surface),
                contentAlignment = Alignment.Center) {
                if (bitmap != null) {
                    Image(bitmap, null, contentScale = ContentScale.Fit,
                        modifier = Modifier.fillMaxSize().padding(4.dp))
                } else {
                    Text("图片加载失败", fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Column(Modifier.height(58.dp).padding(horizontal = 8.dp, vertical = 6.dp),
                verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(
                    image.name?.takeIf { it.isNotBlank() } ?: (image.sitename ?: "未命名图片"),
                    fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
                Text(
                    listOfNotNull(image.sitename?.takeIf { it.isNotBlank() }, image.region.takeIf { it.isNotBlank() })
                        .joinToString(" · ").ifBlank { "-" },
                    fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}