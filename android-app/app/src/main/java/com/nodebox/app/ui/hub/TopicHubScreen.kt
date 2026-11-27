package com.nodebox.app.ui.hub

import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CreateNewFolder
import androidx.compose.material.icons.filled.Explore
import androidx.compose.material.icons.filled.Palette
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.nodebox.app.data.model.ReaderThemeMode
import com.nodebox.app.ui.HubState
import com.nodebox.app.ui.TopicProgressCard
import com.nodebox.app.ui.theme.LocalNodeboxColors
import com.nodebox.app.ui.theme.tierAccentColor

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun TopicHubScreen(
    state: HubState,
    currentTheme: ReaderThemeMode,
    onSelectTheme: (ReaderThemeMode) -> Unit,
    onOpenTopicDag: (String) -> Unit,
    onOpenReader: (String) -> Unit,
    onOpenSearch: (Int?) -> Unit,
    onImportSafUri: (android.net.Uri) -> Unit
) {
    val context = LocalContext.current
    var showThemeMenu by remember { mutableStateOf(false) }

    val safLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree()
    ) { uri ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION
                )
            }
            onImportSafUri(uri)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text("nodebox", fontWeight = FontWeight.Bold)
                        Text(
                            text = state.indexBanner,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                },
                actions = {
                    IconButton(onClick = { onOpenSearch(null) }) {
                        Icon(Icons.Default.Search, contentDescription = "Offline Search")
                    }
                    IconButton(onClick = { safLauncher.launch(null) }) {
                        Icon(Icons.Default.CreateNewFolder, contentDescription = "Import SAF Folder")
                    }
                    Box {
                        IconButton(onClick = { showThemeMenu = true }) {
                            Icon(Icons.Default.Palette, contentDescription = "Theme")
                        }
                        DropdownMenu(
                            expanded = showThemeMenu,
                            onDismissRequest = { showThemeMenu = false }
                        ) {
                            ReaderThemeMode.entries.forEach { mode ->
                                DropdownMenuItem(
                                    text = {
                                        Text(
                                            if (mode == currentTheme) "✓ ${mode.label}" else mode.label
                                        )
                                    },
                                    onClick = {
                                        onSelectTheme(mode)
                                        showThemeMenu = false
                                    }
                                )
                            }
                        }
                    }
                }
            )
        }
    ) { innerPadding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            if (state.isIndexing) {
                item {
                    LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                }
            }

            // Continue Reading + Jump Anywhere Hero Card
            item {
                Card(
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.primaryContainer
                    ),
                    shape = RoundedCornerShape(18.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.padding(16.dp)) {
                        Text(
                            text = "100% OFFLINE PROGRESSIVE DAG",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.8f)
                        )
                        Spacer(Modifier.height(6.dp))
                        val cont = state.continueNode
                        if (cont != null) {
                            Text(
                                text = cont.title,
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.Bold,
                                color = MaterialTheme.colorScheme.onPrimaryContainer
                            )
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = "${cont.topic} · Tier ${cont.depthTier} (${cont.depthLabel}) · ${cont.readTimeMins} min read",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.85f)
                            )
                            Spacer(Modifier.height(12.dp))
                            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                FilledTonalButton(onClick = { onOpenReader(cont.id) }) {
                                    Icon(Icons.Default.PlayArrow, contentDescription = null)
                                    Spacer(Modifier.width(6.dp))
                                    Text("Continue Reading")
                                }
                                FilledTonalButton(
                                    onClick = {
                                        val pick = state.allNodes.randomOrNull()
                                        if (pick != null) onOpenReader(pick.id) else onOpenSearch(null)
                                    }
                                ) {
                                    Icon(Icons.Default.Explore, contentDescription = null)
                                    Spacer(Modifier.width(6.dp))
                                    Text("Jump Anywhere")
                                }
                            }
                        }
                    }
                }
            }

            // Quick Tier Filter Jump Bar
            item {
                Column {
                    Text(
                        text = "Browse Any Depth Tier Immediately (All Nodes Unlocked)",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    Spacer(Modifier.height(6.dp))
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        val labels = listOf(
                            1 to "T1 · Overview",
                            2 to "T2 · Idea",
                            3 to "T3 · Details",
                            4 to "T4 · Engineering"
                        )
                        labels.forEach { (tier, label) ->
                            AssistChip(
                                onClick = { onOpenSearch(tier) },
                                label = { Text(label) }
                            )
                        }
                    }
                }
            }

            // 5 Curriculum Topic Cards with 4-Tier Breakdown
            items(state.topics, key = { it.topicSlug }) { topicCard ->
                TopicLadderCard(
                    card = topicCard,
                    onClick = { onOpenTopicDag(topicCard.topicSlug) }
                )
            }

            if (state.safLabel != null) {
                item {
                    Surface(
                        color = MaterialTheme.colorScheme.surfaceVariant,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text(
                            text = "SAF Local Folder Active: ${state.safLabel}",
                            style = MaterialTheme.typography.bodySmall,
                            modifier = Modifier.padding(12.dp)
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun TopicLadderCard(
    card: TopicProgressCard,
    onClick: () -> Unit
) {
    val isDark = LocalNodeboxColors.current.isDark
    val overallProgress = if (card.totalNodes > 0) {
        card.understoodNodes.toFloat() / card.totalNodes.toFloat()
    } else 0f

    Card(
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        elevation = CardDefaults.cardElevation(defaultElevation = 2.dp),
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = card.title,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold
                )
                Text(
                    text = "${card.understoodNodes}/${card.totalNodes} understood",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.primary
                )
            }
            Spacer(Modifier.height(8.dp))
            LinearProgressIndicator(
                progress = { overallProgress },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(6.dp)
                    .clip(RoundedCornerShape(3.dp))
            )
            Spacer(Modifier.height(12.dp))

            // 4-Tier Rising Breakdown Pills
            val tierNames = mapOf(1 to "Overview", 2 to "Idea", 3 to "Details", 4 to "Eng")
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                for (tier in 1..4) {
                    val done = card.tierUnderstood[tier] ?: 0
                    val tot = card.tierTotals[tier] ?: 0
                    val accent = tierAccentColor(tier, isDark)
                    Column(
                        modifier = Modifier
                            .weight(1f)
                            .clip(RoundedCornerShape(10.dp))
                            .background(accent.copy(alpha = 0.13f))
                            .padding(vertical = 8.dp, horizontal = 6.dp),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        Text(
                            text = "T$tier ${tierNames[tier]}",
                            style = MaterialTheme.typography.labelSmall,
                            color = accent,
                            fontWeight = FontWeight.Bold
                        )
                        Spacer(Modifier.height(2.dp))
                        Text(
                            text = "$done / $tot",
                            style = MaterialTheme.typography.bodySmall
                        )
                    }
                }
            }
        }
    }
}
