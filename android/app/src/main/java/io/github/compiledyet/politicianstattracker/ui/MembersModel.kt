package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.Downloads
import io.github.compiledyet.politicianstattracker.Member
import io.github.compiledyet.politicianstattracker.MemberList
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import java.text.Normalizer

enum class Status(val label: String) {
    Current("Current members"), Former("Former members"), Everyone("Everyone")
}

enum class MemberOrder(val label: String, val by: Comparator<Member>) {
    Name("Last name", compareBy { fold(it.sortName) }),
    Party("Party", compareBy({ it.party }, { fold(it.sortName) })),
    Seat("State and seat", compareBy({ it.seat }, { fold(it.sortName) })),
}

data class MemberFilter(
    val chamber: String? = null,
    val party: String? = null,
    val state: String? = null,
    val committee: String? = null,
    val status: Status = Status.Current,
    val order: MemberOrder = MemberOrder.Name,
) {
    val active: Int
        get() = listOf(chamber, party, state, committee).count { it != null } +
            (if (status != Status.Current) 1 else 0) + (if (order != MemberOrder.Name) 1 else 0)
}

/** Lowercase without accents, matching `fold` in the shared Python code. */
fun fold(text: String): String =
    Normalizer.normalize(text, Normalizer.Form.NFKD).replace(ACCENTS, "").lowercase()

private val ACCENTS = Regex("\\p{Mn}+")

fun MemberList.matching(query: String, filter: MemberFilter): List<Member> {
    val words = fold(query).split(' ').filter(String::isNotEmpty)
    val seated = filter.committee?.let { code ->
        committees.firstOrNull { it.code == code }?.members.orEmpty()
    }
    return members.filter { member ->
        (filter.chamber == null || member.chamber == filter.chamber) &&
            (filter.party == null || member.party == filter.party) &&
            (filter.state == null || member.state == filter.state) &&
            (seated == null || member.id in seated) &&
            (filter.status == Status.Everyone ||
                member.current == (filter.status == Status.Current)) &&
            words.all { it in member.search }
    }.sortedWith(filter.order.by)
}

class MembersModel(private val app: App) : ViewModel() {
    var list by mutableStateOf<MemberList?>(null)
        private set
    var broken by mutableStateOf<String?>(null)
        private set
    var download by mutableStateOf<Downloads.Job?>(null)
        private set
    val search = Search("Name, state or seat")
    var filter by mutableStateOf(MemberFilter())
    val shown by derivedStateOf { list?.matching(search.text, filter).orEmpty() }

    init {
        viewModelScope.launch { app.downloads.jobs.collect { download = it[JOB] } }
        viewModelScope.launch {
            app.downloads.jobs.map { it[JOB]?.revision ?: 0 }.distinctUntilChanged()
                .collect { read() }
        }
    }

    private suspend fun read() {
        try {
            list = app.backend.members()
            if (list?.stale == true) refreshIfStale()
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            broken = error.message ?: "The app could not start."
        }
    }

    /** Called whenever the app is opened. With no data at all, always try again. */
    fun appOpened() {
        val list = list ?: return
        viewModelScope.launch {
            if (list.members.isEmpty()) refresh() else read()
        }
    }

    private fun refreshIfStale() {
        if (app.downloads.mayStartByItself(JOB)) refresh()
    }

    fun refresh() = app.downloads.start(JOB) { app.backend.updateMembers(it) }

    suspend fun share(): String? = app.backend.shareMembers(shown)

    private companion object {
        const val JOB = "members"
    }
}
