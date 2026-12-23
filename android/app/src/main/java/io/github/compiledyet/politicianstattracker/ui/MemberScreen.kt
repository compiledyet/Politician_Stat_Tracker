package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.Profile
import kotlinx.coroutines.launch

private val TABS = listOf("Overview", "Votes")

@Composable
fun MemberScreen(app: App, id: String, onBack: () -> Unit) {
    // A pair, to tell "still reading" from "there is no such member".
    val read by produceState<Pair<Profile?, Boolean>>(null to false, id) {
        value = app.backend.member(id) to true
    }
    val (profile, finished) = read
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        ProfileHeader(profile?.name.orEmpty(), profile?.headline.orEmpty(), onBack)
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
        Portrait(profile.id, profile.name) { app.backend.photo(profile.id) }
        Facts(profile.facts)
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

