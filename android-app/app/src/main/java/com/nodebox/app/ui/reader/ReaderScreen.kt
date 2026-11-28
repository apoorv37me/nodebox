package com.nodebox.app.ui.reader

import android.graphics.Typeface
import android.text.TextPaint
import android.text.method.LinkMovementMethod
import android.util.TypedValue
import android.widget.TextView
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.MenuBook
import androidx.compose.material.icons.filled.ArrowDownward
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.FormatSize
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material3.AssistChip
import androidx.compose.material3.BottomAppBar
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import com.nodebox.app.data.db.CitationEntity
import com.nodebox.app.data.db.NodeEntity
import com.nodebox.app.data.db.NodeSummaryRow
import com.nodebox.app.data.model.ContentSegment
import com.nodebox.app.data.model.ReaderThemeMode
import com.nodebox.app.data.parser.MarkdownCellParser
import com.nodebox.app.ui.NodeboxViewModel
import com.nodebox.app.ui.theme.LocalNodeboxColors
import com.nodebox.app.ui.theme.tierAccentColor
import io.noties.markwon.AbstractMarkwonPlugin
import io.noties.markwon.LinkResolverDef
import io.noties.markwon.Markwon
import io.noties.markwon.MarkwonConfiguration
import io.noties.markwon.core.MarkwonTheme
import io.noties.markwon.ext.latex.JLatexMathPlugin
import io.noties.markwon.ext.tables.TablePlugin
import io.noties.markwon.ext.tables.TableTheme
import io.noties.markwon.inlineparser.MarkwonInlineParserPlugin

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ReaderScreen(
    nodeId: String,
    viewModel: NodeboxViewModel,
    allSummaries: List<NodeSummaryRow>,
    onBack: () -> Unit,
    onOpenTopicDag: (String) -> Unit,
    onNavigateToNode: (String) -> Unit
) {
    val node by viewModel.observeNode(nodeId).collectAsState(initial = null)
    val citations by viewModel.observeCitations(nodeId).collectAsState(initial = emptyList())
    val progressMap by viewModel.progressById.collectAsState()
    val themeMode by viewModel.themeMode.collectAsState()
    val fontSizeSp by viewModel.fontSizeSp.collectAsState()

    var showTypographySheet by remember { mutableStateOf(false) }
    var provenanceOpen by remember { mutableStateOf(false) }
    var focusedCitationRef by remember { mutableStateOf<Int?>(null) }

    val isUnderstood = progressMap[nodeId]?.isUnderstood ?: false

    LaunchedEffect(nodeId) {
        viewModel.markNodeOpened(nodeId)
    }

    val currentNode = node
    if (currentNode == null) {
        Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            Text("Loading offline cell...")
        }
        return
    }

    val summariesById = remember(allSummaries) { allSummaries.associateBy { it.id } }
    val stepDownNode = remember(currentNode, summariesById) {
        findStepDownTarget(currentNode, summariesById)
    }
    val goDeeperNode = remember(currentNode, summariesById) {
        findGoDeeperTarget(currentNode, summariesById)
    }
    val crossNodes = remember(currentNode, summariesById) {
        currentNode.crossLinksCsv.split(",").filter { it.isNotBlank() }.mapNotNull { summariesById[it] }
    }

    val segments = remember(currentNode.id, currentNode.contentHash) {
        MarkdownCellParser.splitBodySegments(currentNode.markdownBody)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Text(
                        text = currentNode.topic,
                        style = MaterialTheme.typography.titleSmall,
                        modifier = Modifier.clickable { onOpenTopicDag(currentNode.topicSlug) }
                    )
                },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back")
                    }
                },
                actions = {
                    TextButton(onClick = { onOpenTopicDag(currentNode.topicSlug) }) {
                        Text("DAG Map")
                    }
                    IconButton(onClick = { showTypographySheet = !showTypographySheet }) {
                        Icon(Icons.Default.FormatSize, contentDescription = "Reader Theme & Font Size")
                    }
                }
            )
        },
        bottomBar = {
            BottomAppBar(
                containerColor = MaterialTheme.colorScheme.surface,
                tonalElevation = 4.dp
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 14.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Surface(
                        color = MaterialTheme.colorScheme.primaryContainer,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.clickable {
                            focusedCitationRef = null
                            provenanceOpen = true
                        }
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Icon(
                                Icons.AutoMirrored.Filled.MenuBook,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onPrimaryContainer
                            )
                            Spacer(Modifier.width(8.dp))
                            Text(
                                text = "Verified Sources (${citations.size})",
                                fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.onPrimaryContainer
                            )
                        }
                    }

                    FilterChip(
                        selected = isUnderstood,
                        onClick = { viewModel.toggleUnderstood(currentNode.id, !isUnderstood) },
                        leadingIcon = {
                            Icon(
                                if (isUnderstood) Icons.Filled.CheckCircle else Icons.Outlined.CheckCircle,
                                contentDescription = null
                            )
                        },
                        label = { Text(if (isUnderstood) "Understood" else "Mark Understood") }
                    )
                }
            }
        }
    ) { innerPadding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
                .padding(innerPadding),
            contentPadding = PaddingValues(horizontal = 20.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            // Live Font Size & Theme Bar (Light / Sepia / Dark / AMOLED)
            if (showTypographySheet) {
                item {
                    ReaderAppearanceControls(
                        currentTheme = themeMode,
                        fontSizeSp = fontSizeSp,
                        onThemeChange = viewModel::updateTheme,
                        onFontSizeChange = viewModel::updateFontSize
                    )
                }
            }

            // Header Pills: Depth Tier Badge, Read Time, Step Down / Go Deeper Chips
            item {
                val isDark = LocalNodeboxColors.current.isDark
                val accent = tierAccentColor(currentNode.depthTier, isDark)
                Column {
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(8.dp))
                                .background(accent.copy(alpha = 0.16f))
                                .padding(horizontal = 10.dp, vertical = 5.dp)
                        ) {
                            Text(
                                text = "Tier ${currentNode.depthTier} · ${currentNode.depthLabel}",
                                color = accent,
                                fontWeight = FontWeight.Bold,
                                style = MaterialTheme.typography.labelMedium
                            )
                        }
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(8.dp))
                                .background(MaterialTheme.colorScheme.surfaceVariant)
                                .padding(horizontal = 10.dp, vertical = 5.dp)
                        ) {
                            Text(
                                text = "${currentNode.readTimeMins} min read",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }

                    Spacer(Modifier.height(12.dp))
                    Text(
                        text = currentNode.title,
                        style = MaterialTheme.typography.headlineSmall,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onBackground,
                        lineHeight = 32.sp
                    )
                    Spacer(Modifier.height(12.dp))

                    // Step Down a Tier / Go Deeper Quick-Jump Ladder Chips
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        if (stepDownNode != null) {
                            AssistChip(
                                onClick = { onNavigateToNode(stepDownNode.id) },
                                leadingIcon = {
                                    Icon(Icons.Default.ArrowUpward, contentDescription = null)
                                },
                                label = {
                                    Text("Step Down a Tier (T${stepDownNode.depthTier} ${stepDownNode.depthLabel})")
                                }
                            )
                        }
                        if (goDeeperNode != null) {
                            AssistChip(
                                onClick = { onNavigateToNode(goDeeperNode.id) },
                                leadingIcon = {
                                    Icon(Icons.Default.ArrowDownward, contentDescription = null)
                                },
                                label = {
                                    Text("Go Deeper (T${goDeeperNode.depthTier} ${goDeeperNode.depthLabel})")
                                }
                            )
                        }
                        crossNodes.forEach { portal ->
                            AssistChip(
                                onClick = { onNavigateToNode(portal.id) },
                                label = { Text("⇄ ${portal.topic} (T${portal.depthTier})") }
                            )
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                    HorizontalDivider(color = LocalNodeboxColors.current.subtleBorder)
                }
            }

            // Native 100% Offline Markwon 4.6.2 + JLaTeXMath + Horizontally Scrollable Code Blocks
            items(
                items = segments.mapIndexed { idx, seg -> idx to seg },
                key = { "${currentNode.id}_seg_${it.first}" }
            ) { (_, segment) ->
                when (segment) {
                    is ContentSegment.MarkdownProse -> {
                        MarkwonLatexBlock(
                            markdown = segment.markdown,
                            fontSizeSp = fontSizeSp,
                            onCitationTapped = { refNum ->
                                focusedCitationRef = refNum
                                provenanceOpen = true
                            }
                        )
                    }
                    is ContentSegment.CodeBlock -> {
                        ScrollableCodeCard(
                            language = segment.language,
                            code = segment.code,
                            fontSizeSp = (fontSizeSp - 2.5f).coerceAtLeast(12.5f)
                        )
                    }
                }
            }

            item {
                Spacer(Modifier.height(24.dp))
            }
        }
    }

    // Offline Provenance ModalBottomSheet Drawer
    if (provenanceOpen) {
        ModalBottomSheet(
            onDismissRequest = { provenanceOpen = false },
            containerColor = MaterialTheme.colorScheme.surface
        ) {
            OfflineProvenanceDrawerContent(
                citations = citations,
                focusedRef = focusedCitationRef,
                onClearFilter = { focusedCitationRef = null }
            )
        }
    }
}

