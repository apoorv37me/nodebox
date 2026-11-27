package com.nodebox.app.data.layout

import com.nodebox.app.data.model.ParsedLearningCell

data class ComputedNodeLayout(
    val xDp: Float,
    val yDp: Float,
    val subRank: Int
)

/**
 * Tier-Banded Sugiyama Barycentric DAG layout engine used both as an on-device fallback
 * for SAF-imported Markdown folders (when graph_manifest.json is absent or outdated)
 * and verified in JVM unit tests.
 */
object DagLayoutEngine {

    fun computeTopicLayout(cells: List<ParsedLearningCell>): Map<String, ComputedNodeLayout> {
        if (cells.isEmpty()) return emptyMap()
        val byId = cells.associateBy { it.id }
        val ids = byId.keys

        val preds = ids.associateWith { mutableSetOf<String>() }
        val succs = ids.associateWith { mutableSetOf<String>() }

        for (cell in cells) {
            for (p in cell.prerequisites) {
                if (p in ids && p != cell.id) {
                    preds.getValue(cell.id).add(p)
                    succs.getValue(p).add(cell.id)
                }
            }
            for (s in cell.leadsTo) {
                if (s in ids && s != cell.id) {
                    succs.getValue(cell.id).add(s)
                    preds.getValue(s).add(cell.id)
                }
            }
        }

        // Kahn's topological sort (gracefully handles arbitrary valid DAGs)
        val inDegree = ids.associateWith { preds.getValue(it).size }.toMutableMap()
        val queue = ArrayDeque(inDegree.filterValues { it == 0 }.keys.sorted())
        val topo = mutableListOf<String>()
        while (queue.isNotEmpty()) {
            val u = queue.removeFirst()
            topo.add(u)
            for (v in succs.getValue(u).sorted()) {
                val nextDeg = (inDegree[v] ?: 1) - 1
                inDegree[v] = nextDeg
                if (nextDeg == 0) queue.addLast(v)
            }
        }
        // Append any remaining nodes deterministically if a user-dropped SAF file had a self-cycle
        for (id in ids.sorted()) {
            if (id !in topo) topo.add(id)
        }

        // Compute intra-tier sub_rank so edges within the same depth_tier strictly flow downward
        val subRank = mutableMapOf<String, Int>().apply { ids.forEach { put(it, 0) } }
        for (nid in topo) {
            val curTier = byId.getValue(nid).depthTier
            val sameTierPreds = preds.getValue(nid).filter { byId.getValue(it).depthTier == curTier }
            if (sameTierPreds.isNotEmpty()) {
                subRank[nid] = sameTierPreds.maxOf { (subRank[it] ?: 0) + 1 }
            }
        }

        val rows = sortedMapOf<Pair<Int, Int>, MutableList<String>>(
            compareBy<Pair<Int, Int>> { it.first }.thenBy { it.second }
        )
        for (nid in ids.sorted()) {
            val key = byId.getValue(nid).depthTier to (subRank[nid] ?: 0)
            rows.getOrPut(key) { mutableListOf() }.add(nid)
        }

        val posInRow = mutableMapOf<String, Float>()
        rows.values.forEach { list ->
            list.forEachIndexed { idx, nid -> posInRow[nid] = idx.toFloat() }
        }

        val rowKeys = rows.keys.toList()
        repeat(4) {
            for (rk in rowKeys) {
                val list = rows.getValue(rk)
                val reordered = list.mapIndexed { idx, nid ->
                    val ps = preds.getValue(nid)
                    val bary = if (ps.isNotEmpty()) ps.map { posInRow[it] ?: 0f }.average().toFloat() else (posInRow[nid] ?: idx.toFloat())
                    Triple(bary, idx, nid)
                }.sortedWith(compareBy<Triple<Float, Int, String>> { it.first }.thenBy { it.second }).map { it.third }
                list.clear()
                list.addAll(reordered)
                list.forEachIndexed { i, nid -> posInRow[nid] = i.toFloat() }
            }
            for (rk in rowKeys.asReversed()) {
                val list = rows.getValue(rk)
                val reordered = list.mapIndexed { idx, nid ->
                    val ss = succs.getValue(nid)
                    val bary = if (ss.isNotEmpty()) ss.map { posInRow[it] ?: 0f }.average().toFloat() else (posInRow[nid] ?: idx.toFloat())
                    Triple(bary, idx, nid)
                }.sortedWith(compareBy<Triple<Float, Int, String>> { it.first }.thenBy { it.second }).map { it.third }
                list.clear()
                list.addAll(reordered)
                list.forEachIndexed { i, nid -> posInRow[nid] = i.toFloat() }
            }
        }

        val tierMaxSub = mutableMapOf(1 to 0, 2 to 0, 3 to 0, 4 to 0)
        for ((tier, sr) in rowKeys) {
            tierMaxSub[tier] = maxOf(tierMaxSub[tier] ?: 0, sr)
        }

        val tierStartY = mutableMapOf<Int, Float>()
        var cursorY = 90f
        for (tier in 1..4) {
            tierStartY[tier] = cursorY
            val subCount = (tierMaxSub[tier] ?: 0) + 1
            cursorY += subCount * 150f + 110f
        }

        val spacingX = 260f
        val result = mutableMapOf<String, ComputedNodeLayout>()
        for ((rk, list) in rows) {
            val (tier, sr) = rk
            val totalW = ((list.size - 1).coerceAtLeast(0)) * spacingX
            val startX = -totalW / 2f
            val y = (tierStartY[tier] ?: 90f) + sr * 150f
            list.forEachIndexed { idx, nid ->
                result[nid] = ComputedNodeLayout(
                    xDp = startX + idx * spacingX,
                    yDp = y,
                    subRank = sr
                )
            }
        }
        return result
    }
}
