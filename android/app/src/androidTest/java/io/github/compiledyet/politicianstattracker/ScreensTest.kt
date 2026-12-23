package io.github.compiledyet.politicianstattracker

import android.content.pm.ActivityInfo
import android.content.res.Configuration
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ScreensTest : AppTest() {
    @Test fun search_ignores_accents_and_survives_turning_the_phone() {
        open()
        see("3 members")
        search("Name, state or seat", "alvarez")
        see("1 member ")
        see("Ana Álvarez")
        gone("Bo Baker")
        activity.recreate()
        see("1 member ")
        screen.onNodeWithContentDescription("Clear search").performClick()
        see("3 members")
        screen.onNodeWithContentDescription("Close search").performClick()
        gone("Name, state or seat")
    }

    @Test fun search_follows_the_tab_and_returns_to_its_first_screen() {
        open()
        gone("Name, state or seat")
        tap("Bo Baker")
        see("born February 3, 1960")
        search("Name, state or seat", "alvarez")
        see("1 member ")
        activity.onActivity { it.onBackPressedDispatcher.onBackPressed() }
        see("3 members")
        gone("Name, state or seat")
        tap("Map")
        see("Choose a state")
        tap("Search")
        see("State, county or town")
        tap("Settings")
        gone("State, county or town")
        screen.onNodeWithText("Search").assertIsNotEnabled()
    }

    @Test fun facts_are_beside_the_photo_only_when_sideways() {
        open()
        tap("Bo Baker")
        fun beside(): Boolean {
            see("No photo available")
            val photo = screen.onNodeWithText("No photo available").fetchSemanticsNode().boundsInRoot
            val fact = screen.onNodeWithText("Age").fetchSemanticsNode().boundsInRoot
            return fact.left > photo.right && fact.top < photo.bottom
        }
        assertFalse(beside())
        activity.onActivity { it.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE }
        screen.waitUntil(WAIT) {
            app.resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE && beside()
        }
        activity.onActivity { it.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED }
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
}
