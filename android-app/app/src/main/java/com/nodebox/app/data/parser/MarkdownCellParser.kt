package com.nodebox.app.data.parser

import com.nodebox.app.data.model.ContentSegment
import com.nodebox.app.data.model.ParsedLearningCell
import com.nodebox.app.data.model.SourceCitation
import org.yaml.snakeyaml.Yaml
import java.security.MessageDigest

object MarkdownCellParser {

    private val FRONTMATTER_REGEX = Regex("^---\\r?\\n(.*?)\\r?\\n---\\r?\\n(.*)$", RegexOption.DOT_MATCHES_ALL)
    private val FENCED_CODE_REGEX = Regex("```([a-zA-Z0-9_+\\-]*)\\r?\\n(.*?)```", RegexOption.DOT_MATCHES_ALL)
    private val INLINE_CITE_REGEX = Regex("(?<![a-zA-Z0-9_\\[`])\\[(\\d{1,2})](?!\\()")

    fun sha256Hex(content: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(content.toByteArray(Charsets.UTF_8))
        return digest.joinToString("") { "%02x".format(it) }
    }

    @Suppress("UNCHECKED_CAST")
    fun parseCell(rawMarkdown: String, precomputedLayout: Triple<Float, Float, Int>? = null): ParsedLearningCell {
        val match = FRONTMATTER_REGEX.find(rawMarkdown.trimStart())
            ?: throw IllegalArgumentException("Missing YAML frontmatter delimiter block (--- ... ---)")

        val yamlRaw = match.groupValues[1]
        val bodyRaw = match.groupValues[2].trim()

        val yamlMap = Yaml().load<Any>(yamlRaw) as? Map<String, Any?>
            ?: throw IllegalArgumentException("YAML frontmatter did not parse to a map")

        val id = yamlMap["id"]?.toString()?.trim().orEmpty()
        require(id.isNotEmpty()) { "Cell missing non-empty id" }

        val title = yamlMap["title"]?.toString()?.trim().orEmpty()
        val topic = yamlMap["topic"]?.toString()?.trim().orEmpty()
        val topicSlug = yamlMap["topic_slug"]?.toString()?.trim().orEmpty()
        val depthTier = (yamlMap["depth_tier"] as? Number)?.toInt() ?: 1
        val depthLabel = yamlMap["depth_label"]?.toString()?.trim().orEmpty()
        val readTimeMins = (yamlMap["read_time_mins"] as? Number)?.toInt() ?: 6

        val prerequisites = (yamlMap["prerequisites"] as? List<*>)
            ?.mapNotNull { it?.toString()?.trim()?.takeIf(String::isNotEmpty) }
            .orEmpty()
        val leadsTo = (yamlMap["leads_to"] as? List<*>)
            ?.mapNotNull { it?.toString()?.trim()?.takeIf(String::isNotEmpty) }
            .orEmpty()
        val crossTopicLinks = (yamlMap["cross_topic_links"] as? List<*>)
            ?.mapNotNull { it?.toString()?.trim()?.takeIf(String::isNotEmpty) }
            .orEmpty()

        val rawSources = yamlMap["sources"] as? List<*> ?: emptyList<Any>()
        val sources = rawSources.mapNotNull { item ->
            val m = item as? Map<*, *> ?: return@mapNotNull null
            val ref = (m["ref"] as? Number)?.toInt() ?: return@mapNotNull null
            SourceCitation(
                ref = ref,
                title = m["title"]?.toString()?.trim().orEmpty(),
                url = stripMarkdownLinkIfWrapped(m["url"]?.toString()?.trim().orEmpty()),
                location = m["location"]?.toString()?.trim().orEmpty(),
                note = m["note"]?.toString()?.trim().orEmpty(),
                excerpt = m["excerpt"]?.toString()?.trim().orEmpty()
            )
        }.sortedBy { it.ref }

        return ParsedLearningCell(
            id = id,
            title = title,
            topic = topic,
            topicSlug = topicSlug,
            depthTier = depthTier.coerceIn(1, 4),
            depthLabel = depthLabel,
            readTimeMins = readTimeMins.coerceIn(1, 15),
            prerequisites = prerequisites,
            leadsTo = leadsTo,
            crossTopicLinks = crossTopicLinks,
            sources = sources,
            markdownBody = bodyRaw,
            contentHash = sha256Hex(rawMarkdown),
            layoutX = precomputedLayout?.first,
            layoutY = precomputedLayout?.second,
            subRank = precomputedLayout?.third ?: 0
        )
    }

