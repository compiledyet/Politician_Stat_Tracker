package io.github.compiledyet.politicianstattracker.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.BottomSheetScaffold
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.SheetValue
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.Surface
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberBottomSheetScaffoldState
import androidx.compose.material3.rememberBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import io.github.compiledyet.politicianstattracker.Legend
import io.github.compiledyet.politicianstattracker.Official
import io.github.compiledyet.politicianstattracker.PlaceItem
import io.github.compiledyet.politicianstattracker.PlaceView
import kotlinx.coroutines.launch

/** Too small to tap on the map of the country, or not on it at all. */
private val BUTTONS = listOf("DC", "PR", "GU", "VI", "AS", "MP")

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MapScreen(
    model: MapModel, onAddKey: () -> Unit, onOpen: (place: String, Official) -> Unit,
) {
    LifecycleResumeEffect(model) {
        model.opened()
        onPauseOrDispose { model.left() }
    }
    val focus = LocalFocusManager.current
    val place = model.place
    BackHandler(place != null && place.trail.size > 1) { model.up() }
    BackHandler(model.search.open) { model.search.close() }
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        val matches = model.matches
        when {
            model.broken != null -> Message(model.broken!!)
            place == null -> Centered { CircularProgressIndicator() }
            matches != null -> Matches(matches) {
                focus.clearFocus()
                model.open(it)
            }
            else -> BoxWithConstraints(Modifier.fillMaxSize()) {
                if (sideways()) Row {
                    MapSide(model, place, Modifier.weight(1f).fillMaxHeight())
                    Surface(Modifier.width(minOf(this@BoxWithConstraints.maxWidth / 2, 360.dp)).fillMaxHeight(),
                        color = MaterialTheme.colorScheme.surfaceContainerLow) {
                        Panel(model, place, onAddKey, onOpen)
                    }
                } else {
                    val sheet = rememberBottomSheetState(SheetValue.PartiallyExpanded,
                        setOf(SheetValue.PartiallyExpanded, SheetValue.Expanded))
                    val scope = rememberCoroutineScope()
                    BackHandler(sheet.currentValue == SheetValue.Expanded) {
                        scope.launch { sheet.partialExpand() }
                    }
                    BottomSheetScaffold(
                        { Panel(model, place, onAddKey, onOpen) },
                        scaffoldState = rememberBottomSheetScaffoldState(sheet),
                        sheetPeekHeight = maxHeight * 0.45f,
                    ) { padding -> MapSide(model, place, Modifier.fillMaxSize().padding(padding)) }
                }
            }
        }
    }
}

@Composable
private fun Matches(matches: List<PlaceItem>, onOpen: (String) -> Unit) {
    if (matches.isEmpty()) Message("No places match.")
    else LazyColumn(Modifier.fillMaxSize()) {
        items(matches, key = PlaceItem::id) { PlaceRow(it, false) { onOpen(it.id) } }
    }
}

