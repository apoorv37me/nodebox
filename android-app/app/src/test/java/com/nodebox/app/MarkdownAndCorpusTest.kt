package com.nodebox.app

import com.nodebox.app.data.layout.DagLayoutEngine
import com.nodebox.app.data.model.ContentSegment
import com.nodebox.app.data.parser.MarkdownCellParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class MarkdownAndCorpusTest {

    @Test
    fun parsesInlineLatexDisplayLatexCodeAndCitationsCleanly() {
        val raw = """
            ---
            id: "llm-t2-why-sqrt-dk"
            title: "Why Attention Divides by sqrt(d_k)"
            topic: "LLM Architecture"
            topic_slug: "llm-architecture"
            depth_tier: 2
            depth_label: "Idea"
            read_time_mins: 7
            prerequisites: ["llm-t1-scaled-attention-overview"]
            leads_to: ["llm-t3-scaled-attention-details"]
            cross_topic_links: ["math-t2-dot-products-and-variance-idea"]
            sources:
              - ref: 1
                title: "Attention Is All You Need"
                url: "https://arxiv.org/abs/1706.03762"
                location: "Section 3.2.1, Page 4"
                note: "Scaling note."
                excerpt: "To counteract this effect, we scale the dot products by 1/sqrt(d_k)."
            ---

            Dividing by $\sqrt{d_k}$ stabilizes variance [1] while keeping `scores[0]` untouched:

            $$\mathrm{Attention}(Q,K,V) = \mathrm{softmax}\left(\frac{QK^\top}{\sqrt{d_k}}\right)V$$

            ```python
            scores = q @ k.T / math.sqrt(d_k)
            ```
        """.trimIndent()

        val cell = MarkdownCellParser.parseCell(raw)
        assertEquals("llm-t2-why-sqrt-dk", cell.id)
        assertEquals(2, cell.depthTier)
        assertEquals(1, cell.sources.size)
        assertEquals("https://arxiv.org/abs/1706.03762", cell.sources.first().url)

        val segments = MarkdownCellParser.splitBodySegments(cell.markdownBody)
        assertEquals(2, segments.size)

        val prose = (segments[0] as ContentSegment.MarkdownProse).markdown
        // Inline $...$ converted to Markwon inline $$...$$
        assertTrue(prose.contains("$$\\sqrt{d_k}$$"))
        // Inline citation [1] converted to clickable provenance URI, while `scores[0]` inside backticks stays untouched!
        assertTrue(prose.contains("[[1]](nodebox://cite/1)"))
        assertTrue(prose.contains("`scores[0]`"))

        val codeSeg = segments[1] as ContentSegment.CodeBlock
        assertEquals("python", codeSeg.language)
        assertTrue(codeSeg.code.contains("math.sqrt(d_k)"))
    }

    @Test
    fun parsesEntireRealBundledCorpusAndComputesTierBandedDagLayouts() {
        // Locate canonical ../knowledge/ directory directly on disk (zero mocks!)
        val candidates = listOf(
            File("../../knowledge"),
            File("../knowledge"),
            File("src/main/assets/knowledge")
        )
        val knowledgeDir = candidates.firstOrNull { it.exists() && it.isDirectory }
        assertNotNull("Expected real knowledge/ directory to exist", knowledgeDir)

        val mdFiles = knowledgeDir!!.walkTopDown().filter { it.isFile && it.extension == "md" }.toList()
        assertTrue("Expected >= 40 real pilot Markdown cells, found ${mdFiles.size}", mdFiles.size >= 40)

        val parsedCells = mdFiles.map { file ->
            val cell = MarkdownCellParser.parseCell(file.readText(Charsets.UTF_8))
            assertTrue("Expected >= 2 verified sources in ${cell.id}", cell.sources.size >= 2)
            assertTrue("Expected non-empty excerpt in ${cell.id}", cell.sources.all { it.excerpt.length >= 25 })
            cell
        }

        val byTopic = parsedCells.groupBy { it.topicSlug }
        assertEquals(5, byTopic.size)

        for ((topicSlug, topicCells) in byTopic) {
            val layout = DagLayoutEngine.computeTopicLayout(topicCells)
            assertEquals(topicCells.size, layout.size)

            // Verify Tier 1 sits strictly above Tier 2 < Tier 3 < Tier 4 on the Y axis
            val tierAvgY = (1..4).associateWith { tier ->
                topicCells.filter { it.depthTier == tier }.map { layout.getValue(it.id).yDp }.average()
            }
            assertTrue("$topicSlug Tier 1 < Tier 2", tierAvgY.getValue(1) < tierAvgY.getValue(2))
            assertTrue("$topicSlug Tier 2 < Tier 3", tierAvgY.getValue(2) < tierAvgY.getValue(3))
            assertTrue("$topicSlug Tier 3 < Tier 4", tierAvgY.getValue(3) < tierAvgY.getValue(4))
        }
    }
}
