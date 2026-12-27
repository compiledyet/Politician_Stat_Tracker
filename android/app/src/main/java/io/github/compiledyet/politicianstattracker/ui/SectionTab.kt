package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.Entry
import io.github.compiledyet.politicianstattracker.Section
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Any profile tab that sections.py describes: choices, some text, and groups of cards. */
@Composable
fun SectionTab(
    app: App, kind: String, person: String, place: String, open: Boolean, onAddKey: () -> Unit,
    search: String = "",
) {
    var data by remember(kind, person) { mutableStateOf<Section?>(null) }
    var picked by rememberSaveable { mutableStateOf(HashMap<String, String>()) }
    val chosen = if (search.isEmpty()) picked else HashMap(picked).apply { put("search", search) }
    var opened by rememberSaveable { mutableStateOf<String?>(null) }
    var filtering by rememberSaveable { mutableStateOf(false) }
    val position = rememberLazyListState()
    val scope = rememberCoroutineScope()
    val jobs by app.downloads.jobs.collectAsState()
    val accessChanges by app.backend.accessChanges.collectAsState()
    val job = data?.let { jobs[it.status.job] }

    fun update(name: String, force: Boolean) = app.downloads.start(name) {
        app.backend.updateSection(kind, person, place, force, it)
    }

    LaunchedEffect(kind, person, open, chosen, job?.revision, accessChanges) {
        if (!open) return@LaunchedEffect
        val read = app.backend.section(kind, person, place, chosen) ?: return@LaunchedEffect
        data = read
        val status = read.status
        if (status.stale && status.needsKey == null && app.downloads.mayStartByItself(status.job)) {
            delay(400) // time to swipe on
            update(status.job, force = false)
        }
    }

    val section = data
    if (section == null) {
        Centered { CircularProgressIndicator() }
        return
    }

    fun choose(name: String, value: String) {
        picked = HashMap(picked).apply { put(name, value) }
        opened = null
        scope.launch { position.scrollToItem(0) }
    }

    val (front, behind) = section.choices.partition { it.front }
    LazyColumn(Modifier.fillMaxSize().testTag(kind), position, PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item(key = "status") {
            Freshness(section.status, job, { update(section.status.job, force = true) },
                { app.downloads.stop(section.status.job) }, onAddKey)
        }
        if (section.senate) item(key = "senate") { SenateCard(app) }
        items(front, key = { "choice ${it.id}" }) { choice ->
            Choice(choice.label, choice.options.map { it.id to it.name }, choice.chosen) {
                choose(choice.id, it)
            }
        }
        if (section.text.isNotEmpty() || behind.isNotEmpty() || section.shares.isNotEmpty()) item(key = "text") {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(section.text, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                if (section.shares.isNotEmpty()) ShareButton(section.shares) {
                    app.backend.shareSection(kind, person, place, chosen, it)
                }
                if (behind.isNotEmpty()) FilterButton(
                    behind.count { it.chosen != it.options.first().id }) { filtering = true }
            }
        }
        section.groups.forEachIndexed { number, group ->
            if (group.title.isNotEmpty()) item(key = "title $number") {
                Text(group.title, Modifier.padding(top = 8.dp).semantics { heading() },
                    style = MaterialTheme.typography.titleMedium)
            }
            items(group.entries, key = Entry::id) { entry ->
                EntryCard(entry, opened == entry.id) {
                    opened = if (opened == entry.id) null else entry.id
                }
            }
            items(group.notes, key = { "note $number $it" }) { Muted(it) }
        }
    }
    if (filtering) FilterSheet({
        behind.forEach { choose(it.id, it.options.first().id) }
    }, { filtering = false }) {
        behind.forEach { choice ->
            Choice(choice.label, choice.options.map { it.id to it.name }, choice.chosen) {
                choose(choice.id, it)
            }
        }
    }
}

@Composable
private fun EntryCard(entry: Entry, open: Boolean, onClick: () -> Unit) {
    val content = @Composable {
        Column(Modifier.padding(12.dp).animateContentSize(), Arrangement.spacedBy(4.dp)) {
            Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(12.dp)) {
                Text(entry.heading, Modifier.weight(1f), style = MaterialTheme.typography.titleSmall)
                if (entry.side.isNotEmpty()) Text(entry.side, fontWeight = FontWeight.Bold)
            }
            if (entry.title.isNotEmpty()) Text(
                entry.title, maxLines = if (open) Int.MAX_VALUE else 2,
                overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyMedium)
            if (entry.detail.isNotEmpty()) Muted(entry.detail)
            if (open) {
                entry.more.forEach { Muted(it) }
                if (entry.url.isNotEmpty()) LinkButton(entry.link, entry.url)
            }
        }
    }
    if (entry.title.isEmpty() && entry.more.isEmpty() && entry.url.isEmpty()) {
        Card(Modifier.fillMaxWidth()) { content() }
    } else Card(onClick, Modifier.fillMaxWidth().semantics {
        stateDescription = if (open) "Expanded" else "Collapsed"
    }) { content() }
}
