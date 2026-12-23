package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Clear
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import io.github.compiledyet.politicianstattracker.Member

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CongressScreen(model: MembersModel, onOpen: (String) -> Unit) {
    var filtering by rememberSaveable { mutableStateOf(false) }
    LifecycleResumeEffect(model) {
        model.appOpened()
        onPauseOrDispose {}
    }
    val list = model.list
    val job = model.download
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        SearchBar(model) { filtering = true }
        when {
            model.broken != null -> Message(model.broken!!)
            list == null -> Centered { CircularProgressIndicator() }
            list.members.isEmpty() ->
                if (job?.running == true) Message("Downloading the member list…") {
                    CircularProgressIndicator()
                } else Message(job?.problem ?: "No data yet. Connect to the internet and try again.") {
                    Button(model::refresh) { Text("Download") }
                }
            else -> PullToRefreshBox(job?.running == true, model::refresh, Modifier.fillMaxSize()) {
                Members(model, list.asOf, job?.running == true, job?.problem, onOpen)
            }
        }
    }
    if (filtering && list != null) MemberFilters(model) { filtering = false }
}

@Composable
private fun SearchBar(model: MembersModel, onFilter: () -> Unit) {
    val focus = LocalFocusManager.current
    Row(Modifier.padding(start = 16.dp, end = 4.dp, top = 8.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically) {
        OutlinedTextField(
            model.query, { model.query = it }, Modifier.weight(1f),
            singleLine = true,
            placeholder = { Text("Name, state or seat", maxLines = 1) },
            leadingIcon = { Icon(Icons.Filled.Search, null) },
            trailingIcon = {
                if (model.query.isNotEmpty()) IconButton({ model.query = "" }) {
                    Icon(Icons.Filled.Clear, "Clear search")
                }
            },
            keyboardOptions = KeyboardOptions(
                KeyboardCapitalization.Words, autoCorrectEnabled = false, imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions { focus.clearFocus() },
        )
        FilterButton(model.filter.active, onFilter)
    }
}

@Composable
private fun Members(
    model: MembersModel, asOf: String?, updating: Boolean, problem: String?, onOpen: (String) -> Unit,
) {
    val position = rememberLazyListState()
    // A new search starts at its top. Coming back from a profile keeps the place.
    var lastSearch by rememberSaveable { mutableStateOf("") }
    val search = "${model.query}|${model.filter}"
    LaunchedEffect(search) {
        if (lastSearch.isNotEmpty() && lastSearch != search) position.scrollToItem(0)
        lastSearch = search
    }
    LazyColumn(Modifier.fillMaxSize(), position) {
        item(key = "status") {
            Column(Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) {
                val count = model.shown.size
                Muted("$count member${if (count == 1) "" else "s"}" +
                    (asOf?.let { "  ·  data as of $it" } ?: "") + if (updating) "  ·  updating…" else "")
                if (problem != null && !updating) Muted(problem)
            }
        }
        items(model.shown, key = Member::id) { member ->
            Column(
                Modifier.fillMaxWidth().clickable { onOpen(member.id) }
                    .padding(horizontal = 16.dp, vertical = 12.dp),
            ) {
                Text(member.name, style = MaterialTheme.typography.titleMedium,
                    maxLines = 2, overflow = TextOverflow.Ellipsis)
                Muted("${member.party}  ·  ${member.seat}" + if (member.current) "" else "  ·  former")
            }
            HorizontalDivider()
        }
        if (model.shown.isEmpty()) item(key = "none") {
            Column(Modifier.fillMaxWidth().padding(32.dp),
                horizontalAlignment = Alignment.CenterHorizontally) {
                Muted("No members match.")
                TextButton({
                    model.query = ""
                    model.filter = MemberFilter()
                }) { Text("Clear search and filters") }
            }
        }
    }
}

@Composable
private fun MemberFilters(model: MembersModel, onClose: () -> Unit) {
    val list = model.list ?: return
    val filter = model.filter
    val all: (String) -> Pair<String?, String> = { null to it }
    FilterSheet({ model.filter = MemberFilter() }, onClose) {
        Choice("Chamber", listOf(all("Both chambers"), "House" to "House", "Senate" to "Senate"),
            filter.chamber) { model.filter = filter.copy(chamber = it) }
        Choice("Party", listOf(all("All parties")) +
            list.members.map(Member::party).distinct().sorted().map { it to it },
            filter.party) { model.filter = filter.copy(party = it) }
        Choice("State", listOf(all("All states")) + list.states.map { it.code to it.name },
            filter.state) { model.filter = filter.copy(state = it) }
        Choice("Committee", listOf(all("All committees")) + list.committees.map { it.code to it.name },
            filter.committee) { model.filter = filter.copy(committee = it) }
        Choice("Status", Status.entries.map { it to it.label },
            filter.status) { model.filter = filter.copy(status = it) }
        Choice("Sort by", MemberOrder.entries.map { it to it.label },
            filter.order) { model.filter = filter.copy(order = it) }
    }
}
