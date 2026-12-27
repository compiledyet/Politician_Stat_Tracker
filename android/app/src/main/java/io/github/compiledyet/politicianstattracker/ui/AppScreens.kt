package io.github.compiledyet.politicianstattracker.ui

import android.net.Uri
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsBottomHeight
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarDefaults
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.painter.Painter
import androidx.compose.ui.graphics.vector.rememberVectorPainter
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavController
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navigation
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.R

// Each tab has its own stack of screens, so its routes start with its name.
private const val CONGRESS = "congress"
private const val MAP = "map"
private const val COURT = "court"
private const val SETTINGS = "settings"

@Composable
fun AppScreens(app: App) {
    val navigation = rememberNavController()
    val members: MembersModel = viewModel { MembersModel(app) }
    val map: MapModel = viewModel { MapModel(app, createSavedStateHandle()) }
    val court: CourtModel = viewModel { CourtModel(app) }
    Scaffold(
        bottomBar = { BottomBar(navigation, members, map, court) },
        // Each screen leaves room for the status bar itself.
        contentWindowInsets = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal),
    ) { padding ->
        NavHost(navigation, CONGRESS,
            Modifier.padding(padding).consumeWindowInsets(padding)) {
            navigation("$CONGRESS/list", CONGRESS) {
                composable("$CONGRESS/list") {
                    CongressScreen(members) { navigation.push("$CONGRESS/member/$it") }
                }
                sharedScreens(app, CONGRESS, navigation)
            }
            navigation("$MAP/place", MAP) {
                composable("$MAP/place") {
                    MapScreen(map, { navigation.push("$MAP/keys") }) { place, official ->
                        navigation.push(
                            if (official.member) "$MAP/member/${official.id}"
                            else "$MAP/official/$place/${Uri.encode(official.id)}")
                    }
                }
                sharedScreens(app, MAP, navigation)
                composable("$MAP/official/{place}/{id}") { entry ->
                    OfficialScreen(app, entry.arguments?.getString("place").orEmpty(),
                        entry.arguments?.getString("id").orEmpty(),
                        { navigation.push("$MAP/keys") }) { navigation.popBackStack() }
                }
            }
            navigation("$COURT/all", COURT) {
                composable("$COURT/all") {
                    CourtScreen(app, court) { navigation.push("$COURT/justice/$it") }
                }
                composable("$COURT/justice/{id}") { entry ->
                    JusticeScreen(app, entry.arguments?.getString("id").orEmpty()) {
                        navigation.popBackStack()
                    }
                }
            }
            navigation("$SETTINGS/all", SETTINGS) {
                composable("$SETTINGS/all") {
                    SettingsScreen({ navigation.push("$SETTINGS/keys") },
                        { navigation.push("$SETTINGS/licenses") })
                }
                composable("$SETTINGS/licenses") { LicensesScreen(app) { navigation.popBackStack() } }
                composable("$SETTINGS/keys") { KeysScreen(app) { navigation.popBackStack() } }
            }
        }
    }
}

/** Screens that open inside the tab they were opened from. */
private fun NavGraphBuilder.sharedScreens(app: App, tab: String, navigation: NavController) {
    composable("$tab/member/{id}") { entry ->
        MemberScreen(app, entry.arguments?.getString("id").orEmpty(),
            { navigation.push("$tab/keys") }) { navigation.popBackStack() }
    }
    composable("$tab/keys") { KeysScreen(app) { navigation.popBackStack() } }
}

@Composable
private fun BottomBar(
    navigation: NavController, members: MembersModel, map: MapModel, court: CourtModel,
) {
    val entry by navigation.currentBackStackEntryAsState()
    val route = entry?.destination?.route.orEmpty()

    @Composable
    fun RowScope.item(tab: String, root: String, name: String, icon: Painter) {
        val here = route.startsWith("$tab/")
        NavigationBarItem(
            here,
            // A second tap goes back to the tab's first screen.
            { if (here) navigation.popBackStack(root, inclusive = false) else navigation.open(tab) },
            { Icon(icon, null) }, label = { Text(name) },
        )
    }
    // The search of the tab on screen, and the tab's first screen, which shows what it finds.
    val (search, results) = when {
        route.startsWith("$CONGRESS/") -> members.search to "$CONGRESS/list"
        route.startsWith("$MAP/") -> map.search to "$MAP/place"
        route.startsWith("$COURT/") -> court.search to "$COURT/all"
        else -> null to ""
    }
    val items: @Composable RowScope.() -> Unit = {
        item(CONGRESS, "$CONGRESS/list", "Congress", painterResource(R.drawable.ic_congress))
        item(MAP, "$MAP/place", "Map", painterResource(R.drawable.ic_map))
        item(COURT, "$COURT/all", "Court", painterResource(R.drawable.ic_court))
        NavigationBarItem(
            false,
            {
                navigation.popBackStack(results, inclusive = false)
                search?.start()
            },
            { Icon(Icons.Filled.Search, null) }, enabled = search != null, label = { Text("Search") },
        )
        item(SETTINGS, "$SETTINGS/all", "Settings", rememberVectorPainter(Icons.Filled.Settings))
    }
    if (search == null || !search.open || route != results) NavigationBar(content = items)
    else Surface(color = NavigationBarDefaults.containerColor) {
        Column {
            SearchField(search, { if (search === map.search) map.openFirstMatch() },
                Modifier.windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))
                    .padding(start = 16.dp, end = 16.dp, top = 8.dp))
            // The keyboard covers the menu and lifts the search field above itself.
            Box {
                NavigationBar(content = items)
                Spacer(Modifier.windowInsetsBottomHeight(WindowInsets.ime))
            }
        }
    }
}

private fun NavController.push(route: String) = navigate(route) { launchSingleTop = true }

private fun NavController.open(tab: String) = navigate(tab) {
    popUpTo(graph.findStartDestination().id) { saveState = true }
    launchSingleTop = true
    restoreState = true
}
