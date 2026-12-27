package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.compiledyet.politicianstattracker.BuildConfig

private const val PROJECT = "https://github.com/compiledyet/Politician_Stat_Tracker"

@Composable
fun SettingsScreen(onKeys: () -> Unit, onLicenses: () -> Unit) {
    Column(Modifier.fillMaxSize().statusBarsPadding().verticalScroll(rememberScrollState())
        .padding(16.dp), Arrangement.spacedBy(12.dp)) {
        Text("Settings", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
        Section("API keys")
        Muted("Bills, committee activity, donors and some mayors need a free key.")
        OutlinedButton(onKeys) { Text("Add or change keys") }
        Section("Version")
        Text(BuildConfig.VERSION_NAME + if (BuildConfig.DEBUG) " (test version)" else "")
        Muted("The app does not check for updates. New versions are on the releases page.")
        LinkButton("Open the releases page", "$PROJECT/releases")
        Section("About")
        Text("Public data about members of the U.S. Congress, the Supreme Court, state officials and mayors. Not affiliated with any government " +
            "body, party or campaign.")
        Text("The data comes from third parties and can be late, incomplete or wrong. Check the " +
            "original source before relying on it.")
        Text("Sources: the congress-legislators project (public domain, CC0), the House Clerk, " +
            "the U.S. Senate and both chambers' financial disclosure sites. State officials and mayors are from Open States (public domain). Maps " +
            "are from the U.S. Census Bureau. Election results of 2026 are from Call the Map " +
            "(callthemap.com/results, CC BY 4.0), partly compiled by civicAPI (civicapi.org) and " +
            "Wikipedia; town results also from OpenElections (openelections.net) and the Minnesota " +
            "Secretary of State; reduced here to the winner and shares. With a key: Congress.gov, OpenFEC, Open States and " +
            "CivicGrid.")
        Text("Supreme Court justices, opinions and photos are from supremecourt.gov. The app reads the " +
            "votes from the opinions. Justices' financial reports are from copies posted by Fix the " +
            "Court (fixthecourt.com).")
        Text("Photos of members are official portraits from the unitedstates/images project (public " +
            "domain), the House Clerk and the Biographical Directory. Photos of state officials come " +
            "from the address in their Open States record.")
        Text("Federal law restricts commercial use of campaign donor records and of members' and justices' " +
            "financial disclosure reports.")
        LinkButton("Open the project page", PROJECT)
        TextButton(onLicenses) { Text("Open-source licenses") }
    }
}

@Composable
private fun Section(title: String) = Text(title,
    Modifier.padding(top = 8.dp).semantics { heading() }, MaterialTheme.colorScheme.primary,
    style = MaterialTheme.typography.titleMedium)
