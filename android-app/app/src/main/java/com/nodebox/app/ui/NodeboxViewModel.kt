package com.nodebox.app.ui

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.nodebox.app.data.db.CitationEntity
import com.nodebox.app.data.db.NodeEntity
import com.nodebox.app.data.db.NodeSummaryRow
import com.nodebox.app.data.db.NodeboxDatabase
import com.nodebox.app.data.db.UserProgressEntity
import com.nodebox.app.data.model.ReaderThemeMode
import com.nodebox.app.data.repo.KnowledgeRepository
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

data class TopicProgressCard(
    val topicSlug: String,
    val title: String,
    val totalNodes: Int,
    val understoodNodes: Int,
    val tierTotals: Map<Int, Int>,
    val tierUnderstood: Map<Int, Int>
)

data class HubState(
    val isIndexing: Boolean = true,
    val indexBanner: String = "Indexing offline library...",
    val safLabel: String? = null,
    val topics: List<TopicProgressCard> = emptyList(),
    val continueNode: NodeSummaryRow? = null,
    val allNodes: List<NodeSummaryRow> = emptyList(),
    val understoodIds: Set<String> = emptySet()
)

class NodeboxViewModel(app: Application) : AndroidViewModel(app) {
    private val db = NodeboxDatabase.getInstance(app)
    private val repo = KnowledgeRepository(app, db.knowledgeDao())

    private val isIndexingFlow = MutableStateFlow(true)
    private val bannerFlow = MutableStateFlow("Indexing bundled Markdown library...")

    val themeMode: StateFlow<ReaderThemeMode> = repo.themeModeFlow.stateIn(
        viewModelScope,
        SharingStarted.WhileSubscribed(5000),
        ReaderThemeMode.DARK
    )

    val fontSizeSp: StateFlow<Float> = repo.fontSizeSpFlow.stateIn(
        viewModelScope,
        SharingStarted.WhileSubscribed(5000),
        17.5f
    )

    val progressById: StateFlow<Map<String, UserProgressEntity>> = repo.observeAllProgress()
        .combine(MutableStateFlow(Unit)) { list, _ -> list.associateBy { it.nodeId } }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyMap())

    val allSummaries: StateFlow<List<NodeSummaryRow>> = repo.observeAllSummaries()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val hubState: StateFlow<HubState> = combine(
        isIndexingFlow,
        bannerFlow,
        repo.safFolderLabelFlow,
        allSummaries,
        progressById
    ) { indexing, banner, safLabel, summaries, progressMap ->
        val understoodIds = progressMap.values.filter { it.isUnderstood }.map { it.nodeId }.toSet()
        val orderedTopics = listOf(
            "llm-architecture",
            "mcp-and-tooling",
            "ml-math-intuition",
            "autonomous-workflows",
            "researcher-mindset"
        )
        val grouped = summaries.groupBy { it.topicSlug }
        val cards = orderedTopics.mapNotNull { slug ->
            val items = grouped[slug] ?: return@mapNotNull null
            TopicProgressCard(
                topicSlug = slug,
                title = items.first().topic,
                totalNodes = items.size,
                understoodNodes = items.count { it.id in understoodIds },
                tierTotals = (1..4).associateWith { t -> items.count { it.depthTier == t } },
                tierUnderstood = (1..4).associateWith { t -> items.count { it.depthTier == t && it.id in understoodIds } }
            )
        }

        val lastOpenedId = progressMap.values.maxByOrNull { it.lastOpenedMs }?.nodeId
        val continueNode = summaries.firstOrNull { it.id == lastOpenedId }
            ?: summaries.firstOrNull { it.id !in understoodIds && it.depthTier == 1 }
            ?: summaries.firstOrNull()

        HubState(
            isIndexing = indexing,
            indexBanner = banner,
            safLabel = safLabel,
            topics = cards,
            continueNode = continueNode,
            allNodes = summaries,
            understoodIds = understoodIds
        )
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), HubState())

    private val searchResultsFlow = MutableStateFlow<List<NodeSummaryRow>>(emptyList())
    val searchResults: StateFlow<List<NodeSummaryRow>> = searchResultsFlow

    init {
        viewModelScope.launch {
            isIndexingFlow.value = true
            runCatching { repo.syncBundledAndLocalKnowledge() }
                .onSuccess { report ->
                    bannerFlow.value = "${report.totalCells} offline cells ready (${report.sourceLabel})"
                }
                .onFailure { err ->
                    bannerFlow.value = "Index warning: ${err.message}"
                }
            isIndexingFlow.value = false
            runSearch("", null, null)
        }
    }

    fun observeNode(nodeId: String): Flow<NodeEntity?> = repo.observeNode(nodeId)
    fun observeCitations(nodeId: String): Flow<List<CitationEntity>> = repo.observeCitations(nodeId)

    fun markNodeOpened(nodeId: String) {
        viewModelScope.launch {
            val cur = progressById.value[nodeId]?.isUnderstood ?: false
            repo.recordNodeOpened(nodeId, cur)
        }
    }

    fun toggleUnderstood(nodeId: String, understood: Boolean) {
        viewModelScope.launch {
            repo.setNodeUnderstood(nodeId, understood)
        }
    }

    fun updateTheme(mode: ReaderThemeMode) {
        viewModelScope.launch { repo.setThemeMode(mode) }
    }

    fun updateFontSize(sp: Float) {
        viewModelScope.launch { repo.setFontSizeSp(sp) }
    }

    fun runSearch(query: String, topicSlug: String?, depthTier: Int?) {
        viewModelScope.launch {
            searchResultsFlow.value = repo.searchOffline(query, topicSlug, depthTier)
        }
    }

    fun importSafFolder(uri: Uri) {
        viewModelScope.launch {
            isIndexingFlow.value = true
            bannerFlow.value = "Importing & hashing SAF folder..."
            runCatching { repo.importFromSafTree(uri) }
                .onSuccess { report ->
                    bannerFlow.value = "Synced ${report.totalCells} cells (${report.updatedCells} updated via SAF)"
                }
                .onFailure { err ->
                    bannerFlow.value = "SAF sync error: ${err.message}"
                }
            isIndexingFlow.value = false
        }
    }
}
