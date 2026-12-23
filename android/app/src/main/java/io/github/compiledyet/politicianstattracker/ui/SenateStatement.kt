package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.compiledyet.politicianstattracker.App
import kotlinx.coroutines.launch

private const val SENATE_SITE = "https://efdsearch.senate.gov/search/home/"

/** The Senate lets visitors search its reports only after they agree to its own statement. */
@Composable
fun SenateCard(app: App) {
    var news by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var statement by rememberSaveable { mutableStateOf<String?>(null) }
    var agreement by rememberSaveable { mutableStateOf("") }
    val scope = rememberCoroutineScope()

    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), Arrangement.spacedBy(8.dp)) {
            Text(news.ifEmpty {
                "Senate reports can be downloaded after you agree to the Senate site's statement on " +
                    "how they may be used."
            }, Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            FlowRow {
                TextButton({
                    busy = true
                    news = "Fetching the statement…"
                    scope.launch {
                        val offer = app.backend.senateStatement()
                        news = offer.problem.orEmpty()
                        agreement = offer.agreement
                        statement = offer.statement.ifEmpty { null }
                        busy = false
                    }
                }, enabled = !busy) { Text("Read the statement") }
                LinkButton("Open the Senate site", SENATE_SITE)
            }
        }
    }
    statement?.let { text ->
        StatementDialog(text, agreement, {
            statement = null
            news = "The statement was not agreed to, so no Senate reports were downloaded."
        }) {
            statement = null
            busy = true
            news = "Sending your agreement…"
            scope.launch {
                news = app.backend.agreeToSenate().orEmpty()
                busy = false
            }
        }
    }
}

/** Nothing is ticked in advance. */
@Composable
private fun StatementDialog(
    statement: String, agreement: String, onCancel: () -> Unit, onAgree: () -> Unit,
) {
    var agreed by rememberSaveable { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onCancel,
        title = { Text("Senate financial disclosure site") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), Arrangement.spacedBy(12.dp)) {
                Text("The Senate requires each visitor to agree to this before searching. Your " +
                    "agreement lasts until the app closes.")
                Text(statement)
                Row(Modifier.toggleable(agreed, role = Role.Checkbox) { agreed = it }
                    .padding(vertical = 8.dp), Arrangement.spacedBy(12.dp),
                    Alignment.CenterVertically) {
                    Checkbox(agreed, null)
                    Text(agreement)
                }
            }
        },
        confirmButton = { TextButton(onAgree, enabled = agreed) { Text("Agree and continue") } },
        dismissButton = { TextButton(onCancel) { Text("Cancel") } },
    )
}
