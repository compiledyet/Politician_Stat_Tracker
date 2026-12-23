package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import io.github.compiledyet.politicianstattracker.ApiKey
import io.github.compiledyet.politicianstattracker.App
import kotlinx.coroutines.launch

@Composable
fun KeysScreen(app: App, onBack: () -> Unit) {
    val changes by app.backend.accessChanges.collectAsState()
    val keys by produceState(emptyList<ApiKey>(), changes) { value = app.backend.keys() }
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        ProfileHeader("API keys", "Free, and only needed for some tabs", onBack)
        Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp).padding(bottom = 16.dp),
            Arrangement.spacedBy(12.dp)) {
            Text("Some sites only answer apps that send a key. To get one, open the sign-up page, " +
                "enter your name and email there, then paste the key you are sent here.")
            keys.forEach { key(it.id) { KeyEditor(app, it) } }
            Muted("Keys are encrypted by this phone's secure storage. They are left out of backups, " +
                "so you will need to enter them again on a new phone.")
        }
    }
}

@Composable
private fun KeyEditor(app: App, slot: ApiKey) {
    // Not rememberSaveable, which would hand the key to Android unencrypted.
    var typed by remember { mutableStateOf("") }
    var result by remember { mutableStateOf("") }
    var testing by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val focus = LocalFocusManager.current
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), Arrangement.spacedBy(8.dp)) {
            Text(slot.name + if (slot.optional) " (optional)" else "",
                Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
            slot.unlocks.forEach { Muted(it) }
            OutlinedTextField(
                typed, { typed = it }, Modifier.fillMaxWidth(), singleLine = true,
                label = { Text(if (slot.saved) "Paste a new key to replace it" else "Paste your key") },
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password,
                    autoCorrectEnabled = false, imeAction = ImeAction.Done),
            )
            Text(result.ifEmpty {
                when {
                    !slot.saved -> "No key yet."
                    slot.lasting -> "Key saved."
                    else -> "Key kept until the app closes."
                }
            }, Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.bodyMedium)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button({
                    focus.clearFocus()
                    scope.launch {
                        val problem = app.backend.saveKey(slot.id, typed)
                        if (problem == null) typed = ""
                        result = problem.orEmpty()
                    }
                }, enabled = typed.isNotBlank()) { Text("Save") }
                TextButton({
                    testing = true
                    result = "Testing…"
                    scope.launch {
                        result = app.backend.checkKey(slot.id, typed)
                        testing = false
                    }
                }, enabled = !testing && (slot.saved || typed.isNotBlank())) { Text("Test") }
                if (slot.saved) TextButton({
                    scope.launch { result = app.backend.removeKey(slot.id).orEmpty() }
                }) { Text("Remove") }
                LinkButton("Get a free key", slot.signup)
            }
        }
    }
}
