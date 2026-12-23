package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

/** The desktop app's colours. Parties have none, so that no colour looks like a judgement. */
private val Colours = darkColorScheme(
    primary = Color(0xFF7DBDF0),
    onPrimary = Color(0xFF0C2A40),
    primaryContainer = Color(0xFF235A86),
    onPrimaryContainer = Color(0xFFFFFFFF),
    secondary = Color(0xFFAAB3C0),
    onSecondary = Color(0xFF14171C),
    secondaryContainer = Color(0xFF2B5F8A),
    onSecondaryContainer = Color(0xFFFFFFFF),
    background = Color(0xFF14171C),
    onBackground = Color(0xFFE6E8EB),
    surface = Color(0xFF14171C),
    onSurface = Color(0xFFE6E8EB),
    surfaceVariant = Color(0xFF222832),
    onSurfaceVariant = Color(0xFFAAB3C0),
    surfaceContainerLowest = Color(0xFF101317),
    surfaceContainerLow = Color(0xFF1A1E25),
    surfaceContainer = Color(0xFF1B1F26),
    surfaceContainerHigh = Color(0xFF222832),
    surfaceContainerHighest = Color(0xFF262D37),
    outline = Color(0xFF7D8794),
    outlineVariant = Color(0xFF2C333D),
)

@Composable
fun AppTheme(content: @Composable () -> Unit) =
    MaterialTheme(colorScheme = Colours) { Surface(content = content) }
