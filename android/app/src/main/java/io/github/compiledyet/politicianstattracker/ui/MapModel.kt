package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.Downloads
import io.github.compiledyet.politicianstattracker.PlaceItem
import io.github.compiledyet.politicianstattracker.PlaceView
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/** Where the Map tab is, and what it found there. */
class MapModel(private val app: App, private val saved: SavedStateHandle) : ViewModel() {
    var place by mutableStateOf<PlaceView?>(null)
        private set
    var map by mutableStateOf<MapShapes?>(null)
        private set
    var broken by mutableStateOf<String?>(null)
        private set
    var jobs by mutableStateOf<Map<String, Downloads.Job>>(emptyMap())
        private set
    val search = Search("State, county or town", ::find)
    /** Null while there is no search. */
    var matches by mutableStateOf<List<PlaceItem>?>(null)
        private set
    /** Whether the panel lists the places inside, not the officials. */
    var showInside by mutableStateOf(false)

    private var reading: Job? = null
    private var searching: Job? = null
    private var visible = false

    init {
        viewModelScope.launch { app.downloads.jobs.collect { jobs = it } }
        viewModelScope.launch {
            app.backend.accessChanges.drop(1).collect { read(saved[PLACE] ?: "") }
        }
        viewModelScope.launch {
            // Any finished download can change what is shown here.
            app.downloads.jobs
                .map { all -> all.filterKeys { it in WATCHED || it.startsWith(OUTLINES) }
                    .mapValues { it.value.revision } }
                .distinctUntilChanged().collect { read(saved[PLACE] ?: "") }
        }
    }

    /** Called whenever the tab comes on screen. */
    fun opened() {
        visible = true
        if (place != null) read(saved[PLACE] ?: "")
    }

    fun left() {
        visible = false
    }

    fun open(id: String) {
        search.close()
        showInside = false
        read(id)
    }

    /** One step towards the whole country. False when already there. */
    fun up(): Boolean {
        val trail = place?.trail ?: return false
        if (trail.size < 2) return false
        open(trail[trail.size - 2].id)
        return true
    }

    /** What to say about asking CivicGrid, if anything. */
    val leaderNews: String?
        get() = jobs[LEADER]?.takeIf { place?.askLeader == true }
            ?.let { if (it.running) "${it.text}…" else it.problem }

    private fun read(id: String) {
        reading?.cancel()
        reading = viewModelScope.launch {
            try {
                val found = app.backend.place(id, saved[COUNTY] ?: "") ?: return@launch
                if (map?.name != found.drawing) map = MapShapes(app.backend.drawing(found.drawing))
                saved[PLACE] = found.id
                saved[COUNTY] = found.county
                place = found
                if (visible) downloadMissing(found)
                if (visible && found.askLeader && app.downloads.mayStartByItself(LEADER)) {
                    delay(600) // so that passing through towns uses none of the day's requests
                    app.downloads.start(LEADER) { app.backend.updateLeader(found.id, it) }
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                broken = error.message ?: "The map could not be opened."
            }
        }
    }

    /** What the keyboard's search button does. */
    fun openFirstMatch() {
        matches?.firstOrNull()?.let { open(it.id) }
    }

    private fun find(text: String) {
        searching?.cancel()
        if (text.isBlank()) {
            matches = null
            return
        }
        searching = viewModelScope.launch {
            delay(150) // until typing pauses
            matches = app.backend.searchPlaces(text)
        }
    }

    suspend fun share(place: PlaceView): String? = app.backend.shareOfficials(place.id)

    // Downloads

    private fun downloadMissing(place: PlaceView) {
        if (place.status.stale && app.downloads.mayStartByItself(PEOPLE)) updatePeople()
        place.outlines?.let { if (app.downloads.mayStartByItself(it)) updateOutlines(it) }
    }

    fun updatePeople() = app.downloads.start(PEOPLE) { app.backend.updatePeople(it) }

    fun updateOutlines(job: String) = app.downloads.start(job) {
        app.backend.updateOutlines(job.removePrefix(OUTLINES), it)
    }

    private companion object {
        const val PLACE = "place"
        const val COUNTY = "county"
        const val PEOPLE = "people"
        const val LEADER = "leader"
        const val OUTLINES = "outlines:"
        val WATCHED = setOf(PEOPLE, LEADER, "members")
    }
}
