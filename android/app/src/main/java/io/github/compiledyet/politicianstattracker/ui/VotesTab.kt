package io.github.compiledyet.politicianstattracker.ui

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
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
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.Downloads
import io.github.compiledyet.politicianstattracker.Status
import io.github.compiledyet.politicianstattracker.Vote
import io.github.compiledyet.politicianstattracker.VoteList
import kotlinx.coroutines.delay

private val ANSWERS = listOf(
    null to "Any answer", "yes" to "Yea / Aye", "no" to "Nay / No", "present" to "Present",
    "absent" to "Not Voting")

private val ORDERS = listOf("new" to "Newest first", "old" to "Oldest first", "bill" to "Bill")

fun VoteList.shown(passageOnly: Boolean, answer: String?, order: String): List<Vote> {
    val found = votes.filter {
        (!passageOnly || it.passage) && (answer == null || it.answer == answer)
    }
    return when (order) {
        "old" -> found.reversed()
        "bill" -> found.sortedWith(compareBy({ it.issue.isEmpty() }, { it.issue.takeWhile { c -> !c.isDigit() } },
            { it.issue.filter(Char::isDigit).toLongOrNull() ?: 0 }))
        else -> found
    }
}

@Composable
fun VotesTab(app: App, id: String, open: Boolean) {
    var data by remember(id) { mutableStateOf<VoteList?>(null) }
    var passageOnly by rememberSaveable { mutableStateOf(false) }
    var answer by rememberSaveable { mutableStateOf<String?>(null) }
    var order by rememberSaveable { mutableStateOf("new") }
    var filtering by rememberSaveable { mutableStateOf(false) }
    var opened by rememberSaveable { mutableStateOf<String?>(null) }

    val jobs by app.downloads.jobs.collectAsState()
    val job = data?.let { jobs[it.status.job] }

    fun start(status: Status) =
        app.downloads.start(status.job, status.long) { app.backend.updateVotes(id, it) }

    val askToNotify = rememberLauncherForActivityResult(RequestPermission()) {
        data?.let { start(it.status) } // whatever the answer, the download works
    }

    fun update(status: Status) {
        if (status.long && Build.VERSION.SDK_INT >= 33) {
            askToNotify.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else start(status)
    }

    LaunchedEffect(id, open, job?.revision) {
        if (!open) return@LaunchedEffect
        val read = app.backend.votes(id) ?: return@LaunchedEffect
        val first = data == null
        data = read
        if (first && read.status.stale && app.downloads.mayStartByItself(read.status.job)) {
            delay(400) // time to swipe on
            update(read.status)
        }
    }

    val votes = data
    if (votes == null) {
        Centered { CircularProgressIndicator() }
        return
    }
    val shown = remember(votes, passageOnly, answer, order) {
        votes.shown(passageOnly, answer, order)
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item(key = "status") {
            Freshness(votes.status, job, { update(votes.status) }) {
                app.downloads.stop(votes.status.job)
            }
        }
        item(key = "summary") {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(votes.summary, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                FilterButton(listOf(passageOnly, answer != null, order != "new").count { it }) {
                    filtering = true
                }
            }
        }
        items(shown, key = Vote::id) { vote ->
            VoteCard(vote, opened == vote.id) { opened = if (opened == vote.id) null else vote.id }
        }
        if (shown.isEmpty() && votes.votes.isNotEmpty()) item(key = "none") {
            Muted("No votes match the filters.")
        }
    }
    if (filtering) FilterSheet({
        passageOnly = false
        answer = null
        order = "new"
    }, { filtering = false }) {
        Choice("Kind of vote", listOf(false to "All roll-call votes", true to "Final passage of bills"),
            passageOnly) { passageOnly = it }
        Choice("How they voted", ANSWERS, answer) { answer = it }
        Choice("Sort by", ORDERS, order) { order = it }
    }
}

private val COUNTS = Regex("""(\d+) of (\d+)""")

/** When the data is from, what is being downloaded, and what went wrong. */
@Composable
private fun Freshness(
    status: Status, job: Downloads.Job?, onUpdate: () -> Unit, onStop: () -> Unit,
) {
    val running = job?.running == true
    Column(Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Muted(listOfNotNull(
                status.asOf?.let { "As of $it." },
                when {
                    running -> "${job.text}…"
                    job?.problem != null -> job.problem
                    status.asOf == null -> "Not downloaded yet."
                    else -> null
                },
            ).joinToString(" "), Modifier.weight(1f))
            if (running) TextButton(onStop, enabled = !job.stopping) { Text("Stop") }
            else TextButton(onUpdate) { Text("Update") }
        }
        if (running) {
            val counts = COUNTS.find(job.text)?.destructured?.toList()?.map(String::toFloat)
            if (counts == null) LinearProgressIndicator(Modifier.fillMaxWidth())
            else LinearProgressIndicator({ counts[0] / counts[1] }, Modifier.fillMaxWidth())
        }
        if (running && status.long) Muted(
            "The first download of Senate votes takes 15 minutes or more, newest first. " +
                "You can leave the app while it runs.", Modifier.padding(top = 8.dp))
    }
}

@Composable
private fun VoteCard(vote: Vote, open: Boolean, onClick: () -> Unit) {
    Card(onClick, Modifier.fillMaxWidth().semantics {
        stateDescription = if (open) "Expanded" else "Collapsed"
    }) {
        Column(Modifier.padding(12.dp).animateContentSize(), Arrangement.spacedBy(4.dp)) {
            Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(12.dp)) {
                Text(vote.issue.ifEmpty { vote.question }, Modifier.weight(1f),
                    style = MaterialTheme.typography.titleSmall)
                Text(vote.cast, fontWeight = FontWeight.Bold)
            }
            if (vote.title.isNotEmpty()) Text(
                vote.title, maxLines = if (open) Int.MAX_VALUE else 2, overflow = TextOverflow.Ellipsis,
                style = MaterialTheme.typography.bodyMedium)
            Muted("${vote.day}  ·  ${vote.result}")
            if (open) {
                if (vote.issue.isNotEmpty()) Muted(vote.question)
                Muted("${vote.chamber} roll call ${vote.number}")
                LinkButton("Open official record", vote.url)
            }
        }
    }
}
