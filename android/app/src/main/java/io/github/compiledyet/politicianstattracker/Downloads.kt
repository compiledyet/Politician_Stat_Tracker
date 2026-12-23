package io.github.compiledyet.politicianstattracker

import android.content.Intent
import android.os.SystemClock
import android.util.Log
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** Every running or finished download, by job name. Members can share one, as votes do. */
class Downloads(private val app: App) {
    data class Job(
        val running: Boolean = true,
        val text: String = "Downloading",
        val problem: String? = null,
        val endedAt: Long = 0,
        /** Goes up when there is new data worth reading: now and then, and at the end. */
        val revision: Int = 0,
        val stopping: Boolean = false,
    )

    private val all = MutableStateFlow(emptyMap<String, Job>())
    val jobs: StateFlow<Map<String, Job>> = all.asStateFlow()

    /** After a failure, leave the site alone for a while unless the user asks. */
    fun mayStartByItself(name: String): Boolean {
        val job = all.value[name] ?: return true
        return !job.running &&
            (job.problem == null || SystemClock.elapsedRealtime() - job.endedAt > RETRY_AFTER)
    }

    /** `long` downloads go on when the app is closed, with a notification. */
    fun start(name: String, long: Boolean = false, run: suspend (Progress) -> String?) {
        var started = false
        all.update { jobs ->
            val last = jobs[name]
            started = last?.running != true
            if (started) jobs + (name to Job(revision = last?.revision ?: 0)) else jobs
        }
        if (!started) return
        app.scope.launch {
            var read = SystemClock.elapsedRealtime()
            val problem = try {
                run(Progress { text ->
                    val now = SystemClock.elapsedRealtime()
                    val due = now - read > REREAD_EVERY
                    if (due) read = now
                    change(name) { it.copy(text = text, revision = it.revision + if (due) 1 else 0) }
                    all.value[name]?.stopping != true
                })
            } catch (error: Exception) {
                Log.e("Downloads", name, error)
                "Update failed: ${error.message}"
            }
            change(name) {
                it.copy(running = false, problem = problem, revision = it.revision + 1,
                    endedAt = SystemClock.elapsedRealtime())
            }
        }
        if (long) keepRunning(name)
    }

    fun stop(name: String) = change(name) { it.copy(stopping = true, text = "Stopping") }

    /** Lets failed downloads start by themselves again. */
    fun forgetProblems() = all.update { jobs -> jobs.mapValues { it.value.copy(problem = null) } }

    private fun change(name: String, edit: (Job) -> Job) =
        all.update { jobs -> jobs[name]?.let { jobs + (name to edit(it)) } ?: jobs }

    private fun keepRunning(name: String) {
        try {
            app.startForegroundService(
                Intent(app, DownloadService::class.java).putExtra(DownloadService.JOB, name))
        } catch (error: IllegalStateException) {
            // Android refuses when the app has just left the screen. The download still runs,
            // though Android may end it, and then it resumes next time.
            Log.w("Downloads", "No background service", error)
        }
    }

    private companion object {
        const val RETRY_AFTER = 60 * 60 * 1000L
        const val REREAD_EVERY = 5_000L
    }
}
