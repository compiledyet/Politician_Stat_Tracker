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
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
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
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.Profile
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val TABS = listOf("Overview", "Votes")

@Composable
fun MemberScreen(app: App, id: String, onBack: () -> Unit) {
    // A pair, to tell "still reading" from "there is no such member".
    val read by produceState<Pair<Profile?, Boolean>>(null to false, id) {
        value = app.backend.member(id) to true
    }
    val (profile, finished) = read
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        Row(Modifier.padding(end = 16.dp, top = 4.dp, bottom = 8.dp)) {
            IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
            Column(Modifier.padding(top = 8.dp)) {
                Text(profile?.name.orEmpty(), Modifier.semantics { heading() },
                    style = MaterialTheme.typography.titleLarge)
                Muted(profile?.headline.orEmpty())
            }
        }
        when {
            profile != null -> Tabs(app, profile)
            finished -> Message("This member is not in the saved data.")
            else -> Centered { CircularProgressIndicator() }
        }
    }
}

@Composable
private fun Tabs(app: App, profile: Profile) {
    val pager = rememberPagerState { TABS.size }
    val scope = rememberCoroutineScope()
    PrimaryTabRow(pager.targetPage) {
        TABS.forEachIndexed { index, title ->
            Tab(pager.targetPage == index, { scope.launch { pager.animateScrollToPage(index) } },
                text = { Text(title) },
                unselectedContentColor = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    HorizontalPager(pager, Modifier.fillMaxSize()) { page ->
        when (TABS[page]) {
            "Overview" -> Overview(app, profile)
            // Only the tab you stop at loads, so passing by downloads nothing.
            "Votes" -> VotesTab(app, profile.id, open = pager.settledPage == page)
        }
    }
}

@Composable
private fun Overview(app: App, profile: Profile) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        Arrangement.spacedBy(16.dp)) {
        Portrait(app, profile)
        SelectionContainer {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                profile.facts.forEach { (label, value) ->
                    Column {
                        Muted(label)
                        Text(value)
                    }
                }
            }
        }
        Text("Service history", Modifier.padding(top = 8.dp).semantics { heading() },
            style = MaterialTheme.typography.titleMedium)
        profile.terms.forEach { term ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(12.dp)) {
                    Text("${term.chamber}  ·  ${term.seat}")
                    Muted("${term.start} to ${term.end}" +
                        if (term.party.isEmpty()) "" else "  ·  ${term.party}")
                }
            }
        }
    }
}

@Composable
private fun Portrait(app: App, profile: Profile) {
    val photo by produceState<Pair<ImageBitmap?, String>>(null to "Loading photo…", profile.id) {
        val found = app.backend.photo(profile.id)
        val image = found.path?.let { path ->
            withContext(Dispatchers.IO) { BitmapFactory.decodeFile(path) }?.asImageBitmap()
        }
        value = image to (found.problem ?: "Photo not available right now")
    }
    val (image, text) = photo
    val shape = RoundedCornerShape(8.dp)
    Box(Modifier.width(140.dp).aspectRatio(225f / 275).clip(shape)
        .background(MaterialTheme.colorScheme.surfaceContainerLow), Alignment.Center) {
        if (image != null) Image(image, "Photo of ${profile.name}", Modifier.fillMaxSize())
        else Text(text, Modifier.padding(8.dp), MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center, style = MaterialTheme.typography.bodySmall)
    }
}
