package com.nodebox.app.data.db

import android.content.Context
import androidx.room.ColumnInfo
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Fts4
import androidx.room.Index
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import kotlinx.coroutines.flow.Flow

@Entity(
    tableName = "nodes",
    indices = [
        Index(value = ["topic_slug"]),
        Index(value = ["depth_tier"]),
        Index(value = ["topic_slug", "depth_tier"])
    ]
)
data class NodeEntity(
    @PrimaryKey
    @ColumnInfo(name = "id")
    val id: String,
    @ColumnInfo(name = "title")
    val title: String,
    @ColumnInfo(name = "topic")
    val topic: String,
    @ColumnInfo(name = "topic_slug")
    val topicSlug: String,
    @ColumnInfo(name = "depth_tier")
    val depthTier: Int,
    @ColumnInfo(name = "depth_label")
    val depthLabel: String,
    @ColumnInfo(name = "read_time_mins")
    val readTimeMins: Int,
    @ColumnInfo(name = "prerequisites_csv")
    val prerequisitesCsv: String,
    @ColumnInfo(name = "leads_to_csv")
    val leadsToCsv: String,
    @ColumnInfo(name = "cross_links_csv")
    val crossLinksCsv: String,
    @ColumnInfo(name = "markdown_body")
    val markdownBody: String,
    @ColumnInfo(name = "content_hash")
    val contentHash: String,
    @ColumnInfo(name = "layout_x")
    val layoutX: Float,
    @ColumnInfo(name = "layout_y")
    val layoutY: Float,
    @ColumnInfo(name = "sub_rank")
    val subRank: Int
)

@Fts4(contentEntity = NodeEntity::class)
@Entity(tableName = "nodes_fts")
data class NodeFtsEntity(
    @ColumnInfo(name = "title")
    val title: String,
    @ColumnInfo(name = "topic")
    val topic: String,
    @ColumnInfo(name = "markdown_body")
    val markdownBody: String
)

@Entity(
    tableName = "citations",
    primaryKeys = ["node_id", "ref"],
    foreignKeys = [
        ForeignKey(
            entity = NodeEntity::class,
            parentColumns = ["id"],
            childColumns = ["node_id"],
            onDelete = ForeignKey.CASCADE
        )
    ],
    indices = [Index(value = ["node_id"])]
)
data class CitationEntity(
    @ColumnInfo(name = "node_id")
    val nodeId: String,
    @ColumnInfo(name = "ref")
    val ref: Int,
    @ColumnInfo(name = "title")
    val title: String,
    @ColumnInfo(name = "url")
    val url: String,
    @ColumnInfo(name = "location")
    val location: String,
    @ColumnInfo(name = "note")
    val note: String,
    @ColumnInfo(name = "excerpt")
    val excerpt: String
)

@Entity(tableName = "user_progress")
data class UserProgressEntity(
    @PrimaryKey
    @ColumnInfo(name = "node_id")
    val nodeId: String,
    @ColumnInfo(name = "is_understood")
    val isUnderstood: Boolean,
    @ColumnInfo(name = "last_opened_ms")
    val lastOpenedMs: Long
)

data class NodeSummaryRow(
    val id: String,
    val title: String,
    val topic: String,
    @ColumnInfo(name = "topic_slug") val topicSlug: String,
    @ColumnInfo(name = "depth_tier") val depthTier: Int,
    @ColumnInfo(name = "depth_label") val depthLabel: String,
    @ColumnInfo(name = "read_time_mins") val readTimeMins: Int,
    @ColumnInfo(name = "prerequisites_csv") val prerequisitesCsv: String,
    @ColumnInfo(name = "leads_to_csv") val leadsToCsv: String,
    @ColumnInfo(name = "cross_links_csv") val crossLinksCsv: String,
    @ColumnInfo(name = "layout_x") val layoutX: Float,
    @ColumnInfo(name = "layout_y") val layoutY: Float,
    @ColumnInfo(name = "sub_rank") val subRank: Int
)

data class HashRow(
    val id: String,
    @ColumnInfo(name = "content_hash") val contentHash: String
)

