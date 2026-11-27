package com.nodebox.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.nodebox.app.ui.NodeboxViewModel
import com.nodebox.app.ui.dag.TopicDagScreen
import com.nodebox.app.ui.hub.TopicHubScreen
import com.nodebox.app.ui.reader.ReaderScreen
import com.nodebox.app.ui.search.SearchScreen
import com.nodebox.app.ui.theme.NodeboxTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            NodeboxApp()
        }
    }
}

@Composable
fun NodeboxApp(vm: NodeboxViewModel = viewModel()) {
    val themeMode by vm.themeMode.collectAsState()
    val hubState by vm.hubState.collectAsState()
    val allSummaries by vm.allSummaries.collectAsState()
    val searchResults by vm.searchResults.collectAsState()
    val navController = rememberNavController()

    NodeboxTheme(themeMode = themeMode) {
        NavHost(navController = navController, startDestination = "hub") {
            composable("hub") {
                TopicHubScreen(
                    state = hubState,
                    currentTheme = themeMode,
                    onSelectTheme = vm::updateTheme,
                    onOpenTopicDag = { slug -> navController.navigate("dag/$slug") },
                    onOpenReader = { nodeId -> navController.navigate("reader/$nodeId") },
                    onOpenSearch = { tier ->
                        val tierArg = tier ?: 0
                        navController.navigate("search/$tierArg")
                    },
                    onImportSafUri = vm::importSafFolder
                )
            }
            composable(
                route = "dag/{topicSlug}",
                arguments = listOf(navArgument("topicSlug") { type = NavType.StringType })
            ) { backStack ->
                val slug = backStack.arguments?.getString("topicSlug").orEmpty()
                TopicDagScreen(
                    topicSlug = slug,
                    allNodes = allSummaries,
                    understoodIds = hubState.understoodIds,
                    onBack = { navController.popBackStack() },
                    onOpenNode = { nodeId -> navController.navigate("reader/$nodeId") }
                )
            }
            composable(
                route = "reader/{nodeId}",
                arguments = listOf(navArgument("nodeId") { type = NavType.StringType })
            ) { backStack ->
                val nid = backStack.arguments?.getString("nodeId").orEmpty()
                ReaderScreen(
                    nodeId = nid,
                    viewModel = vm,
                    allSummaries = allSummaries,
                    onBack = { navController.popBackStack() },
                    onOpenTopicDag = { slug ->
                        navController.navigate("dag/$slug") {
                            launchSingleTop = true
                        }
                    },
                    onNavigateToNode = { nextId ->
                        navController.navigate("reader/$nextId")
                    }
                )
            }
            composable(
                route = "search/{tier}",
                arguments = listOf(navArgument("tier") { type = NavType.IntType })
            ) { backStack ->
                val rawTier = backStack.arguments?.getInt("tier") ?: 0
                SearchScreen(
                    initialTier = rawTier.takeIf { it in 1..4 },
                    results = searchResults,
                    understoodIds = hubState.understoodIds,
                    onRunSearch = vm::runSearch,
                    onBack = { navController.popBackStack() },
                    onOpenNode = { nodeId -> navController.navigate("reader/$nodeId") }
                )
            }
        }
    }
}
