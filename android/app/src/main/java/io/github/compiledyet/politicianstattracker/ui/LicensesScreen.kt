package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.License
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
fun LicensesScreen(app: App, onBack: () -> Unit) {
    var opened by rememberSaveable { mutableStateOf<String?>(null) }
    val all by produceState(emptyList<License>()) {
        value = (bundled(app) + app.backend.licenses()).sortedBy { it.name.lowercase() }
    }
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        ProfileHeader("Licenses", "Of the open-source software in this app", onBack)
        LazyColumn(Modifier.fillMaxSize().testTag("licenses")) {
            items(all, key = License::name) { license ->
                val open = opened == license.name
                Column(Modifier.fillMaxWidth()
                    .clickable { opened = if (open) null else license.name }
                    .semantics { stateDescription = if (open) "Expanded" else "Collapsed" }
                    .padding(16.dp), Arrangement.spacedBy(12.dp)) {
                    Text(license.name, style = MaterialTheme.typography.titleMedium)
                    if (open) Text(license.text, style = MaterialTheme.typography.bodySmall)
                }
                HorizontalDivider()
            }
        }
    }
}

/** For the software that is not a Python library, a file named after it in assets/licenses. */
private suspend fun bundled(app: App): List<License> = withContext(Dispatchers.IO) {
    app.assets.list("licenses").orEmpty().map { file ->
        License(file.removeSuffix(".txt"),
            app.assets.open("licenses/$file").bufferedReader().use { it.readText() })
    }
}
