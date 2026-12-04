package com.liujitong.stampalbum.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

private val LightColors = lightColorScheme(
    primary = Color(0xFF2F6BFF),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFDCE7FF),
    onPrimaryContainer = Color(0xFF001B4D),
    secondary = Color(0xFF2E9D63),
    tertiary = Color(0xFFC98A00),
    background = Color(0xFFF4F6FA),
    surface = Color.White,
    surfaceVariant = Color(0xFFE9EDF5),
    surfaceContainerLowest = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFF8F9FC),
    surfaceContainer = Color(0xFFEFF2F7),
    surfaceContainerHigh = Color(0xFFE6EAF1),
    surfaceContainerHighest = Color(0xFFDDE2EA),
    secondaryContainer = Color(0xFFDCE7FF),
    onSecondaryContainer = Color(0xFF001B4D),
    tertiaryContainer = Color(0xFFFFF4D6),
    onTertiaryContainer = Color(0xFF3D2E00),
    outline = Color(0xFFC3CAD6),
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF9DBBFF),
    onPrimary = Color(0xFF002F6C),
    primaryContainer = Color(0xFF17408A),
    onPrimaryContainer = Color(0xFFDCE7FF),
    secondary = Color(0xFF7FD3A4),
    tertiary = Color(0xFFF2CE7A),
    background = Color(0xFF111418),
    surface = Color(0xFF1B1F24),
    surfaceVariant = Color(0xFF2A2F37),
    surfaceContainerLowest = Color(0xFF0C0F12),
    surfaceContainerLow = Color(0xFF15191E),
    surfaceContainer = Color(0xFF1C2128),
    surfaceContainerHigh = Color(0xFF242A32),
    surfaceContainerHighest = Color(0xFF2C333C),
    secondaryContainer = Color(0xFF17408A),
    onSecondaryContainer = Color(0xFFDCE7FF),
    tertiaryContainer = Color(0xFF3D3520),
    onTertiaryContainer = Color(0xFFF2CE7A),
    outline = Color(0xFF4A5160),
)

private val AppShapes = Shapes(
    extraSmall = RoundedCornerShape(8.dp),
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(14.dp),
    large = RoundedCornerShape(18.dp),
    extraLarge = RoundedCornerShape(24.dp),
)

@Composable
fun StampAlbumTheme(darkTheme: Boolean, content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkColors else LightColors,
        shapes = AppShapes,
        typography = Typography(),
        content = content,
    )
}