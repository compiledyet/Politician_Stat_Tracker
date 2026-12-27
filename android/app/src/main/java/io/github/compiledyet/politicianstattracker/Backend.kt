package io.github.compiledyet.politicianstattracker

import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** The shared Python code, reached through bridge.py. Each function there matches one here. */
class Backend(private val app: App) {
    private val json = Json { ignoreUnknownKeys = true }

    // Starting Python takes a moment, so it happens once and off the main thread.
    private val bridge = app.scope.async(Dispatchers.IO, CoroutineStart.LAZY) {
        if (!Python.isStarted()) Python.start(AndroidPlatform(app))
        val module = Python.getInstance().getModule("bridge")
        module.callAttr("start", app.filesDir.path, KeyVault(app))?.let { throw BackendError(it.toString()) }
        module
    }

    fun warmUp() {
        bridge.start()
    }

    private suspend fun call(name: String, vararg arguments: Any): PyObject? {
        val module = bridge.await()
        return withContext(Dispatchers.IO) { module.callAttr(name, *arguments) }
    }

    private suspend inline fun <reified T> read(name: String, vararg arguments: Any): T? =
        call(name, *arguments)?.let { text ->
            withContext(Dispatchers.Default) { json.decodeFromString<T>(text.toString()) }
        }

    suspend fun members(): MemberList = read("members")!!
    suspend fun member(id: String): Profile? = read("member", id)
    suspend fun photo(id: String): Photo = read("photo", id)!!
    suspend fun votes(id: String): VoteList? = read("member_votes", id)

    /** The whole country if `id` is empty. `county` is the one shown before. */
    suspend fun place(id: String, county: String): PlaceView? = read("place", id, county)
    suspend fun drawing(name: String): Drawing = read("drawing", name)!!
    suspend fun searchPlaces(text: String): List<PlaceItem> = read("search_places", text)!!
    suspend fun official(place: String, id: String): OfficialProfile? = read("official", place, id)
    suspend fun court(): Court = read("court_members")!!
    suspend fun justice(id: String): OfficialProfile? = read("justice", id)
    suspend fun justicePhoto(id: String): Photo = read("justice_photo", id)!!
    suspend fun officialPhoto(place: String, id: String): Photo = read("official_photo", place, id)!!

    /** `place` is empty for members of Congress. */
    suspend fun section(
        kind: String, person: String, place: String, chosen: Map<String, String>,
    ): Section? = read("section", kind, person, place, json.encodeToString(chosen))

    // CSV files. Each answers with the path of a new file.

    suspend fun shareSection(
        kind: String, person: String, place: String, chosen: Map<String, String>, list: String,
    ): String? = call(
        "share_section", kind, person, place, json.encodeToString(chosen), list)?.toString()

    suspend fun shareVotes(id: String, votes: List<Vote>): String? =
        call("share_votes", id, json.encodeToString(votes.map(Vote::id)))?.toString()

    suspend fun shareMembers(members: List<Member>): String? =
        call("share_members", json.encodeToString(members.map(Member::id)))?.toString()

    suspend fun shareOfficials(place: String): String? = call("share_officials", place)?.toString()

    suspend fun licenses(): List<License> = read("licenses")!!

    // The Senate disclosure site

    suspend fun senateStatement(): Statement = read("senate_statement")!!

    /** Only after the user has agreed to the statement. */
    suspend fun agreeToSenate(): String? = changeAccess("agree_to_senate")

    // API keys. They go into Python but never come back out.

    private val changes = MutableStateFlow(0)

    /** Goes up when a key is saved or removed, or the Senate's statement is agreed to. */
    val accessChanges: StateFlow<Int> = changes.asStateFlow()

    suspend fun keys(): List<ApiKey> = read("keys")!!
    suspend fun checkKey(id: String, typed: String): String = call("check_key", id, typed).toString()
    suspend fun saveKey(id: String, typed: String): String? = changeAccess("save_key", id, typed)
    suspend fun removeKey(id: String): String? = changeAccess("remove_key", id)

    private suspend fun changeAccess(name: String, vararg arguments: Any): String? {
        val problem = call(name, *arguments)?.toString()
        app.downloads.forgetProblems() // a rejected key may be why they failed
        changes.update { it + 1 }
        return problem
    }

    /** Downloads return a problem to show, or null when all went well. */
    suspend fun updateMembers(progress: Progress): String? =
        call("update_members", progress)?.toString()

    suspend fun updatePeople(progress: Progress): String? =
        call("update_people", progress)?.toString()

    suspend fun updateOutlines(state: String, progress: Progress): String? =
        call("update_outlines", state, progress)?.toString()

    suspend fun updateLeader(place: String, progress: Progress): String? =
        call("update_leader", place, progress)?.toString()

    suspend fun updateSection(
        kind: String, person: String, place: String, force: Boolean, progress: Progress,
    ): String? = call("update_section", kind, person, place, force, progress)?.toString()

