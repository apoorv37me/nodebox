package com.nodebox.app.data.repo

import android.content.Context
import android.net.Uri
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import androidx.documentfile.provider.DocumentFile
import com.nodebox.app.data.db.CitationEntity
import com.nodebox.app.data.db.KnowledgeDao
import com.nodebox.app.data.db.NodeEntity
import com.nodebox.app.data.db.NodeSummaryRow
import com.nodebox.app.data.db.UserProgressEntity
import com.nodebox.app.data.layout.DagLayoutEngine
import com.nodebox.app.data.model.ParsedLearningCell
import com.nodebox.app.data.model.ReaderThemeMode
import com.nodebox.app.data.parser.MarkdownCellParser
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File

private val Context.dataStore by preferencesDataStore(name = "nodebox_reader_prefs")

data class IndexSyncReport(
    val totalCells: Int,
    val updatedCells: Int,
    val sourceLabel: String
)

class KnowledgeRepository(
    private val context: Context,
    private val dao: KnowledgeDao
) {
    private val KEY_THEME = stringPreferencesKey("reader_theme")
    private val KEY_FONT_SP = floatPreferencesKey("reader_font_sp")
    private val KEY_SAF_LABEL = stringPreferencesKey("saf_folder_label")

    val themeModeFlow: Flow<ReaderThemeMode> = context.dataStore.data.map { prefs ->
        val raw = prefs[KEY_THEME] ?: ReaderThemeMode.DARK.name
        runCatching { ReaderThemeMode.valueOf(raw) }.getOrDefault(ReaderThemeMode.DARK)
    }

    val fontSizeSpFlow: Flow<Float> = context.dataStore.data.map { prefs ->
        (prefs[KEY_FONT_SP] ?: 17.5f).coerceIn(14f, 24f)
    }

    val safFolderLabelFlow: Flow<String?> = context.dataStore.data.map { prefs ->
        prefs[KEY_SAF_LABEL]
    }

    suspend fun setThemeMode(mode: ReaderThemeMode) {
        context.dataStore.edit { it[KEY_THEME] = mode.name }
    }

    suspend fun setFontSizeSp(sp: Float) {
        context.dataStore.edit { it[KEY_FONT_SP] = sp.coerceIn(14f, 24f) }
    }

    fun observeAllSummaries(): Flow<List<NodeSummaryRow>> = dao.observeAllSummaries()
    fun observeTopicSummaries(topicSlug: String): Flow<List<NodeSummaryRow>> = dao.observeTopicSummaries(topicSlug)
    fun observeNode(nodeId: String): Flow<NodeEntity?> = dao.observeNode(nodeId)
    fun observeCitations(nodeId: String): Flow<List<CitationEntity>> = dao.observeCitations(nodeId)
    fun observeAllProgress(): Flow<List<UserProgressEntity>> = dao.observeAllProgress()

    suspend fun recordNodeOpened(nodeId: String, currentUnderstood: Boolean) {
        dao.upsertProgress(
            UserProgressEntity(
                nodeId = nodeId,
                isUnderstood = currentUnderstood,
                lastOpenedMs = System.currentTimeMillis()
            )
        )
    }

    suspend fun setNodeUnderstood(nodeId: String, understood: Boolean) {
        dao.upsertProgress(
            UserProgressEntity(
                nodeId = nodeId,
                isUnderstood = understood,
                lastOpenedMs = System.currentTimeMillis()
            )
        )
    }

    suspend fun searchOffline(
        rawQuery: String,
        topicSlug: String?,
        depthTier: Int?
    ): List<NodeSummaryRow> = withContext(Dispatchers.IO) {
        val fts = MarkdownCellParser.buildFtsQuery(rawQuery)
        if (fts.isBlank()) {
            dao.filterNodesWithoutQuery(topicSlug, depthTier)
        } else {
            dao.searchNodesFts(fts, topicSlug, depthTier)
        }
    }

    /**
     * Incrementally indexes bundled APK assets/knowledge/ overlaid with any SAF-imported
     * Markdown files cached in internal storage, re-indexing ONLY changed SHA-256 file hashes.
     */
    suspend fun syncBundledAndLocalKnowledge(): IndexSyncReport = withContext(Dispatchers.IO) {
        val layoutLookup = mutableMapOf<String, Triple<Float, Float, Int>>()
        val rawMarkdownByRelPath = linkedMapOf<String, String>()

        // 1. Load bundled assets/knowledge/
        val assetManager = context.assets
        runCatching {
            assetManager.open("knowledge/graph_manifest.json").bufferedReader().use { reader ->
                parseManifestLayouts(reader.readText(), layoutLookup)
            }
        }

        val assetSubdirs = assetManager.list("knowledge").orEmpty()
        for (entry in assetSubdirs) {
            if (entry.endsWith(".json")) continue
            val children = assetManager.list("knowledge/$entry").orEmpty()
            for (file in children) {
                if (file.endsWith(".md")) {
                    val rel = "$entry/$file"
                    val content = assetManager.open("knowledge/$rel").bufferedReader().use { it.readText() }
                    rawMarkdownByRelPath[rel] = content
                }
            }
        }

        // 2. Overlay SAF-imported local folder cache if present
        val safMirrorDir = File(context.filesDir, "saf_knowledge")
        var hasSafOverlay = false
        if (safMirrorDir.exists()) {
            val safManifest = File(safMirrorDir, "graph_manifest.json")
            if (safManifest.exists()) {
                runCatching { parseManifestLayouts(safManifest.readText(), layoutLookup) }
            }
            safMirrorDir.walkTopDown()
                .filter { it.isFile && it.extension.equals("md", ignoreCase = true) }
                .forEach { mdFile ->
                    val rel = mdFile.relativeTo(safMirrorDir).invariantSeparatorsPath
                    rawMarkdownByRelPath[rel] = mdFile.readText(Charsets.UTF_8)
                    hasSafOverlay = true
                }
        }

        indexRawMapIncrementally(
            rawMarkdownByRelPath = rawMarkdownByRelPath,
            layoutLookup = layoutLookup,
            sourceLabel = if (hasSafOverlay) "Bundled + SAF Local Overlay" else "Bundled Offline Library"
        )
    }

    /**
     * Imports/updates a local folder selected via Android Storage Access Framework (SAF),
     * mirroring .md and graph_manifest.json files into app-private storage and incrementally re-indexing Room.
     */
    suspend fun importFromSafTree(treeUri: Uri): IndexSyncReport = withContext(Dispatchers.IO) {
        val rootDoc = DocumentFile.fromTreeUri(context, treeUri)
            ?: throw IllegalArgumentException("Unable to open selected folder URI")

        val safMirrorDir = File(context.filesDir, "saf_knowledge").apply { mkdirs() }
        var importedFiles = 0

        fun walkDoc(dir: DocumentFile, relPrefix: String) {
            for (child in dir.listFiles()) {
                val name = child.name ?: continue
                if (child.isDirectory) {
                    walkDoc(child, if (relPrefix.isEmpty()) name else "$relPrefix/$name")
                } else if (name.endsWith(".md", ignoreCase = true) || name == "graph_manifest.json") {
                    val relPath = if (relPrefix.isEmpty()) name else "$relPrefix/$name"
                    val outFile = File(safMirrorDir, relPath)
                    outFile.parentFile?.mkdirs()
                    context.contentResolver.openInputStream(child.uri)?.use { input ->
                        outFile.outputStream().use { output -> input.copyTo(output) }
                        importedFiles++
                    }
                }
            }
        }

        walkDoc(rootDoc, "")
        val label = "${rootDoc.name ?: "Local Folder"} ($importedFiles files)"
        context.dataStore.edit { it[KEY_SAF_LABEL] = label }
        syncBundledAndLocalKnowledge()
    }

    private suspend fun indexRawMapIncrementally(
        rawMarkdownByRelPath: Map<String, String>,
        layoutLookup: Map<String, Triple<Float, Float, Int>>,
        sourceLabel: String
    ): IndexSyncReport {
        val existingHashes = dao.getAllHashes().associate { it.id to it.contentHash }
        val changedCells = mutableListOf<ParsedLearningCell>()
        val seenIds = mutableSetOf<String>()
        val cellsMissingManifestLayout = mutableListOf<ParsedLearningCell>()

        for ((_, rawMd) in rawMarkdownByRelPath) {
            val hash = MarkdownCellParser.sha256Hex(rawMd)
            // Fast-path ID extraction before full YAML parse if unchanged
            val quickIdMatch = Regex("""(?m)^id:\s*["']?([a-zA-Z0-9_\-]+)["']?\s*$""").find(rawMd)
            val quickId = quickIdMatch?.groupValues?.get(1)
            if (quickId != null && existingHashes[quickId] == hash) {
                seenIds.add(quickId)
                continue
            }

            val parsed = runCatching {
                val pre = if (quickId != null) layoutLookup[quickId] else null
                MarkdownCellParser.parseCell(rawMd, pre)
            }.getOrNull() ?: continue

            seenIds.add(parsed.id)
            val finalCell = if (parsed.layoutX == null && layoutLookup.containsKey(parsed.id)) {
                val pre = layoutLookup.getValue(parsed.id)
                parsed.copy(layoutX = pre.first, layoutY = pre.second, subRank = pre.third)
            } else {
                parsed
            }

            if (finalCell.layoutX == null || finalCell.layoutY == null) {
                cellsMissingManifestLayout.add(finalCell)
            } else {
                changedCells.add(finalCell)
            }
        }

        // Compute fallback Tier-Banded DAG coordinates for any custom SAF-dropped Markdown cells
        if (cellsMissingManifestLayout.isNotEmpty()) {
            val byTopic = cellsMissingManifestLayout.groupBy { it.topicSlug }
            for ((_, topicList) in byTopic) {
                val computed = DagLayoutEngine.computeTopicLayout(topicList)
                for (c in topicList) {
                    val coord = computed[c.id]
                    changedCells.add(
                        c.copy(
                            layoutX = coord?.xDp ?: 0f,
                            layoutY = coord?.yDp ?: (c.depthTier * 220f),
                            subRank = coord?.subRank ?: 0
                        )
                    )
                }
            }
        }

        if (changedCells.isNotEmpty()) {
            for (batch in changedCells.chunked(100)) {
                val nodeEntities = batch.map { c ->
                    NodeEntity(
                        id = c.id,
                        title = c.title,
                        topic = c.topic,
                        topicSlug = c.topicSlug,
                        depthTier = c.depthTier,
                        depthLabel = c.depthLabel,
                        readTimeMins = c.readTimeMins,
                        prerequisitesCsv = c.prerequisites.joinToString(","),
                        leadsToCsv = c.leadsTo.joinToString(","),
                        crossLinksCsv = c.crossTopicLinks.joinToString(","),
                        markdownBody = c.markdownBody,
                        contentHash = c.contentHash,
                        layoutX = c.layoutX ?: 0f,
                        layoutY = c.layoutY ?: (c.depthTier * 220f),
                        subRank = c.subRank
                    )
                }
                val citationEntities = batch.flatMap { c ->
                    c.sources.map { s ->
                        CitationEntity(
                            nodeId = c.id,
                            ref = s.ref,
                            title = s.title,
                            url = s.url,
                            location = s.location,
                            note = s.note,
                            excerpt = s.excerpt
                        )
                    }
                }
                dao.deleteCitationsForNodes(batch.map { it.id })
                dao.upsertNodes(nodeEntities)
                dao.upsertCitations(citationEntities)
            }
            dao.rebuildFts()
        }

        return IndexSyncReport(
            totalCells = seenIds.size,
            updatedCells = changedCells.size,
            sourceLabel = sourceLabel
        )
    }

    private fun parseManifestLayouts(
        jsonText: String,
        out: MutableMap<String, Triple<Float, Float, Int>>
    ) {
        val root = JSONObject(jsonText)
        val nodes = root.optJSONArray("nodes") ?: return
        for (i in 0 until nodes.length()) {
            val item = nodes.getJSONObject(i)
            val id = item.optString("id")
            val layout = item.optJSONObject("layout") ?: continue
            if (id.isNotEmpty()) {
                val x = layout.optDouble("x_dp", 0.0).toFloat()
                val y = layout.optDouble("y_dp", 90.0).toFloat()
                val sr = layout.optInt("sub_rank", 0)
                out[id] = Triple(x, y, sr)
            }
        }
    }
}
