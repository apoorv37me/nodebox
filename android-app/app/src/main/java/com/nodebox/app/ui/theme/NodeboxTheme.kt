package com.nodebox.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import com.nodebox.app.data.model.ReaderThemeMode

data class NodeboxExtendedColors(
    val codeBackground: Color,
    val quoteBackground: Color,
    val subtleBorder: Color,
    val isDark: Boolean
)

val LocalNodeboxColors = staticCompositionLocalOf {
    NodeboxExtendedColors(
        codeBackground = Color(0xFF1A1E24),
        quoteBackground = Color(0xFF17212B),
        subtleBorder = Color(0xFF2B313B),
        isDark = true
    )
}

private val LightColors = lightColorScheme(
    primary = Color(0xFF1D4ED8),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFDBEAFE),
    onPrimaryContainer = Color(0xFF1E3A8A),
    secondary = Color(0xFF0F766E),
    background = Color(0xFFF8FAFC),
    onBackground = Color(0xFF0F172A),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF0F172A),
    surfaceVariant = Color(0xFFF1F5F9),
    onSurfaceVariant = Color(0xFF475569)
)

private val SepiaColors = lightColorScheme(
    primary = Color(0xFF8B4513),
    onPrimary = Color(0xFFFFFBEB),
    primaryContainer = Color(0xFFEDD9B4),
    onPrimaryContainer = Color(0xFF432109),
    secondary = Color(0xFF6B4F2B),
    background = Color(0xFFFBF0D9),
    onBackground = Color(0xFF2B2118),
    surface = Color(0xFFF5E6C8),
    onSurface = Color(0xFF2B2118),
    surfaceVariant = Color(0xFFEBDCB9),
    onSurfaceVariant = Color(0xFF5C4B37)
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF60A5FA),
    onPrimary = Color(0xFF082F49),
    primaryContainer = Color(0xFF1E3A5F),
    onPrimaryContainer = Color(0xFFDBEAFE),
    secondary = Color(0xFF34D399),
    background = Color(0xFF111418),
    onBackground = Color(0xFFE5E7EB),
    surface = Color(0xFF1A1E24),
    onSurface = Color(0xFFE5E7EB),
    surfaceVariant = Color(0xFF232933),
    onSurfaceVariant = Color(0xFF9CA3AF)
)

private val AmoledColors = darkColorScheme(
    primary = Color(0xFF38BDF8),
    onPrimary = Color(0xFF001E2B),
    primaryContainer = Color(0xFF0C2D48),
    onPrimaryContainer = Color(0xFFBAE6FD),
    secondary = Color(0xFF2DD4BF),
    background = Color(0xFF000000),
    onBackground = Color(0xFFF1F5F9),
    surface = Color(0xFF090B0E),
    onSurface = Color(0xFFF1F5F9),
    surfaceVariant = Color(0xFF12161C),
    onSurfaceVariant = Color(0xFF94A3B8)
)

fun tierAccentColor(depthTier: Int, isDark: Boolean): Color = when (depthTier) {
    1 -> if (isDark) Color(0xFF34D399) else Color(0xFF059669) // Overview: Emerald
    2 -> if (isDark) Color(0xFFFBBF24) else Color(0xFFD97706) // Idea: Amber
    3 -> if (isDark) Color(0xFF60A5FA) else Color(0xFF2563EB) // Details: Sky/Blue
    else -> if (isDark) Color(0xFFFB7185) else Color(0xFFE11D48) // Engineering: Rose
}

@Composable
fun NodeboxTheme(
    themeMode: ReaderThemeMode,
    content: @Composable () -> Unit
) {
    val scheme = when (themeMode) {
        ReaderThemeMode.LIGHT -> LightColors
        ReaderThemeMode.SEPIA -> SepiaColors
        ReaderThemeMode.DARK -> DarkColors
        ReaderThemeMode.AMOLED -> AmoledColors
    }
    val extended = when (themeMode) {
        ReaderThemeMode.LIGHT -> NodeboxExtendedColors(
            codeBackground = Color(0xFFF1F5F9),
            quoteBackground = Color(0xFFEFF6FF),
            subtleBorder = Color(0xFFCBD5E1),
            isDark = false
        )
        ReaderThemeMode.SEPIA -> NodeboxExtendedColors(
            codeBackground = Color(0xFFEFE0C0),
            quoteBackground = Color(0xFFF2E3C4),
            subtleBorder = Color(0xFFD5C39E),
            isDark = false
        )
        ReaderThemeMode.DARK -> NodeboxExtendedColors(
            codeBackground = Color(0xFF171B21),
            quoteBackground = Color(0xFF172230),
            subtleBorder = Color(0xFF2E3642),
            isDark = true
        )
        ReaderThemeMode.AMOLED -> NodeboxExtendedColors(
            codeBackground = Color(0xFF0B0E12),
            quoteBackground = Color(0xFF0A1520),
            subtleBorder = Color(0xFF1E2630),
            isDark = true
        )
    }

    CompositionLocalProvider(LocalNodeboxColors provides extended) {
        MaterialTheme(
            colorScheme = scheme,
            content = content
        )
    }
}
