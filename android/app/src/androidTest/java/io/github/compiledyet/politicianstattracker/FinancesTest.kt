package io.github.compiledyet.politicianstattracker

import android.app.Activity
import android.app.Instrumentation
import android.content.Intent
import android.net.Uri
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeLeft
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/** Trades, the Senate's statement, and sharing lists as CSV files. */
@RunWith(AndroidJUnit4::class)
class FinancesTest : AppTest() {
    @Volatile private var opened: Intent? = null

    /** Catches what the app opens, so that no other app comes to the front. */
    private val others = object : Instrumentation.ActivityMonitor() {
        override fun onStartActivity(intent: Intent): Instrumentation.ActivityResult? {
            if (intent.action != Intent.ACTION_CHOOSER) return null
            opened = intent
            return Instrumentation.ActivityResult(Activity.RESULT_OK, null)
        }
    }

    @Before fun watch() = InstrumentationRegistry.getInstrumentation().addMonitor(others)
    @After fun unwatch() = InstrumentationRegistry.getInstrumentation().removeMonitor(others)

    /** Press share, choose a list if asked, and read the file another app would get. */
    @Suppress("DEPRECATION")
    private fun shared(list: String? = null): Pair<String, List<String>> {
        opened = null
        screen.waitUntil(WAIT) {
            screen.onAllNodes(hasContentDescription("Share as CSV")).fetchSemanticsNodes().isNotEmpty()
        }
        screen.onNodeWithContentDescription("Share as CSV").performClick()
        if (list != null) {
            see(list)
            screen.onAllNodes(hasText(list)).onLast().performClick() // the menu is on top
        }
        screen.waitUntil(WAIT) { opened != null }
        val send = opened!!.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)!!
        val file = send.getParcelableExtra<Uri>(Intent.EXTRA_STREAM)!!
        assertEquals("text/csv", send.type)
        assertTrue(send.flags and Intent.FLAG_GRANT_READ_URI_PERMISSION != 0)
        val text = app.contentResolver.openInputStream(file)!!.bufferedReader().readText()
        return file.lastPathSegment!!.substringAfterLast('/') to text.trim().lines()
    }

    /** The last tab starts beyond the edge of the screen. */
    private fun openFinances() {
        see("Finances")
        screen.onNodeWithText("Donors").performTouchInput { swipeLeft(centerX, centerX - 900f) }
        screen.onNodeWithText("Finances").performClick()
    }

    @Test fun trades_can_be_sorted_and_shared() {
        open()
        tap("Bo Baker")
        openFinances()
        see("2 trades in 1 trade report")
        see("Small Company")
        screen.onNodeWithContentDescription("Filter and sort").performClick()
        tap("Newest first")
        tap("Largest amount range")
        tap("Done")
        screen.waitForIdle()
        val (name, lines) = shared()
        assertEquals("Bo Baker trades.csv", name)
        assertEquals(3, lines.size)
        assertTrue(lines[1], lines[1].contains("Large Company"))
        tap("Large Company")
        see("33 days after the trade")
        tap("Trades (2)")
        tap("Reports (2)")
        see("Annual report")
        gone("Small Company")
    }

    @Test fun senate_reports_wait_for_the_users_agreement() {
        open()
        tap("Cy Clark")
        openFinances()
        see("after you agree to the Senate site's statement")
        gone("Update")
        tap("Read the statement")
        see("made-up statement.")
        screen.onNodeWithText("Agree and continue").assertIsNotEnabled()
        tap("Cancel")
        see("was not agreed to")
        gone("Senate Company")
        tap("Read the statement")
        see("made-up statement.")
        activity.recreate() // turning the phone keeps the statement open
        screen.waitUntil(WAIT) {
            screen.onAllNodes(hasText("I understand the made-up statement")).fetchSemanticsNodes().isNotEmpty()
        }
        screen.onNodeWithText("I understand the made-up statement").performScrollTo().performClick()
        tap("Agree and continue")
        see("Senate Company")
        gone("Read the statement")
    }

    @Test fun lists_are_shared_as_they_are_shown() {
        open()
        see("3 members")
        screen.onNode(hasText("Name, state or seat")).performTextInput("alvarez")
        see("1 member ")
        val (name, members) = shared()
        assertEquals("members.csv", name)
        assertEquals("Ana Álvarez,Democrat,TX-07", members.drop(1).single())
        tap("Ana Álvarez")
        tap("Votes")
        see("3 roll-call votes")
        val (votes, rows) = shared()
        assertEquals("Ana Álvarez votes.csv", votes)
        assertEquals(4, rows.size)
        assertTrue(rows[1], rows[1].startsWith("2026-03-03,Not Voting"))
    }

    @Test fun with_two_lists_the_user_chooses_which_to_share() {
        open()
        KeyVault(app).write("api-key", "made-up-key")
        tap("Bo Baker")
        tap("Donors")
        see("2026 House campaign")
        assertEquals("Bo Baker donor employers.csv", shared("Employers").first)
        assertEquals("Bo Baker PACs.csv", shared("PACs and committees").first)
    }

    @Test fun officials_of_a_place_can_be_shared() {
        open()
        tap("Map")
        see("Choose a state")
        screen.onNode(hasText("State, county or town")).performTextInput("texas")
        val row = hasText("Texas") and hasText("·  United States", substring = true)
        screen.waitUntil(WAIT) { screen.onAllNodes(row).fetchSemanticsNodes().isNotEmpty() }
        screen.onAllNodes(row)[0].performClick()
        see("Federal")
        val (name, lines) = shared()
        assertEquals("Texas officials.csv", name)
        assertTrue(lines.any { it.startsWith("Gil Governor,Governor") })
    }

    @Test fun licenses_can_be_read() {
        open()
        tap("Settings")
        screen.onNodeWithText("Open-source licenses").performScrollTo().performClick()
        tap("Chaquopy")
        see("Permission is hereby granted")
        tap("Chaquopy")
        listOf("httpx", "pypdf", "certifi", "PyYAML", "chaquopy-libyaml").forEach {
            screen.onNodeWithTag("licenses").performScrollToNode(hasText(it))
        }
    }
}