private fun findStepDownTarget(
    current: NodeEntity,
    byId: Map<String, NodeSummaryRow>
): NodeSummaryRow? {
    val prereqs = current.prerequisitesCsv.split(",").filter { it.isNotBlank() }.mapNotNull { byId[it] }
    return prereqs.filter { it.depthTier < current.depthTier }.maxByOrNull { it.depthTier }
        ?: prereqs.firstOrNull()
}

private fun findGoDeeperTarget(
    current: NodeEntity,
    byId: Map<String, NodeSummaryRow>
): NodeSummaryRow? {
    val nexts = current.leadsToCsv.split(",").filter { it.isNotBlank() }.mapNotNull { byId[it] }
    return nexts.filter { it.depthTier > current.depthTier }.minByOrNull { it.depthTier }
        ?: nexts.firstOrNull()
}

@Composable
private fun ReaderAppearanceControls(
    currentTheme: ReaderThemeMode,
    fontSizeSp: Float,
    onThemeChange: (ReaderThemeMode) -> Unit,
    onFontSizeChange: (Float) -> Unit
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier
            .fillMaxWidth()
            .border(1.dp, LocalNodeboxColors.current.subtleBorder, RoundedCornerShape(14.dp))
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            Text("Reading Theme", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ReaderThemeMode.entries.forEach { mode ->
                    FilterChip(
                        selected = mode == currentTheme,
                        onClick = { onThemeChange(mode) },
                        label = { Text(mode.label) }
                    )
                }
            }
            Spacer(Modifier.height(10.dp))
            Text(
                text = "Body Font Size: ${"%.1f".format(fontSizeSp)} sp (1.6x line height)",
                style = MaterialTheme.typography.labelMedium
            )
            Slider(
                value = fontSizeSp,
                onValueChange = onFontSizeChange,
                valueRange = 14f..24f
            )
        }
    }
}

