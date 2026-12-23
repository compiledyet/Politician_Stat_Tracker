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

/** A state or local official. Members of Congress have MemberScreen. */
@Composable
fun OfficialScreen(app: App, place: String, id: String, onBack: () -> Unit) {
    val read by produceState<Pair<OfficialProfile?, Boolean>>(null to false, place, id) {
        value = app.backend.official(place, id) to true
    }
    val (profile, finished) = read
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        ProfileHeader(profile?.name.orEmpty(), profile?.headline.orEmpty(), onBack)
        when {
            profile != null -> Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
                Arrangement.spacedBy(16.dp)) {
                Portrait(profile.id, profile.name) { app.backend.officialPhoto(place, id) }
                Facts(profile.facts)
                if (profile.url.isNotEmpty()) LinkButton("Open the official's page", profile.url)
                Muted(profile.note)
            }
            finished -> Message("This official is no longer in the saved data.")
            else -> Centered { CircularProgressIndicator() }
        }
    }
}
