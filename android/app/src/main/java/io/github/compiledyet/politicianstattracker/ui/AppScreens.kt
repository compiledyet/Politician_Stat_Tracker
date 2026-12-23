package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.layout.WindowInsetsSides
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
import androidx.compose.ui.res.painterResource
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavController
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import io.github.compiledyet.politicianstattracker.App
import io.github.compiledyet.politicianstattracker.R

private const val CONGRESS = "congress"
private const val SETTINGS = "settings"

@Composable
fun AppScreens(app: App) {
    val navigation = rememberNavController()
    val members: MembersModel = viewModel { MembersModel(app) }
    Scaffold(
        bottomBar = { BottomBar(navigation) },
        // Each screen leaves room for the status bar itself.
        contentWindowInsets = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal),
    ) { padding ->
        NavHost(navigation, CONGRESS,
            Modifier.padding(padding).consumeWindowInsets(padding)) {
            composable(CONGRESS) {
                CongressScreen(members) { navigation.navigate("member/$it") { launchSingleTop = true } }
            }
            composable("member/{id}") { entry ->
                MemberScreen(app, entry.arguments?.getString("id").orEmpty()) {
                    navigation.popBackStack()
                }
            }
            composable(SETTINGS) { SettingsScreen() }
        }
    }
}

@Composable
private fun BottomBar(navigation: NavController) {
    val entry by navigation.currentBackStackEntryAsState()
    val route = entry?.destination?.route
    NavigationBar {
        NavigationBarItem(
            selected = route != null && route != SETTINGS,
            onClick = {
                // A second tap goes back to the list.
                if (route == SETTINGS) navigation.open(CONGRESS)
                else navigation.popBackStack(CONGRESS, inclusive = false)
            },
            icon = { Icon(painterResource(R.drawable.ic_congress), null) },
            label = { Text("Congress") },
        )
        NavigationBarItem(
            selected = route == SETTINGS,
            onClick = { navigation.open(SETTINGS) },
            icon = { Icon(Icons.Filled.Settings, null) },
            label = { Text("Settings") },
        )
    }
}

private fun NavController.open(route: String) = navigate(route) {
    popUpTo(graph.findStartDestination().id) { saveState = true }
    launchSingleTop = true
    restoreState = true
}