@Composable
private fun MarkwonLatexBlock(
    markdown: String,
    fontSizeSp: Float,
    onCitationTapped: (Int) -> Unit
) {
    val context = LocalContext.current
    val density = LocalDensity.current
    val textColorArgb = MaterialTheme.colorScheme.onBackground.toArgb()
    val linkColorArgb = MaterialTheme.colorScheme.primary.toArgb()
    val codeBgArgb = LocalNodeboxColors.current.codeBackground.toArgb()
    val borderArgb = LocalNodeboxColors.current.subtleBorder.toArgb()

    val textSizePx = with(density) { fontSizeSp.sp.toPx() }

    val markwon = remember(fontSizeSp, textColorArgb, linkColorArgb, codeBgArgb, borderArgb) {
        val tableTheme = TableTheme.Builder()
            .tableBorderColor(borderArgb)
            .tableBorderWidth(with(density) { 1.dp.toPx().toInt().coerceAtLeast(1) })
            .tableCellPadding(with(density) { 8.dp.toPx().toInt() })
            .tableHeaderRowBackgroundColor(codeBgArgb)
            .build()

        Markwon.builder(context)
            .usePlugin(MarkwonInlineParserPlugin.create())
            .usePlugin(
                JLatexMathPlugin.create(textSizePx) { builder ->
                    builder.inlinesEnabled(true)
                    builder.theme().textColor(textColorArgb)
                }
            )
            .usePlugin(TablePlugin.create(tableTheme))
            .usePlugin(object : AbstractMarkwonPlugin() {
                override fun configureTheme(builder: MarkwonTheme.Builder) {
                    builder
                        .linkColor(linkColorArgb)
                        .codeBackgroundColor(codeBgArgb)
                        .codeTextColor(textColorArgb)
                        .codeTypeface(Typeface.MONOSPACE)
                        .headingBreakHeight(0)
                        .thematicBreakColor(borderArgb)
                        .blockQuoteColor(linkColorArgb)
                }

                override fun configureConfiguration(builder: MarkwonConfiguration.Builder) {
                    builder.linkResolver(object : LinkResolverDef() {
                        override fun resolve(view: android.view.View, link: String) {
                            if (link.startsWith("nodebox://cite/")) {
                                val ref = link.removePrefix("nodebox://cite/").toIntOrNull()
                                if (ref != null) {
                                    onCitationTapped(ref)
                                }
                            }
                        }
                    })
                }
            })
            .build()
    }

    AndroidView(
        modifier = Modifier.fillMaxWidth(),
        factory = { ctx ->
            TextView(ctx).apply {
                movementMethod = LinkMovementMethod.getInstance()
                includeFontPadding = true
                // 1.6x generous phone reading line height
                setLineSpacing(0f, 1.6f)
            }
        },
        update = { tv ->
            tv.setTextColor(textColorArgb)
            tv.setLinkTextColor(linkColorArgb)
            tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, fontSizeSp)
            tv.setLineSpacing(0f, 1.6f)
            // Ensure TextPaint underline doesn't clutter [1] badges
            markwon.setMarkdown(tv, markdown)
        }
    )
}

