package io.github.compiledyet.politicianstattracker

import android.content.Context
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test
import org.junit.runner.RunWith

/** API keys, and the tabs that need them. Every key here is made up. */
@RunWith(AndroidJUnit4::class)
class KeysTest : AppTest() {
    private val stored get() = app.getSharedPreferences("api_keys", Context.MODE_PRIVATE)

    private fun back() = screen.onNodeWithContentDescription("Back").performClick()

    /** On the keys screen, the box with this position: 0 is the main key. */
    private fun type(key: String, box: Int = 0) {
        see("Get a free key")
        screen.onAllNodes(hasSetTextAction())[box].performScrollTo().performTextInput(key)
        screen.onAllNodesWithText("Save")[box].performScrollTo().performClick()
        see("Key saved.")
    }

    @Test fun saved_keys_are_encrypted_and_tied_to_their_place() {
        val vault = KeyVault(app)
        vault.write("one", "made-up-key")
        assertEquals("made-up-key", KeyVault(app).read("one"))
        val kept = stored.getString("one", "")!!
        assertFalse(kept.contains("made-up-key"))
        vault.write("one", "made-up-key")
        assertFalse(kept == stored.getString("one", "")) // never encrypted the same way twice
        stored.edit().putString("two", kept).commit()
        assertThrows(Exception::class.java) { vault.read("two") }
        vault.delete("one")
        assertNull(vault.read("one"))
    }

    @Test fun a_tab_without_a_key_leads_to_adding_one_and_then_loads() {
        open()
        tap("Ana Álvarez")
        tap("Bills")
        see("need a free API key")
        tap("Add API key")
        type("made-up-key")
        gone("made-up-key")
        assertFalse(stored.all.toString().contains("made-up-key"))
        back()
        see("Sponsored (2)")
        see("A later bill")
        tap("H.R. 1")
        see("Referred to a committee.")
        screen.onNodeWithText("Open on Congress.gov").assertIsDisplayed()
        tap("Sponsored (2)")
        tap("Cosponsored (1)")
        see("A friend's bill")
        gone("An early bill")
        activity.recreate()
        see("A friend's bill")
    }

    @Test fun keys_can_be_tested_and_removed() {
        open()
        tap("Settings")
        tap("Add or change keys")
        see("Congress.gov and OpenFEC")
        screen.onAllNodesWithText("Test").onFirst().assertIsNotEnabled()
        type("wrong-key")
        screen.onAllNodesWithText("Test").onFirst().performClick()
        see("OpenFEC: key was rejected.")
        tap("Remove")
        screen.waitUntil(WAIT) { stored.all.isEmpty() }
        screen.waitUntil(WAIT) {
            screen.onAllNodesWithText("Remove").fetchSemanticsNodes().isEmpty()
        }
    }

    @Test fun a_rejected_key_is_explained_and_a_new_one_tries_again() {
        open()
        KeyVault(app).write("api-key", "wrong-key")
        tap("Bo Baker")
        tap("Donors")
        see("rejected your API key")
        tap("Settings")
        tap("Add or change keys")
        type("made-up-key")
        tap("Congress")
        see("BAKER FOR CONGRESS")
    }

    @Test fun donors_and_committees_show_their_lists() {
        open()
        KeyVault(app).write("api-key", "made-up-key")
        tap("Bo Baker")
        tap("Donors")
        see("2026 House campaign")
        see("\$9,000")
        tap("Top 5")
        tap("All 7")
        screen.onNodeWithTag("donors").performScrollToNode(hasText("PAC number 6"))
        screen.onNodeWithTag("donors").performScrollToNode(hasText("RICE UNIVERSITY"))
        tap("Committees")
        see("A hearing about farms")
        see("Postponed")
        tap("Meetings (0 upcoming, 1 other)")
        tap("Referred bills (1)")
        see("A farm bill")
    }

    @Test fun a_state_legislator_has_bills_and_committees() {
        open()
        KeyVault(app).write("openstates", "made-up-key")
        openPlace("texas", "Texas", "·  United States")
        openOfficial("Sal Senator")
        see("office@example.com")
        tap("Bills")
        see("A bill about water")
        tap("Committees")
        see("Finance")
        see("Chair")
    }

    @Test fun civicgrid_fills_in_a_missing_mayor_once_there_is_a_key() {
        open()
        openPlace("houston tx", "Houston", "·  Harris County")
        raisePanel()
        screen.onNodeWithTag("officials").performScrollToNode(hasText("Add a CivicGrid key"))
        tap("Add a CivicGrid key")
        type("made-up-key", box = 2)
        back()
        screen.waitUntil(WAIT) { app.downloads.jobs.value["leader"]?.running == false }
        raisePanel()
        screen.onNodeWithTag("officials").performScrollToNode(hasText("Lee Leader"))
        gone("Add a CivicGrid key")
    }

    private fun openPlace(text: String, name: String, detail: String) {
        tap("Map")
        see("State, county or town")
        screen.onNode(hasText("State, county or town")).performTextInput(text)
        val row = hasText(name) and hasText(detail, substring = true)
        screen.waitUntil(WAIT) { screen.onAllNodes(row).fetchSemanticsNodes().isNotEmpty() }
        screen.onAllNodes(row)[0].performClick()
        screen.waitUntil(WAIT) {
            screen.onAllNodes(hasText(name, substring = true) and isHeading())
                .fetchSemanticsNodes().isNotEmpty()
        }
        see("Federal")
    }

    /** Rows below the visible part of the panel cannot be tapped. */
    private fun raisePanel() {
        see("Federal")
        screen.onNodeWithTag("officials").performTouchInput { swipeUp(centerY / 2, 0f) }
        screen.waitForIdle()
    }

    private fun openOfficial(name: String) {
        raisePanel()
        screen.onNodeWithTag("officials").performScrollToNode(hasText(name))
        screen.onNodeWithText(name).performClick()
    }
}
