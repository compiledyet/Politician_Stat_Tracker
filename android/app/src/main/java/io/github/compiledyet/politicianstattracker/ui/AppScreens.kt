package io.github.compiledyet.politicianstattracker.ui

import android.net.Uri
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.painter.Painter
import androidx.compose.ui.graphics.vector.rememberVectorPainter
import androidx.compose.ui.res.painterResource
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
private const val SETTINGS = "settings"

@Composable
fun AppScreens(app: App) {
    val navigation = rememberNavController()
    val members: MembersModel = viewModel { MembersModel(app) }
    val map: MapModel = viewModel { MapModel(app, createSavedStateHandle()) }
    Scaffold(
        bottomBar = { BottomBar(navigation) },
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
private fun BottomBar(navigation: NavController) {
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
    NavigationBar {
        item(CONGRESS, "$CONGRESS/list", "Congress", painterResource(R.drawable.ic_congress))
        item(MAP, "$MAP/place", "Map", painterResource(R.drawable.ic_map))
        item(SETTINGS, "$SETTINGS/all", "Settings", rememberVectorPainter(Icons.Filled.Settings))
    }
}

private fun NavController.push(route: String) = navigate(route) { launchSingleTop = true }

private fun NavController.open(tab: String) = navigate(tab) {
    popUpTo(graph.findStartDestination().id) { saveState = true }
    launchSingleTop = true
    restoreState = true
}
