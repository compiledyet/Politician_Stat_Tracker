package io.github.compiledyet.politicianstattracker

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.click
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.pinch
import androidx.compose.ui.test.swipeLeft
import androidx.compose.ui.test.swipeUp
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class MapTest : AppTest() {
    /** Search, and open the result with this name and description. */
    private fun find(text: String, name: String, detail: String) {
        search("State, county or town", text)
        val row = hasText(name) and hasText(detail, substring = true)
        screen.waitUntil(WAIT) { screen.onAllNodes(row).fetchSemanticsNodes().isNotEmpty() }
        screen.onAllNodes(row)[0].performClick()
    }

    private fun back() = activity.onActivity { it.onBackPressedDispatcher.onBackPressed() }

    /** The panel's title, unlike the same name in the trail or a list. */
    private fun titled(text: String) {
        screen.waitUntil(WAIT) {
            screen.onAllNodes(hasText(text) and isHeading()).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test fun search_finds_a_town_and_back_climbs_out_one_step_at_a_time() {
        open()
        tap("Map")
        find("houston tx", "Houston", "·  Harris County")
        titled("Houston, Texas")
        back()
        titled("Harris County, Texas")
        back()
        titled("Texas")
        back()
        titled("United States")
    }

    @Test fun tapping_the_map_drills_down_and_the_trail_leads_back() {
        open()
        tap("Map")
        titled("United States")
        screen.onNodeWithTag("map").performTouchInput { click(center) } // Kansas or a neighbour
        see("Counties (")
        screen.onNodeWithText("United States").performClick()
        titled("United States")
        find("harris county tx", "Harris County", "·  Texas")
        titled("Harris County, Texas")
        screen.onNodeWithTag("map").performTouchInput { click(center) }
        titled("Houston, Texas")
    }

    @Test fun dragging_and_zooming_open_nothing() {
        open()
        tap("Map")
        titled("United States")
        val map = screen.onNodeWithTag("map")
        map.performTouchInput { swipeLeft() }
        map.performTouchInput {
            pinch(center - Offset(40f, 0f), center - Offset(200f, 0f),
                center + Offset(40f, 0f), center + Offset(200f, 0f))
        }
        screen.onNodeWithContentDescription("Zoom in").performClick()
        screen.onNodeWithContentDescription("Zoom out").performClick()
        screen.waitForIdle()
        titled("United States")
    }

    @Test fun officials_are_grouped_and_an_ended_term_is_marked() {
        open()
        tap("Map")
        find("houston tx", "Houston", "·  Harris County")
        titled("Houston, Texas")
        see("Federal")
        screen.onNodeWithTag("officials").performTouchInput { swipeUp(centerY / 2, 0f) } // the panel
        screen.waitForIdle()
        screen.onNodeWithTag("officials").performScrollToNode(hasText("⚠ May Mayor"))
        screen.onNodeWithText("⚠ May Mayor").performClick()
        see("May be out of date")
        see("office@example.com")
        see("No photo available")
        screen.onNodeWithContentDescription("Back").performClick()
        titled("Houston, Texas")
    }

    @Test fun each_tab_keeps_its_place() {
        open()
        tap("Bo Baker")
        see("Representative · Alaska")
        tap("Map")
        find("texas", "Texas", "·  United States")
        titled("Texas")
        tap("Ana Álvarez") // a member of Congress opens here too, with every tab
        see("Representative · Texas")
        see("Votes")
        tap("Congress")
        see("Representative · Alaska")
        activity.recreate()
        see("Representative · Alaska")
        tap("Map")
        see("Representative · Texas")
        tap("Map")
        titled("Texas")
    }

    @Test fun without_internet_the_lists_work_and_downloads_can_be_retried() {
        open("empty")
        tap("Map")
        find("harris county tx", "Harris County", "·  Texas")
        see("Could not reach the map source.")
        see("Download outlines")
        see("Update")
    }

    @Test fun the_map_says_what_its_party_colours_mean() {
        open()
        tap("Map")
        titled("United States")
        see("The party that won each state")
        find("harris county tx", "Harris County", "·  Texas")
        titled("Harris County, Texas")
        see("These towns have no color")
        back()
        titled("Texas")
        see("The party with the most votes for U.S. Senate")
        screen.onNodeWithText("Counties (", substring = true).performClick()
        see("Republican ")
    }
}