@Dao
interface KnowledgeDao {
    @Query("SELECT id, content_hash FROM nodes")
    suspend fun getAllHashes(): List<HashRow>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertNodes(nodes: List<NodeEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertCitations(citations: List<CitationEntity>)

    @Query("DELETE FROM citations WHERE node_id IN (:nodeIds)")
    suspend fun deleteCitationsForNodes(nodeIds: List<String>)

    @Query("DELETE FROM nodes WHERE id IN (:nodeIds)")
    suspend fun deleteNodesByIds(nodeIds: List<String>)

    @Query("INSERT INTO nodes_fts(nodes_fts) VALUES('rebuild')")
    suspend fun rebuildFts()

    @Query(
        """
        SELECT id, title, topic, topic_slug, depth_tier, depth_label, read_time_mins,
               prerequisites_csv, leads_to_csv, cross_links_csv, layout_x, layout_y, sub_rank
        FROM nodes
        ORDER BY topic_slug, depth_tier, sub_rank, id
        """
    )
    fun observeAllSummaries(): Flow<List<NodeSummaryRow>>

    @Query(
        """
        SELECT id, title, topic, topic_slug, depth_tier, depth_label, read_time_mins,
               prerequisites_csv, leads_to_csv, cross_links_csv, layout_x, layout_y, sub_rank
        FROM nodes
        WHERE topic_slug = :topicSlug
        ORDER BY depth_tier, sub_rank, layout_x
        """
    )
    fun observeTopicSummaries(topicSlug: String): Flow<List<NodeSummaryRow>>

    @Query("SELECT * FROM nodes WHERE id = :nodeId LIMIT 1")
    fun observeNode(nodeId: String): Flow<NodeEntity?>

    @Query("SELECT * FROM nodes WHERE id = :nodeId LIMIT 1")
    suspend fun getNodeOnce(nodeId: String): NodeEntity?

    @Query("SELECT * FROM citations WHERE node_id = :nodeId ORDER BY ref ASC")
    fun observeCitations(nodeId: String): Flow<List<CitationEntity>>

    @Query("SELECT * FROM user_progress")
    fun observeAllProgress(): Flow<List<UserProgressEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertProgress(progress: UserProgressEntity)

    @Query(
        """
        SELECT n.id, n.title, n.topic, n.topic_slug, n.depth_tier, n.depth_label, n.read_time_mins,
               n.prerequisites_csv, n.leads_to_csv, n.cross_links_csv, n.layout_x, n.layout_y, n.sub_rank
        FROM nodes n
        JOIN nodes_fts fts ON n.rowid = fts.rowid
        WHERE nodes_fts MATCH :ftsQuery
          AND (:topicSlug IS NULL OR n.topic_slug = :topicSlug)
          AND (:depthTier IS NULL OR n.depth_tier = :depthTier)
        ORDER BY n.depth_tier ASC, n.title ASC
        LIMIT 120
        """
    )
    suspend fun searchNodesFts(
        ftsQuery: String,
        topicSlug: String?,
        depthTier: Int?
    ): List<NodeSummaryRow>

    @Query(
        """
        SELECT id, title, topic, topic_slug, depth_tier, depth_label, read_time_mins,
               prerequisites_csv, leads_to_csv, cross_links_csv, layout_x, layout_y, sub_rank
        FROM nodes
        WHERE (:topicSlug IS NULL OR topic_slug = :topicSlug)
          AND (:depthTier IS NULL OR depth_tier = :depthTier)
        ORDER BY topic_slug ASC, depth_tier ASC, title ASC
        LIMIT 250
        """
    )
    suspend fun filterNodesWithoutQuery(
        topicSlug: String?,
        depthTier: Int?
    ): List<NodeSummaryRow>
}

@Database(
    entities = [
        NodeEntity::class,
        NodeFtsEntity::class,
        CitationEntity::class,
        UserProgressEntity::class
    ],
    version = 1,
    exportSchema = false
)
abstract class NodeboxDatabase : RoomDatabase() {
    abstract fun knowledgeDao(): KnowledgeDao

    companion object {
        @Volatile
        private var INSTANCE: NodeboxDatabase? = null

        fun getInstance(context: Context): NodeboxDatabase {
            return INSTANCE ?: synchronized(this) {
                INSTANCE ?: Room.databaseBuilder(
                    context.applicationContext,
                    NodeboxDatabase::class.java,
                    "nodebox_offline.db"
                )
                    .fallbackToDestructiveMigration()
                    .build()
                    .also { INSTANCE = it }
            }
        }
    }
}
