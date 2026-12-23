package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.OfficialProfile

private val TABS = listOf("Overview", "Bills", "Committees")

/** A state or local official. Members of Congress have MemberScreen. */
@Composable
fun OfficialScreen(
    app: App, place: String, id: String, onAddKey: () -> Unit, onBack: () -> Unit,
) {
    val read by produceState<Pair<OfficialProfile?, Boolean>>(null to false, place, id) {
        value = app.backend.official(place, id) to true
    }
    val (profile, finished) = read
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        ProfileHeader(profile?.name.orEmpty(), profile?.headline.orEmpty(), onBack)
        when {
            profile == null && !finished -> Centered { CircularProgressIndicator() }
            profile == null -> Message("This official is no longer in the saved data.")
            profile.legislator -> ProfileTabs(TABS) { tab, open ->
                if (tab == "Overview") Overview(app, place, profile)
                else SectionTab(app, "state-${tab.lowercase()}", id, place, open, onAddKey)
            }
            else -> Overview(app, place, profile)
        }
    }
}

@Composable
private fun Overview(app: App, place: String, profile: OfficialProfile) = Column(
    Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
    Arrangement.spacedBy(16.dp),
) {
    PortraitAndFacts(profile.id, profile.name, profile.facts) {
        app.backend.officialPhoto(place, profile.id)
    }
    if (profile.url.isNotEmpty()) LinkButton("Open the official's page", profile.url)
    Muted(profile.note)
}
