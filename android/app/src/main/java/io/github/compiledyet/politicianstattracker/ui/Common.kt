package io.github.compiledyet.politicianstattracker.ui

import android.content.ActivityNotFoundException
import android.content.Intent
import android.widget.Toast
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Clear
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Button
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuAnchorType
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SheetValue
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import io.github.compiledyet.politicianstattracker.Downloads
import io.github.compiledyet.politicianstattracker.R
import io.github.compiledyet.politicianstattracker.Status

@Composable
fun Muted(text: String, modifier: Modifier = Modifier) = Text(
    text, modifier, MaterialTheme.colorScheme.onSurfaceVariant,
    style = MaterialTheme.typography.bodyMedium)

/** A message in the middle of an otherwise empty screen. */
@Composable
fun Message(text: String, modifier: Modifier = Modifier, action: @Composable () -> Unit = {}) {
    Column(
        modifier.fillMaxSize().padding(32.dp),
        Arrangement.spacedBy(16.dp, Alignment.CenterVertically), Alignment.CenterHorizontally,
    ) {
        Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
        action()
    }
}

@Composable
fun FilterButton(active: Int, onClick: () -> Unit) {
    IconButton(onClick) {
        BadgedBox({ if (active > 0) Badge { Text("$active") } }) {
            Icon(painterResource(R.drawable.ic_filter),
                if (active > 0) "Filter and sort, $active in use" else "Filter and sort")
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FilterSheet(
    onReset: () -> Unit, onClose: () -> Unit, content: @Composable ColumnScope.() -> Unit,
) {
    ModalBottomSheet(onClose, sheetState = rememberBottomSheetState(
        SheetValue.Hidden, setOf(SheetValue.Hidden, SheetValue.Expanded))) {
        Column(
            Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 24.dp)
                .padding(bottom = 16.dp).navigationBarsPadding(),
            Arrangement.spacedBy(12.dp),
        ) {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                Text("Filter and sort", style = MaterialTheme.typography.titleLarge)
                TextButton(onReset) { Text("Reset") }
            }
            content()
            Button(onClose, Modifier.fillMaxWidth()) { Text("Done") }
        }
    }
}

/** A labelled drop-down list. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun <T> Choice(label: String, options: List<Pair<T, String>>, chosen: T, onChoose: (T) -> Unit) {
    var open by remember { mutableStateOf(false) }
    ExposedDropdownMenuBox(open, { open = it }) {
        OutlinedTextField(
            options.firstOrNull { it.first == chosen }?.second.orEmpty(), {},
            Modifier.fillMaxWidth().menuAnchor(ExposedDropdownMenuAnchorType.PrimaryNotEditable),
            readOnly = true, singleLine = true, label = { Text(label) },
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(open) },
        )
        DropdownMenu(open, { open = false }, Modifier.exposedDropdownSize(),
            containerColor = MaterialTheme.colorScheme.surfaceContainerHighest) {
            options.forEach { (value, text) ->
                DropdownMenuItem({ Text(text) }, {
                    onChoose(value)
                    open = false
                })
            }
        }
    }
}

@Composable
fun LinkButton(text: String, url: String, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    TextButton({
        try {
            context.startActivity(Intent(Intent.ACTION_VIEW, url.toUri()))
        } catch (_: ActivityNotFoundException) {
            Toast.makeText(context, "No app on this phone opens web pages.", Toast.LENGTH_LONG).show()
        }
    }, modifier) { Text(text) }
}

@Composable
fun Centered(modifier: Modifier = Modifier, content: @Composable () -> Unit) =
    Box(modifier.fillMaxSize(), Alignment.Center) { content() }

private val COUNTS = Regex("""(\d+) of (\d+)""")

/** When the data is from, what is being downloaded, and what went wrong. */
@Composable
fun Freshness(
    status: Status, job: Downloads.Job?, onUpdate: () -> Unit,
    onStop: (() -> Unit)? = null, onAddKey: () -> Unit = {},
) {
    val running = job?.running == true
    Column(Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Muted(listOfNotNull(
                status.asOf?.let { "As of $it." },
                when {
                    running -> "${job.text}…"
                    status.needsKey != null -> status.needsKey
                    job?.problem != null -> job.problem
                    status.asOf == null -> "Not downloaded yet."
                    else -> null
                },
            ).joinToString(" "), Modifier.weight(1f))
            when {
                !running && status.needsKey != null -> TextButton(onAddKey) { Text("Add API key") }
                !running && status.canUpdate -> TextButton(onUpdate) { Text("Update") }
                running && onStop != null -> TextButton(onStop, enabled = !job.stopping) { Text("Stop") }
            }
        }
        if (running) {
            val counts = COUNTS.find(job.text)?.destructured?.toList()?.map(String::toFloat)
            if (counts == null) LinearProgressIndicator(Modifier.fillMaxWidth())
            else LinearProgressIndicator({ counts[0] / counts[1] }, Modifier.fillMaxWidth())
        }
    }
}

@Composable
fun SearchField(
    text: String, hint: String, onChange: (String) -> Unit, modifier: Modifier = Modifier,
    onSearch: KeyboardActions,
) = Box(modifier) {
    // Android 8 focuses the first thing on a new screen. Without this, the keyboard would open.
    Spacer(Modifier.size(1.dp).focusable())
    OutlinedTextField(
        text, onChange, Modifier.fillMaxWidth(),
        singleLine = true,
        placeholder = { Text(hint, maxLines = 1) },
        leadingIcon = { Icon(Icons.Filled.Search, null) },
        trailingIcon = {
            if (text.isNotEmpty()) IconButton({ onChange("") }) {
                Icon(Icons.Filled.Clear, "Clear search")
            }
        },
        keyboardOptions = KeyboardOptions(
            KeyboardCapitalization.Words, autoCorrectEnabled = false, imeAction = ImeAction.Search),
        keyboardActions = onSearch,
    )
}
