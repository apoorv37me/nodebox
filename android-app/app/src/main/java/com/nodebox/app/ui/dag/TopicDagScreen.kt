package com.nodebox.app.ui.dag

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.CenterFocusStrong
import androidx.compose.material.icons.filled.SwapCalls
import androidx.compose.material3.AssistChip
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import com.nodebox.app.data.db.NodeSummaryRow
import com.nodebox.app.ui.theme.LocalNodeboxColors
import com.nodebox.app.ui.theme.tierAccentColor

private data class CanvasHitBox(
    val id: String,
    val rectWorld: Rect,
    val isPortal: Boolean = false
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TopicDagScreen(
    topicSlug: String,
    allNodes: List<NodeSummaryRow>,
    understoodIds: Set<String>,
    onBack: () -> Unit,
    onOpenNode: (String) -> Unit
) {
    val density = LocalDensity.current.density
    val isDark = LocalNodeboxColors.current.isDark
    val onSurfaceArgb = MaterialTheme.colorScheme.onSurface.toArgb()
    val subTextArgb = MaterialTheme.colorScheme.onSurfaceVariant.toArgb()
    val surfaceColor = MaterialTheme.colorScheme.surface
    val edgeColor = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.45f)

    val topicNodes = remember(allNodes, topicSlug) {
        allNodes.filter { it.topicSlug == topicSlug }
    }
    val nodesById = remember(allNodes) { allNodes.associateBy { it.id } }
    val topicTitle = topicNodes.firstOrNull()?.topic ?: topicSlug

    var scale by remember(topicSlug) { mutableFloatStateOf(0.85f) }
    var panOffset by remember(topicSlug) { mutableStateOf(Offset.Zero) }
    var viewportSize by remember { mutableStateOf(IntSize.Zero) }
    var highlightTier by remember { mutableStateOf<Int?>(null) }

    val cardW = 215f * density
    val cardH = 92f * density

    // Precompute world-space rectangles for nodes and dashed cross-topic portals
    val worldHitBoxes = remember(topicNodes, density, highlightTier) {
        val boxes = mutableListOf<CanvasHitBox>()
        for (n in topicNodes) {
            if (highlightTier != null && n.depthTier != highlightTier) continue
            val cx = n.layoutX * density
            val cy = n.layoutY * density
            val rect = Rect(cx - cardW / 2f, cy - cardH / 2f, cx + cardW / 2f, cy + cardH / 2f)
            boxes.add(CanvasHitBox(id = n.id, rectWorld = rect, isPortal = false))

            val crossTargets = n.crossLinksCsv.split(",").filter { it.isNotBlank() }
            if (crossTargets.isNotEmpty()) {
                val firstCross = crossTargets.first()
                val portalRect = Rect(
                    cx - cardW * 0.44f,
                    cy + cardH / 2f + 8f * density,
                    cx + cardW * 0.44f,
                    cy + cardH / 2f + 36f * density
                )
                boxes.add(CanvasHitBox(id = firstCross, rectWorld = portalRect, isPortal = true))
            }
        }
        boxes
    }

    val crossLinksInTopic = remember(topicNodes, nodesById) {
        topicNodes.flatMap { src ->
            src.crossLinksCsv.split(",").filter { it.isNotBlank() }.mapNotNull { tgtId ->
                nodesById[tgtId]?.let { tgt -> src to tgt }
            }
        }.distinctBy { it.first.id to it.second.id }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(topicTitle, fontWeight = FontWeight.Bold)
                        Text(
                            text = "${topicNodes.size} unlocked nodes · Pan & pinch to zoom",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back")
                    }
                },
                actions = {
                    IconButton(
                        onClick = {
                            scale = 0.85f
                            panOffset = Offset.Zero
                        }
                    ) {
                        Icon(Icons.Default.CenterFocusStrong, contentDescription = "Reset View")
                    }
                }
            )
        }
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
        ) {
            // Tier Band Jump & Filter Strip
            LazyRow(
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                item {
                    FilterChip(
                        selected = highlightTier == null,
                        onClick = { highlightTier = null },
                        label = { Text("All 4 Tiers") }
                    )
                }
                val tierLabels = listOf(
                    1 to "T1 Overview (Top)",
                    2 to "T2 Idea",
                    3 to "T3 Details",
                    4 to "T4 Engineering (Bottom)"
                )
                items(tierLabels) { (tier, label) ->
                    FilterChip(
                        selected = highlightTier == tier,
                        onClick = {
                            highlightTier = if (highlightTier == tier) null else tier
                            val firstInTier = topicNodes.firstOrNull { it.depthTier == tier }
                            if (firstInTier != null) {
                                panOffset = Offset(
                                    x = -firstInTier.layoutX * density * scale,
                                    y = (-firstInTier.layoutY * density + 180f * density) * scale
                                )
                            }
                        },
                        label = { Text(label) }
                    )
                }
            }

            // Interactive Pan-and-Zoom Layered DAG Canvas
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .background(MaterialTheme.colorScheme.background)
                    .onSizeChanged { viewportSize = it }
                    .pointerInput(topicSlug, highlightTier) {
                        detectTransformGestures { _, pan, zoom, _ ->
                            scale = (scale * zoom).coerceIn(0.32f, 2.2f)
                            panOffset += pan
                        }
                    }
                    .pointerInput(worldHitBoxes, scale, panOffset, viewportSize) {
                        detectTapGestures { tapOffset ->
                            val centerX = viewportSize.width / 2f
                            val originY = 48f * density
                            val worldX = (tapOffset.x - centerX - panOffset.x) / scale
                            val worldY = (tapOffset.y - originY - panOffset.y) / scale
                            val hit = worldHitBoxes.lastOrNull { it.rectWorld.contains(Offset(worldX, worldY)) }
                            if (hit != null) {
                                onOpenNode(hit.id)
                            }
                        }
                    }
            ) {
                Canvas(modifier = Modifier.fillMaxSize()) {
                    val centerX = size.width / 2f
                    val originY = 48f * density

                    fun toScreen(world: Offset): Offset = Offset(
                        x = centerX + panOffset.x + world.x * scale,
                        y = originY + panOffset.y + world.y * scale
                    )

                    // 1. Draw Tier Swimlane Bands (Tier 1 Top -> Tier 4 Bottom)
                    val tierGroups = topicNodes.groupBy { it.depthTier }
                    val tierTitles = mapOf(
                        1 to "TIER 1 · OVERVIEW (30,000-FT MAP)",
                        2 to "TIER 2 · IDEA (CORE INTUITION & WHY)",
                        3 to "TIER 3 · DETAILS (MECHANICS & MATH)",
                        4 to "TIER 4 · ENGINEERING (PRODUCTION & SYSTEMS)"
                    )
                    val bandLabelPaint = android.graphics.Paint().apply {
                        isAntiAlias = true
                        textSize = 11.5f * density * scale.coerceIn(0.65f, 1.3f)
                        isFakeBoldText = true
                    }

                    for (tier in 1..4) {
                        if (highlightTier != null && highlightTier != tier) continue
                        val group = tierGroups[tier].orEmpty()
                        if (group.isEmpty()) continue
                        val minY = (group.minOf { it.layoutY } * density) - cardH * 0.72f
                        val maxY = (group.maxOf { it.layoutY } * density) + cardH * 0.95f
                        val accent = tierAccentColor(tier, isDark)
                        val topScreen = toScreen(Offset(-2500f * density, minY))
                        val botScreen = toScreen(Offset(2500f * density, maxY))

                        drawRect(
                            color = accent.copy(alpha = 0.06f),
                            topLeft = Offset(0f, topScreen.y),
                            size = Size(size.width, (botScreen.y - topScreen.y).coerceAtLeast(20f))
                        )
                        bandLabelPaint.color = accent.toArgb()
                        drawContext.canvas.nativeCanvas.drawText(
                            tierTitles[tier] ?: "",
                            14f * density,
                            topScreen.y + 18f * density,
                            bandLabelPaint
                        )
                    }

                    // 2. Draw Directed Bezier Edges (Tier 1 -> Tier 2 -> Tier 3 -> Tier 4)
                    val visibleMap = topicNodes
                        .filter { highlightTier == null || it.depthTier == highlightTier }
                        .associateBy { it.id }

                    for (src in visibleMap.values) {
                        val targets = src.leadsToCsv.split(",").filter { it.isNotBlank() }
                        for (tid in targets) {
                            val dst = visibleMap[tid] ?: continue
                            val start = toScreen(Offset(src.layoutX * density, src.layoutY * density + cardH / 2f))
                            val end = toScreen(Offset(dst.layoutX * density, dst.layoutY * density - cardH / 2f))
                            val midY = (start.y + end.y) / 2f
                            val path = Path().apply {
                                moveTo(start.x, start.y)
                                cubicTo(start.x, midY, end.x, midY, end.x, end.y)
                            }
                            drawPath(
                                path = path,
                                color = edgeColor,
                                style = Stroke(width = (2.2f * density * scale).coerceIn(1.5f, 6f))
                            )
                            // Arrowhead at destination top
                            val arrowSize = 6f * density * scale.coerceIn(0.6f, 1.4f)
                            val arrow = Path().apply {
                                moveTo(end.x, end.y)
                                lineTo(end.x - arrowSize, end.y - arrowSize * 1.4f)
                                lineTo(end.x + arrowSize, end.y - arrowSize * 1.4f)
                                close()
                            }
                            drawPath(path = arrow, color = edgeColor)
                        }
                    }

                    // 3. Draw Node Cards + Unread-Prereq Badges + Dashed Cross-Topic Portals
                    val titlePaint = android.graphics.Paint().apply {
                        isAntiAlias = true
                        color = onSurfaceArgb
                        isFakeBoldText = true
                    }
                    val metaPaint = android.graphics.Paint().apply {
                        isAntiAlias = true
                        color = subTextArgb
                    }
                    val dashedStroke = Stroke(
                        width = 1.8f * density,
                        pathEffect = PathEffect.dashPathEffect(floatArrayOf(10f * density, 7f * density), 0f)
                    )

                    for (n in visibleMap.values) {
                        val topLeft = toScreen(
                            Offset(n.layoutX * density - cardW / 2f, n.layoutY * density - cardH / 2f)
                        )
                        val w = cardW * scale
                        val h = cardH * scale
                        // Viewport culling for smooth 60fps rendering even at 200 nodes/topic
                        if (topLeft.x + w < -40f || topLeft.x > size.width + 40f ||
                            topLeft.y + h < -60f || topLeft.y > size.height + 80f
                        ) continue

                        val accent = tierAccentColor(n.depthTier, isDark)
                        val isDone = n.id in understoodIds
                        val prereqIds = n.prerequisitesCsv.split(",").filter { it.isNotBlank() }
                        val unreadPrereqs = prereqIds.count { it !in understoodIds }

                        drawRoundRect(
                            color = surfaceColor,
                            topLeft = topLeft,
                            size = Size(w, h),
                            cornerRadius = CornerRadius(14f * density * scale)
                        )
                        drawRoundRect(
                            color = if (isDone) accent else accent.copy(alpha = 0.65f),
                            topLeft = topLeft,
                            size = Size(w, h),
                            cornerRadius = CornerRadius(14f * density * scale),
                            style = Stroke(width = (if (isDone) 3f else 1.7f) * density)
                        )

                        if (scale >= 0.42f) {
                            titlePaint.textSize = 12.5f * density * scale
                            metaPaint.textSize = 10.5f * density * scale
                            val pad = 10f * density * scale

                            val statusTag = if (isDone) "✓ Understood" else "${n.readTimeMins}m"
                            val headerLine = "T${n.depthTier} ${n.depthLabel} · $statusTag"
                            metaPaint.color = accent.toArgb()
                            drawContext.canvas.nativeCanvas.drawText(
                                headerLine,
                                topLeft.x + pad,
                                topLeft.y + 18f * density * scale,
                                metaPaint
                            )

                            val cleanTitle = if (n.title.length > 30) n.title.take(28) + "…" else n.title
                            val line2 = if (n.title.length > 30) n.title.drop(28).take(28) else ""
                            drawContext.canvas.nativeCanvas.drawText(
                                cleanTitle,
                                topLeft.x + pad,
                                topLeft.y + 39f * density * scale,
                                titlePaint
                            )
                            if (line2.isNotEmpty()) {
                                drawContext.canvas.nativeCanvas.drawText(
                                    line2,
                                    topLeft.x + pad,
                                    topLeft.y + 56f * density * scale,
                                    titlePaint
                                )
                            }

                            // Non-blocking unread-prerequisite badge
                            metaPaint.color = subTextArgb
                            val prereqNote = if (unreadPrereqs > 0) {
                                "$unreadPrereqs unread prereq${if (unreadPrereqs > 1) "s" else ""} (unlocked)"
                            } else {
                                "Ready · Tap to read"
                            }
                            drawContext.canvas.nativeCanvas.drawText(
                                prereqNote,
                                topLeft.x + pad,
                                topLeft.y + h - 10f * density * scale,
                                metaPaint
                            )
                        }

                        // Dashed Cross-Topic Portal Pill below node if cross_topic_links exist
                        val crossTargets = n.crossLinksCsv.split(",").filter { it.isNotBlank() }
                        if (crossTargets.isNotEmpty()) {
                            val targetNode = nodesById[crossTargets.first()]
                            val pTopLeft = toScreen(
                                Offset(
                                    n.layoutX * density - cardW * 0.44f,
                                    n.layoutY * density + cardH / 2f + 8f * density
                                )
                            )
                            val pw = cardW * 0.88f * scale
                            val ph = 28f * density * scale
                            drawRoundRect(
                                color = accent.copy(alpha = 0.12f),
                                topLeft = pTopLeft,
                                size = Size(pw, ph),
                                cornerRadius = CornerRadius(10f * density * scale)
                            )
                            drawRoundRect(
                                color = accent,
                                topLeft = pTopLeft,
                                size = Size(pw, ph),
                                cornerRadius = CornerRadius(10f * density * scale),
                                style = dashedStroke
                            )
                            if (scale >= 0.48f) {
                                metaPaint.color = accent.toArgb()
                                val portalText = "⇄ Portal: ${targetNode?.topic ?: crossTargets.first()}"
                                drawContext.canvas.nativeCanvas.drawText(
                                    portalText.take(30),
                                    pTopLeft.x + 8f * density * scale,
                                    pTopLeft.y + 18f * density * scale,
                                    metaPaint
                                )
                            }
                        }
                    }
                }
            }

            // Bottom Cross-Topic Portal Quick-Jump Bar
            if (crossLinksInTopic.isNotEmpty()) {
                Surface(
                    tonalElevation = 3.dp,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(
                                Icons.Default.SwapCalls,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.primary
                            )
                            Spacer(Modifier.width(6.dp))
                            Text(
                                text = "Cross-Topic Portals (${crossLinksInTopic.size})",
                                style = MaterialTheme.typography.labelMedium,
                                fontWeight = FontWeight.SemiBold
                            )
                        }
                        LazyRow(
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            contentPadding = PaddingValues(top = 4.dp)
                        ) {
                            items(crossLinksInTopic) { (_, target) ->
                                val dashColor = MaterialTheme.colorScheme.primary
                                Box(
                                    modifier = Modifier
                                        .drawBehind {
                                            drawRoundRect(
                                                color = dashColor,
                                                cornerRadius = CornerRadius(20f, 20f),
                                                style = Stroke(
                                                    width = 2.5f,
                                                    pathEffect = PathEffect.dashPathEffect(floatArrayOf(12f, 8f))
                                                )
                                            )
                                        }
                                        .clickable { onOpenNode(target.id) }
                                        .padding(horizontal = 12.dp, vertical = 6.dp)
                                ) {
                                    Text(
                                        text = "⇄ ${target.topic} · T${target.depthTier}: ${target.title.take(28)}…",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = dashColor
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
