package io.github.compiledyet.politicianstattracker

import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class CourtTest : AppTest() {
    @Test fun a_justice_shows_time_in_position_votes_and_finances() {
        open()
        tap("Court")
        tap("Ben Birch")
        see("Time in position")
        see("August 7, 2010")
        tap("Votes")
        see("2 rulings in the past 365 days: Majority 1")
        tap("Farm v. River")
        see("Dissented: Birch")
        see("Open the opinion")
        tap("Finances")
        see("Report for 2025")
        see("A law school")
        screen.onNodeWithContentDescription("Back").performClick()
        see("Ada Able")
    }

    @Test fun search_on_this_tab_finds_rulings() {
        open()
        tap("Court")
        see("Ada Able")
        search("Case, docket number or holding", "mend bridge")
        see("1 of 2 rulings")
        see("Town v. Bridge")
        gone("Farm v. River")
        screen.onNodeWithContentDescription("Clear search").performClick()
        see("Farm v. River")
    }

    @Test fun a_failed_first_download_is_explained() {
        open("empty")
        tap("Court")
        see("Could not reach")
    }
}
