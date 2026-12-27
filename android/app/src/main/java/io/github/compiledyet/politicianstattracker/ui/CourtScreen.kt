package io.github.compiledyet.politicianstattracker.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.viewModelScope
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.Court
import io.github.compiledyet.politicianstattracker.Downloads
import io.github.compiledyet.politicianstattracker.OfficialProfile
import io.github.compiledyet.politicianstattracker.PlaceItem
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

private val VIEWS = listOf("Justices", "Rulings")
private val TABS = listOf("Overview", "Votes", "Finances")
private const val RULINGS = "court-rulings"

class CourtModel(private val app: App) : ViewModel() {
    var court by mutableStateOf<Court?>(null)
        private set
    var download by mutableStateOf<Downloads.Job?>(null)
        private set
    val search = Search("Case, docket number or holding")

    init {
        viewModelScope.launch {
            app.downloads.jobs.collect {
                download = it[JOB]
                // The justices are saved first, so show them while their rulings are still read.
                if (court?.justices?.isEmpty() == true && it[JOB]?.text?.startsWith("Reading") == true)
                    court = app.backend.court()
            }
        }
        viewModelScope.launch {
            app.downloads.jobs.map { it[JOB]?.revision ?: 0 }.distinctUntilChanged().drop(1)
                .collect { court = app.backend.court() }
        }
    }

    /** Called whenever the tab is opened. */
    fun opened() {
        viewModelScope.launch {
            val read = app.backend.court()
            court = read
            if (read.status.stale && app.downloads.mayStartByItself(JOB)) refresh()
        }
    }

    fun refresh() = app.downloads.start(JOB) { app.backend.updateSection(RULINGS, "", "", true, it) }

    fun stop() = app.downloads.stop(JOB)

    private companion object {
        const val JOB = "court"
    }
}

@Composable
fun CourtScreen(app: App, model: CourtModel, onOpen: (String) -> Unit) {
    LifecycleResumeEffect(model) {
        model.opened()
        onPauseOrDispose {}
    }
    BackHandler(model.search.open) { model.search.close() }
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        // Searching finds rulings, so it brings their page into view.
        ProfileTabs(VIEWS, if (model.search.open) VIEWS.indexOf("Rulings") else null) { view, open ->
            if (view == "Justices") Justices(model, onOpen)
            else SectionTab(app, RULINGS, "", "", open, {}, model.search.text)
        }
    }
}

@Composable
private fun Justices(model: CourtModel, onOpen: (String) -> Unit) {
    val court = model.court
    if (court == null) {
        Centered { CircularProgressIndicator() }
        return
    }
    LazyColumn(Modifier.fillMaxSize()) {
        item(key = "status") {
            Column(Modifier.padding(16.dp)) {
                Freshness(court.status, model.download, model::refresh, model::stop)
                if (court.status.asOf == null && model.download?.running == true) Muted(
                    "The first download reads about 75 opinions and takes a few minutes.")
            }
        }
        items(court.justices, key = PlaceItem::id) { justice ->
            Column(Modifier.fillMaxWidth().clickable { onOpen(justice.id) }
                .padding(horizontal = 16.dp, vertical = 12.dp)) {
                Text(justice.name, style = MaterialTheme.typography.titleMedium)
                Muted(justice.detail)
            }
            HorizontalDivider()
        }
    }
}

@Composable
fun JusticeScreen(app: App, id: String, onBack: () -> Unit) {
    val read by produceState<Pair<OfficialProfile?, Boolean>>(null to false, id) {
        value = app.backend.justice(id) to true
    }
    val (profile, finished) = read
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        ProfileHeader(profile?.name.orEmpty(), profile?.headline.orEmpty(), onBack)
        when {
            profile == null && !finished -> Centered { CircularProgressIndicator() }
            profile == null -> Message("This justice is no longer in the saved data.")
            else -> ProfileTabs(TABS) { tab, open ->
                if (tab == "Overview") Overview(app, profile)
                else SectionTab(app, "court-${tab.lowercase()}", id, "", open, {})
            }
        }
    }
}

@Composable
private fun Overview(app: App, profile: OfficialProfile) = Column(
    Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
    Arrangement.spacedBy(16.dp),
) {
    PortraitAndFacts(profile.id, profile.name, profile.facts) { app.backend.justicePhoto(profile.id) }
    LinkButton("Open the Court's biographies", profile.url)
}
