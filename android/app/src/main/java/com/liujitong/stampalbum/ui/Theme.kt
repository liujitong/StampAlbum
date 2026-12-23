package com.liujitong.stampalbum.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// 与 PC 端 v3 一致的品牌色：青绿（邮政绿）+ 朱砂（印章红）+ 暖纸底色
private val LightColors = lightColorScheme(
    primary = Color(0xFF1F7A5C),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFD3F0E3),
    onPrimaryContainer = Color(0xFF06301F),
    secondary = Color(0xFF4C6358),
    onSecondary = Color.White,
    secondaryContainer = Color(0xFFDCEBE2),
    onSecondaryContainer = Color(0xFF10251C),
    tertiary = Color(0xFFC4573F),
    onTertiary = Color.White,
    tertiaryContainer = Color(0xFFFFDBD2),
    onTertiaryContainer = Color(0xFF3B0A00),
    background = Color(0xFFF6F3EC),
    onBackground = Color(0xFF1B1C19),
    surface = Color(0xFFFFFBF5),
    onSurface = Color(0xFF1B1C19),
    surfaceVariant = Color(0xFFE7E2D8),
    onSurfaceVariant = Color(0xFF4A4A43),
    surfaceContainerLowest = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFFBF7F1),
    surfaceContainer = Color(0xFFF3EFE7),
    surfaceContainerHigh = Color(0xFFEDE8DE),
    surfaceContainerHighest = Color(0xFFE6E1D6),
    outline = Color(0xFFB8B2A6),
    outlineVariant = Color(0xFFD9D3C7),
    error = Color(0xFFBA1A1A),
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF7FD8B2),
    onPrimary = Color(0xFF003826),
    primaryContainer = Color(0xFF155C45),
    onPrimaryContainer = Color(0xFFD3F0E3),
    secondary = Color(0xFFB1CCBC),
    onSecondary = Color(0xFF1D352B),
    secondaryContainer = Color(0xFF334B40),
    onSecondaryContainer = Color(0xFFDCEBE2),
    tertiary = Color(0xFFFFB4A0),
    onTertiary = Color(0xFF5F1605),
    tertiaryContainer = Color(0xFF8A321F),
    onTertiaryContainer = Color(0xFFFFDBD2),
    background = Color(0xFF121512),
    onBackground = Color(0xFFE4E3DC),
    surface = Color(0xFF191D19),
    onSurface = Color(0xFFE4E3DC),
    surfaceVariant = Color(0xFF474943),
    onSurfaceVariant = Color(0xFFC7C8BF),
    surfaceContainerLowest = Color(0xFF0C0F0C),
    surfaceContainerLow = Color(0xFF161A16),
    surfaceContainer = Color(0xFF1D211D),
    surfaceContainerHigh = Color(0xFF262B26),
    surfaceContainerHighest = Color(0xFF303530),
    outline = Color(0xFF8F9289),
    outlineVariant = Color(0xFF464944),
    error = Color(0xFFFFB4AB),
)

// Material 3 Expressive：更圆润的轮廓 + 清晰的字重层级
private val AppShapes = Shapes(
    extraSmall = RoundedCornerShape(10.dp),
    small = RoundedCornerShape(14.dp),
    medium = RoundedCornerShape(20.dp),
    large = RoundedCornerShape(26.dp),
    extraLarge = RoundedCornerShape(34.dp),
)

private val AppTypography = Typography().run {
    copy(
        headlineMedium = headlineMedium.copy(fontWeight = FontWeight.Bold, letterSpacing = (-0.3).sp),
        titleLarge = titleLarge.copy(fontWeight = FontWeight.Bold),
        titleMedium = titleMedium.copy(fontWeight = FontWeight.SemiBold),
        labelLarge = labelLarge.copy(fontWeight = FontWeight.SemiBold),
    )
}

@Composable
fun StampAlbumTheme(darkTheme: Boolean, content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkColors else LightColors,
        shapes = AppShapes,
        typography = AppTypography,
        content = content,
    )
}