    suspend fun updateVotes(id: String, progress: Progress): String? =
        call("update_votes", id, progress)?.toString()
}

class BackendError(message: String) : Exception(message)

/** Called from Python. Answering false stops the download. */
fun interface Progress {
    fun report(text: String): Boolean
}

@Serializable
data class MemberList(
    val asOf: String?,
    val stale: Boolean,
    val states: List<UsState>,
    val committees: List<Committee>,
    val members: List<Member>,
)

@Serializable
data class UsState(val code: String, val name: String)

@Serializable
data class Committee(val code: String, val name: String, val members: Set<String>)

@Serializable
data class Member(
    val id: String,
    val name: String,
    val sortName: String,
    val party: String,
    val seat: String,
    val chamber: String,
    val state: String,
    val current: Boolean,
    val search: String,
)

@Serializable
data class Profile(
    val id: String,
    val name: String,
    val headline: String,
    val facts: List<Fact>,
    val terms: List<Term>,
)

@Serializable
data class Fact(val label: String, val value: String)

@Serializable
data class Term(
    val start: String, val end: String, val chamber: String, val seat: String, val party: String,
)

@Serializable
data class Photo(val path: String? = null, val problem: String? = null)

/** How fresh a tab's data is, and the download that would update it. */
@Serializable
data class Status(
    val asOf: String?,
    val stale: Boolean,
    val job: String,
    val long: Boolean = false,
    /** False while the user has to agree to something first. */
    val canUpdate: Boolean = true,
    /** Why a key is needed, while it is missing. */
    val needsKey: String? = null,
)

@Serializable
data class VoteList(val status: Status, val summary: String, val votes: List<Vote>)

@Serializable
data class Vote(
    val id: String,
    val day: String,
    val chamber: String,
    val number: Int,
    val issue: String,
    val question: String,
    val title: String,
    val result: String,
    val passage: Boolean,
    val url: String,
    val cast: String,
    val answer: String,
)

@Serializable
data class PlaceItem(val id: String, val name: String, val detail: String)

@Serializable
data class Step(val id: String, val name: String)

@Serializable
data class PlaceView(
    val id: String,
    val name: String,
    val level: String,
    val county: String,
    val trail: List<Step>,
    val insideKind: String,
    val inside: List<PlaceItem>,
    /** Names the map to draw. Several places share one, such as the towns of a county. */
    val drawing: String,
    val note: String,
    /** The download that would add missing town outlines. */
    val outlines: String?,
    val officials: List<Official>,
    val notes: List<String>,
    /** Whether CivicGrid should be asked who leads this town, or could be if there were a key. */
    val askLeader: Boolean,
    val offerKey: Boolean,
    val status: Status,
)

@Serializable
data class Official(
    val id: String,
    val name: String,
    val office: String,
    val district: String,
    val party: String,
    val level: String,
    val ended: Boolean,
    val member: Boolean,
)

@Serializable
data class OfficialProfile(
    val id: String,
    val name: String,
    val headline: String,
    val facts: List<Fact>,
    val note: String,
    val url: String,
    val legislator: Boolean,
)

/** Rings are flat lists of x, y, x, y. Later areas lie on top of earlier ones. */
@Serializable
data class Drawing(
    val name: String,
    val width: Int,
    val height: Int,
    val backdrop: List<List<Int>>,
    val areas: List<AreaShape>,
    /** What the colours mean, on maps that have them. */
    val legend: Legend?,
)

@Serializable
data class AreaShape(
    val id: String, val name: String, val rings: List<List<Int>>,
    /** Of the party that won here, as #RRGGBB, or empty. */
    val color: String,
)

@Serializable
data class Legend(val text: String, val items: List<LegendItem>)

@Serializable
data class LegendItem(val name: String, val color: String)

@Serializable
data class ApiKey(
    val id: String,
    val name: String,
    val optional: Boolean,
    val unlocks: List<String>,
    val saved: Boolean,
    val lasting: Boolean,
    val signup: String,
)

/** A profile tab as sections.py describes it. */
@Serializable
data class Section(
    val status: Status,
    val choices: List<SectionChoice>,
    val text: String,
    val groups: List<EntryGroup>,
    /** The lists that can be shared as CSV files. */
    val shares: List<String>,
    /** Whether the Senate's statement has to be agreed to before downloading. */
    val senate: Boolean = false,
)

@Serializable
data class Court(val status: Status, val justices: List<PlaceItem>)

@Serializable
data class Statement(
    val statement: String = "", val agreement: String = "", val problem: String? = null,
)

@Serializable
data class License(val name: String, val text: String)

@Serializable
data class SectionChoice(
    val id: String, val label: String, val options: List<Step>, val chosen: String, val front: Boolean,
)

@Serializable
data class EntryGroup(val title: String, val notes: List<String>, val entries: List<Entry>)

@Serializable
data class Entry(
    val id: String,
    val heading: String,
    val side: String,
    val title: String,
    val detail: String,
    val more: List<String>,
    val url: String,
    val link: String,
)