@Composable
private fun ScrollableCodeCard(
    language: String,
    code: String,
    fontSizeSp: Float
) {
    val extColors = LocalNodeboxColors.current
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(extColors.codeBackground)
            .border(1.dp, extColors.subtleBorder, RoundedCornerShape(12.dp))
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .background(extColors.subtleBorder.copy(alpha = 0.35f))
                .padding(horizontal = 12.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Text(
                text = language.uppercase(),
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                fontWeight = FontWeight.SemiBold
            )
            Text(
                text = "Swipe horizontally →",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState())
                .padding(14.dp)
        ) {
            Text(
                text = code,
                fontFamily = FontFamily.Monospace,
                fontSize = fontSizeSp.sp,
                lineHeight = (fontSizeSp * 1.45f).sp,
                color = MaterialTheme.colorScheme.onSurface
            )
        }
    }
}

@Composable
private fun OfflineProvenanceDrawerContent(
    citations: List<CitationEntity>,
    focusedRef: Int?,
    onClearFilter: () -> Unit
) {
    val clipboard = LocalClipboardManager.current
    val extColors = LocalNodeboxColors.current
    val displayed = if (focusedRef != null) {
        val exact = citations.filter { it.ref == focusedRef }
        val others = citations.filter { it.ref != focusedRef }
        exact + others
    } else citations

    LazyColumn(
        contentPadding = PaddingValues(horizontal = 18.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        item {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column {
                    Text(
                        text = "Offline Provenance & Verbatim RAG Excerpts",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold
                    )
                    Text(
                        text = if (focusedRef != null) "Focused on inline citation [$focusedRef]" else "${citations.size} verified open-access sources",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                if (focusedRef != null) {
                    TextButton(onClick = onClearFilter) {
                        Text("Show All")
                    }
                }
            }
        }

        items(displayed, key = { it.ref }) { src ->
            val isHighlighted = focusedRef == src.ref
            Card(
                shape = RoundedCornerShape(14.dp),
                colors = CardDefaults.cardColors(
                    containerColor = if (isHighlighted) {
                        MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.45f)
                    } else {
                        MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.55f)
                    }
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(
                        width = if (isHighlighted) 2.dp else 1.dp,
                        color = if (isHighlighted) MaterialTheme.colorScheme.primary else extColors.subtleBorder,
                        shape = RoundedCornerShape(14.dp)
                    )
            ) {
                Column(modifier = Modifier.padding(14.dp)) {
                    Text(
                        text = "[${src.ref}] ${src.title}",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.Bold
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = "Location: ${src.location}",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.primary
                    )
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = src.note,
                        style = MaterialTheme.typography.bodySmall
                    )
                    Spacer(Modifier.height(10.dp))
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .background(extColors.quoteBackground)
                            .padding(12.dp)
                    ) {
                        Column {
                            Text(
                                text = "VERBATIM RAG EXCERPT",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.primary,
                                fontWeight = FontWeight.Bold
                            )
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = "“${src.excerpt}”",
                                style = MaterialTheme.typography.bodyMedium,
                                fontStyle = FontStyle.Italic
                            )
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            text = src.url,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.weight(1f)
                        )
                        IconButton(
                            onClick = { clipboard.setText(AnnotatedString(src.url)) }
                        ) {
                            Icon(Icons.Default.ContentCopy, contentDescription = "Copy Source URL")
                        }
                    }
                }
            }
        }

        item { Spacer(Modifier.height(24.dp)) }
    }
}
