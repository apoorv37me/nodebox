package com.nodebox.app.data.model

data class SourceCitation(
    val ref: Int,
    val title: String,
    val url: String,
    val location: String,
    val note: String,
    val excerpt: String
)

data class ParsedLearningCell(
    val id: String,
    val title: String,
    val topic: String,
    val topicSlug: String,
    val depthTier: Int,
    val depthLabel: String,
    val readTimeMins: Int,
    val prerequisites: List<String>,
    val leadsTo: List<String>,
    val crossTopicLinks: List<String>,
    val sources: List<SourceCitation>,
    val markdownBody: String,
    val contentHash: String,
    val layoutX: Float? = null,
    val layoutY: Float? = null,
    val subRank: Int = 0
)

enum class ReaderThemeMode(val label: String) {
    LIGHT("Light"),
    SEPIA("Sepia"),
    DARK("Dark"),
    AMOLED("AMOLED")
}

sealed interface ContentSegment {
    data class MarkdownProse(val markdown: String) : ContentSegment
    data class CodeBlock(val language: String, val code: String) : ContentSegment
}