    fun stripMarkdownLinkIfWrapped(url: String): String {
        val m = Regex("^\\[([^]]+)]\\(([^)]+)\\)$").matchEntire(url)
        return if (m != null) m.groupValues[2] else url
    }

    /**
     * Splits Markdown body into alternating MarkdownProse (rendered via Markwon + JLaTeXMath + Tables)
     * and horizontally scrollable CodeBlocks so wide Python/JSON lines never wrap awkwardly on phones.
     */
    fun splitBodySegments(markdownBody: String): List<ContentSegment> {
        val segments = mutableListOf<ContentSegment>()
        var cursor = 0
        for (match in FENCED_CODE_REGEX.findAll(markdownBody)) {
            if (match.range.first > cursor) {
                val prose = markdownBody.substring(cursor, match.range.first).trim()
                if (prose.isNotEmpty()) {
                    segments.add(ContentSegment.MarkdownProse(prepareProseForMarkwon(prose)))
                }
            }
            val lang = match.groupValues[1].trim().ifEmpty { "code" }
            val code = match.groupValues[2].trimEnd()
            segments.add(ContentSegment.CodeBlock(language = lang, code = code))
            cursor = match.range.last + 1
        }
        if (cursor < markdownBody.length) {
            val tail = markdownBody.substring(cursor).trim()
            if (tail.isNotEmpty()) {
                segments.add(ContentSegment.MarkdownProse(prepareProseForMarkwon(tail)))
            }
        }
        return segments
    }

    /**
     * Prepares a prose + math + table segment for Markwon 4.6.2 + JLatexMathPlugin:
     * 1. Preserves inline backtick spans untouched.
     * 2. Ensures display `$$...$$` math sits cleanly on dedicated block lines.
     * 3. Converts inline `$expr$` into Markwon inline `$$expr$$` (required by Markwon 4.6.2 JLatexMathInlineProcessor).
     * 4. Turns inline `[1]` provenance citations into clickable `[ [1] ](nodebox://cite/1)` links.
     */
    fun prepareProseForMarkwon(prose: String): String {
        // Protect inline code spans `...` with placeholders first
        val codeSpans = mutableListOf<String>()
        val protectedCode = Regex("`[^`\\n]+`").replace(prose) { m ->
            val idx = codeSpans.size
            codeSpans.add(m.value)
            "@@NBCODE_${idx}@@"
        }

        // Protect existing display $$...$$ blocks and ensure blank lines around multiline display math
        val displayBlocks = mutableListOf<String>()
        val protectedDisplay = Regex("\\$\\$(.+?)\\$\\$", RegexOption.DOT_MATCHES_ALL).replace(protectedCode) { m ->
            val inner = m.groupValues[1].trim()
            val idx = displayBlocks.size
            displayBlocks.add("\n\n$$\n$inner\n$$\n\n")
            "@@NBDISP_${idx}@@"
        }

        // Convert single-dollar inline math $expr$ (not escaped \$) into Markwon inline $$expr$$
        val inlineMathConverted = Regex("(?<!\\\\)\\$([^$\\n]+?)(?<!\\\\)\\$").replace(protectedDisplay) { m ->
            val expr = m.groupValues[1].trim()
            if (expr.isEmpty()) m.value else "\$\$${expr}\$\$"
        }

        // Convert inline [1] citations outside math/code into clickable nodebox://cite/<ref> links
        val citationsLinked = INLINE_CITE_REGEX.replace(inlineMathConverted) { m ->
            val refNum = m.groupValues[1]
            "[[$refNum]](nodebox://cite/$refNum)"
        }

        // Restore display math blocks and inline code spans
        var restored = citationsLinked
        displayBlocks.forEachIndexed { idx, block ->
            restored = restored.replace("@@NBDISP_${idx}@@", block)
        }
        codeSpans.forEachIndexed { idx, code ->
            restored = restored.replace("@@NBCODE_${idx}@@", code)
        }
        return restored.trim()
    }

    fun buildFtsQuery(userInput: String): String {
        val tokens = Regex("[a-zA-Z0-9]{2,}")
            .findAll(userInput.lowercase())
            .map { "${it.value}*" }
            .toList()
        return tokens.joinToString(" ")
    }
}
