package io.github.compiledyet.politicianstattracker

import android.Manifest
import android.os.Build
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** The real screens and the real Python code, on made-up data (assets/seed.py). */
@RunWith(AndroidJUnit4::class)
class ScreensTest {
    @get:Rule val screen = createEmptyComposeRule()
    private lateinit var activity: ActivityScenario<MainActivity>
    private val app get() =
        InstrumentationRegistry.getInstrumentation().targetContext.applicationContext as App

    @Before fun prepare() {
        if (Build.VERSION.SDK_INT >= 33) InstrumentationRegistry.getInstrumentation().uiAutomation
            .grantRuntimePermission(app.packageName, Manifest.permission.POST_NOTIFICATIONS)
        synchronized(LOCK) {
            if (!Python.isStarted()) Python.start(AndroidPlatform(app))
            if (seed == null) {
                Python.getInstance().getModule("bridge").callAttr("start", app.filesDir.path)
                val source = InstrumentationRegistry.getInstrumentation().context.assets
                    .open("seed.py").bufferedReader().readText()
                val python = Python.getInstance()
                seed = python.builtins.callAttr("dict").also {
                    python.builtins.callAttr("exec", source, it)
                }
            }
        }
    }

    @After fun close() {
        app.downloads.jobs.value.filterValues { it.running }.keys.forEach(app.downloads::stop)
        if (::activity.isInitialized) activity.close()
        screen.waitUntil(WAIT) { app.downloads.jobs.value.values.none { it.running } }
    }

    private fun open(data: String = "fill") {
        seed!!.callAttr("get", data)!!.call()
        activity = ActivityScenario.launch(MainActivity::class.java)
    }

    private fun see(text: String) {
        screen.waitUntil(WAIT) {
            screen.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun gone(text: String) =
        assertTrue(text, screen.onAllNodesWithText(text, substring = true)
            .fetchSemanticsNodes().isEmpty())

    private fun tap(text: String) {
        see(text)
        screen.onNodeWithText(text).performClick()
    }

    @Test fun search_ignores_accents_and_survives_turning_the_phone() {
        open()
        see("3 members")
        screen.onNode(hasText("Name, state or seat")).performTextInput("alvarez")
        see("1 member ")
        see("Ana Álvarez")
        gone("Bo Baker")
        activity.recreate()
        see("1 member ")
        screen.onNodeWithContentDescription("Clear search").performClick()
        see("3 members")
    }

    @Test fun filters_by_committee_and_status() {
        open()
        see("3 members")
        screen.onNodeWithContentDescription("Filter and sort").performClick()
        tap("All committees")
        tap("Agriculture")
        tap("Done")
        see("1 member ")
        see("Bo Baker")
        screen.onNodeWithContentDescription("Filter and sort, 1 in use").performClick()
        tap("Reset")
        tap("Current members")
        tap("Former members")
        tap("Done")
        see("Di Dunn")
        see("former")
        gone("Bo Baker")
    }

    @Test fun profile_shows_facts_and_goes_back_to_the_list() {
        open()
        tap("Bo Baker")
        see("Republican · Representative · Alaska")
        see("born February 3, 1960")
        see("No photo available")
        screen.onNodeWithContentDescription("Back").performClick()
        see("3 members")
    }

    @Test fun votes_can_be_filtered_and_opened() {
        open()
        tap("Ana Álvarez")
        tap("Votes")
        see("3 roll-call votes")
        see("H.R. 2")
        screen.onNodeWithContentDescription("Filter and sort").performClick()
        tap("All roll-call votes")
        tap("Final passage of bills")
        tap("Done")
        screen.waitForIdle()
        gone("H.R. 2")
        tap("H.R. 3")
        see("House roll call 3")
        screen.onNodeWithText("Open official record").assertIsDisplayed()
    }

    @Test fun long_download_shows_progress_and_can_be_stopped() {
        open()
        tap("Cy Clark")
        tap("Votes")
        see("of 600")
        see("You can leave the app while it runs")
        assertEquals(1, app.downloads.jobs.value.count { it.value.running })
        activity.recreate() // the same download goes on
        see("of 600")
        tap("Stop")
        see("Stopped. What was downloaded is kept.")
        see("Update")
    }

    @Test fun first_start_without_internet_explains_and_offers_to_retry() {
        open("empty")
        see("Could not reach the member data source.")
        screen.onNodeWithText("Download").assertIsDisplayed()
    }

    @Test fun settings_show_the_version() {
        open()
        tap("Settings")
        see(BuildConfig.VERSION_NAME)
        tap("Congress")
        see("3 members")
    }

    private companion object {
        const val WAIT = 15_000L
        val LOCK = Any()
        var seed: PyObject? = null
    }
}