/** The way back up, the map, and what the map is still missing. */
@Composable
private fun MapSide(model: MapModel, place: PlaceView, modifier: Modifier) {
    Column(modifier) {
        if (place.trail.size > 1) Trail(place, model::open)
        else LazyRow(contentPadding = PaddingValues(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            items(BUTTONS.mapNotNull { id -> place.inside.find { it.id == id } }, key = PlaceItem::id) {
                SuggestionChip({ model.open(it.id) }, { Text(it.name) })
            }
        }
        Box(Modifier.weight(1f)) {
            model.map?.let { map ->
                MapView(map, place.id, Modifier.fillMaxSize()) { model.open(it) }
            }
            if (place.note.isNotEmpty()) MapNote(model, place)
        }
        model.map?.legend?.let { MapLegend(it) }
    }
}

/** What the map's colours mean. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MapLegend(legend: Legend) {
    Column(Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            legend.items.forEach { item ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(12.dp).background(areaColor(item.color))
                        .border(1.dp, MaterialTheme.colorScheme.outline))
                    Text(item.name, Modifier.padding(start = 6.dp),
                        style = MaterialTheme.typography.labelMedium)
                }
            }
        }
        Text(legend.text, color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun MapNote(model: MapModel, place: PlaceView) {
    val job = place.outlines?.let { model.jobs[it] }
    Surface(Modifier.padding(horizontal = 16.dp), MaterialTheme.shapes.small,
        MaterialTheme.colorScheme.surfaceContainerHigh) {
        Column(Modifier.padding(12.dp)) {
            Muted(when {
                job?.running == true -> "${job.text}…"
                job?.problem != null -> job.problem
                else -> place.note
            })
            if (place.outlines != null && job?.running != true) {
                TextButton({ model.updateOutlines(place.outlines) }) { Text("Download outlines") }
            }
        }
    }
}

@Composable
private fun Trail(place: PlaceView, onOpen: (String) -> Unit) {
    val position = rememberLazyListState()
    LaunchedEffect(place.id) { position.scrollToItem(place.trail.lastIndex) }
    LazyRow(state = position, contentPadding = PaddingValues(horizontal = 4.dp),
        verticalAlignment = Alignment.CenterVertically) {
        itemsIndexed(place.trail) { index, step ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (index > 0) Muted("›")
                if (index < place.trail.lastIndex) TextButton({ onOpen(step.id) }) { Text(step.name) }
                else Text(step.name, Modifier.padding(12.dp),
                    style = MaterialTheme.typography.labelLarge)
            }
        }
    }
}

/** Who represents the place, or what lies in it. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Panel(
    model: MapModel, place: PlaceView, onAddKey: () -> Unit, onOpen: (String, Official) -> Unit,
) {
    val country = place.trail.size == 1
    val inside = country || model.showInside
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.padding(start = 16.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(place.name, Modifier.weight(1f).padding(vertical = 8.dp).semantics { heading() },
                style = MaterialTheme.typography.titleLarge)
            if (!inside && place.officials.isNotEmpty()) ShareButton { model.share(place) }
        }
        if (!country) PrimaryTabRow(if (inside) 1 else 0,
            containerColor = MaterialTheme.colorScheme.surfaceContainerLow) {
            Tab(!inside, { model.showInside = false }, text = { Text("Officials") },
                unselectedContentColor = MaterialTheme.colorScheme.onSurfaceVariant)
            Tab(inside, { model.showInside = true },
                text = { Text("${place.insideKind} (${place.inside.size})") },
                unselectedContentColor = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (inside) Inside(model, place, country) else Officials(model, place, onAddKey, onOpen)
    }
}

@Composable
private fun Inside(model: MapModel, place: PlaceView, country: Boolean) {
    val position = rememberLazyListState()
    LaunchedEffect(place.drawing) {
        position.scrollToItem(place.inside.indexOfFirst { it.id == place.id }.coerceAtLeast(0))
    }
    LazyColumn(Modifier.fillMaxSize(), position) {
        if (country) item {
            Muted("Choose a state to see who represents it.",
                Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
        }
        items(place.inside, key = PlaceItem::id) {
            PlaceRow(it, it.id == place.id) { model.open(it.id) }
        }
        if (place.inside.isEmpty()) item { Muted(place.note, Modifier.padding(16.dp)) }
    }
}

@Composable
private fun PlaceRow(place: PlaceItem, chosen: Boolean, onClick: () -> Unit) {
    Surface(color = if (chosen) MaterialTheme.colorScheme.secondaryContainer
        else MaterialTheme.colorScheme.surface.copy(alpha = 0f)) {
        Column(Modifier.fillMaxWidth().clickable(onClick = onClick).semantics { selected = chosen }
            .padding(horizontal = 16.dp, vertical = 10.dp)) {
            Text(place.name, style = MaterialTheme.typography.titleMedium)
            Muted(place.detail)
        }
    }
    HorizontalDivider()
}

@Composable
private fun Officials(
    model: MapModel, place: PlaceView, onAddKey: () -> Unit, onOpen: (String, Official) -> Unit,
) {
    val job = model.jobs[place.status.job]
    val position = rememberLazyListState()
    LaunchedEffect(place.id) { position.scrollToItem(0) }
    val freshness = @Composable {
        Column(Modifier.padding(horizontal = 16.dp)) {
            Freshness(place.status, job, model::updatePeople)
        }
    }
    // What needs attention goes first. A plain date can wait at the end.
    val urgent = job?.running == true || job?.problem != null || place.status.asOf == null
    LazyColumn(Modifier.fillMaxSize().testTag("officials"), position, PaddingValues(bottom = 16.dp)) {
        // Two keys, or the list would follow the status to its end when a download finishes.
        if (urgent) item(key = "status first") { freshness() }
        place.officials.groupBy(Official::level).forEach { (level, officials) ->
            item(key = level) {
                Text(level, Modifier.padding(start = 16.dp, top = 12.dp, bottom = 4.dp)
                    .semantics { heading() }, MaterialTheme.colorScheme.primary,
                    style = MaterialTheme.typography.titleSmall)
            }
            items(officials, key = Official::id) { OfficialRow(it) { onOpen(place.id, it) } }
        }
        item(key = "notes") {
            Column(Modifier.padding(16.dp), Arrangement.spacedBy(8.dp)) {
                place.notes.forEach { Muted(it) }
                model.leaderNews?.let { Muted(it) }
                if (place.offerKey) {
                    Muted("CivicGrid, an optional free service, lists more mayors and town leaders.")
                    TextButton(onAddKey) { Text("Add a CivicGrid key") }
                }
            }
        }
        if (!urgent) item(key = "status last") { freshness() }
    }
}

@Composable
private fun OfficialRow(official: Official, onClick: () -> Unit) {
    Column(Modifier.fillMaxWidth().clickable(onClick = onClick)
        .padding(horizontal = 16.dp, vertical = 10.dp)) {
        Text((if (official.ended) "⚠ " else "") + official.name,
            style = MaterialTheme.typography.titleMedium)
        val district = official.district
        Muted(listOf(official.office,
            if (district.firstOrNull()?.isDigit() == true) "District $district" else district,
            official.party).filter(String::isNotEmpty).joinToString("  ·  "))
    }
    HorizontalDivider()
}
