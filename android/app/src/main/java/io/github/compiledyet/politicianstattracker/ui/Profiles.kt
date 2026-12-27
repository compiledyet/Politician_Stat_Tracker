package io.github.compiledyet.politicianstattracker.ui

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.PrimaryScrollableTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.compiledyet.politicianstattracker.Fact
import io.github.compiledyet.politicianstattracker.Photo
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private const val PHOTO_SIDE = 800 // pixels; some state photos are far larger

@Composable
fun ProfileHeader(name: String, headline: String, onBack: () -> Unit) {
    Row(Modifier.padding(end = 16.dp, top = 4.dp, bottom = 8.dp)) {
        IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
        Column(Modifier.padding(top = 8.dp)) {
            Text(name, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
            Muted(headline)
        }
    }
}

/**
 * `content` gets a tab's title and whether it is the one the user stopped at. `wanted` is a tab to
 * turn to.
 */
@Composable
fun ProfileTabs(
    titles: List<String>, wanted: Int? = null, content: @Composable (String, Boolean) -> Unit,
) {
    val pager = rememberPagerState { titles.size }
    val scope = rememberCoroutineScope()
    LaunchedEffect(wanted) { wanted?.let { pager.animateScrollToPage(it) } }
    PrimaryScrollableTabRow(pager.targetPage, edgePadding = 0.dp) {
        titles.forEachIndexed { index, title ->
            Tab(pager.targetPage == index, { scope.launch { pager.animateScrollToPage(index) } },
                text = { Text(title) },
                unselectedContentColor = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    HorizontalPager(pager, Modifier.fillMaxSize()) { page ->
        // Only the tab the user stops at loads, so passing by downloads nothing.
        content(titles[page], pager.settledPage == page)
    }
}

@Composable
private fun Facts(facts: List<Fact>) = SelectionContainer {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        facts.forEach { (label, value) ->
            Column {
                Muted(label)
                Text(value)
            }
        }
    }
}

/** The facts go beside the photo when the phone is held sideways, and below it otherwise. */
@Composable
fun PortraitAndFacts(id: String, name: String, facts: List<Fact>, load: suspend () -> Photo) {
    if (sideways()) Row(horizontalArrangement = Arrangement.spacedBy(24.dp)) {
        Portrait(id, name, load)
        Box(Modifier.weight(1f)) { Facts(facts) }
    } else {
        Portrait(id, name, load)
        Facts(facts)
    }
}

@Composable
private fun Portrait(id: String, name: String, load: suspend () -> Photo) {
    val photo by produceState<Pair<ImageBitmap?, String>>(null to "Loading photo…", id) {
        val found = load()
        val image = found.path?.let { withContext(Dispatchers.IO) { readPhoto(it) } }
        value = image to (found.problem ?: "Photo not available right now")
    }
    val (image, text) = photo
    Box(Modifier.width(140.dp).aspectRatio(225f / 275).clip(RoundedCornerShape(8.dp))
        .background(MaterialTheme.colorScheme.surfaceContainerLow), Alignment.Center) {
        if (image != null) Image(image, "Photo of $name", Modifier.fillMaxSize())
        else Text(text, Modifier.padding(8.dp), MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center, style = MaterialTheme.typography.bodySmall)
    }
}

private fun readPhoto(path: String): ImageBitmap? {
    val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(path, options)
    options.inJustDecodeBounds = false
    options.inSampleSize = (maxOf(options.outWidth, options.outHeight) / PHOTO_SIDE).coerceAtLeast(1)
    return BitmapFactory.decodeFile(path, options)?.asImageBitmap()
}
