from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import struct

import numpy as np

from pipeline.config import DATA_DIR, RAG_DB_PATH, TOPICS
from pipeline.rag_store import connect_rag_db

SIZING_REPORT_PATH = DATA_DIR / "corpus_sizing_report.json"

BOILERPLATE_HEADING_RE = re.compile(
    r"(reference|bibliograph|acknowledg|author contribution|ethics statement|broader impact)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TopicSizingMetrics:
    topic_slug: str
    topic_title: str
    verified_sources: int
    total_chunks: int
    substantive_chunks: int
    distinct_sections: int
    substantive_tokens: int
    semantic_clusters_cos83: int
    recommended_concepts: int
    recommended_cells: int
    tokens_per_cell: float
    chunks_per_cell: float


def _count_greedy_semantic_clusters(
    vectors: list[np.ndarray],
    cosine_threshold: float = 0.83,
) -> int:
    """
    Counts distinct semantic evidence clusters using greedy spherical cover over
    L2-normalized 384-d BAAI/bge-small-en-v1.5 chunk embeddings.
    Chunks with cosine similarity >= cosine_threshold cover the same underlying sub-concept.
    """
    if not vectors:
        return 0
    centroids: list[np.ndarray] = []
    for vec in vectors:
        if not centroids:
            centroids.append(vec)
            continue
        sims = np.dot(np.stack(centroids), vec)
        if float(sims.max()) < cosine_threshold:
            centroids.append(vec)
    return len(centroids)


def compute_empirical_corpus_sizing(
    db_path: Path = RAG_DB_PATH,
    cosine_threshold: float = 0.83,
    report_out_path: Path | None = SIZING_REPORT_PATH,
) -> tuple[dict[str, TopicSizingMetrics], dict]:
    """
    Computes the natural, data-driven number of 4-tier concepts & cells required per topic
    directly from the collected datapoints in data/rag.sqlite, combining:
      1. Semantic diversity: greedy spherical cluster count M_t in 384-d embedding space (weight 0.45)
      2. Structural breadth: substantive distinct (source, section_heading) blocks S_t / 4.0 (weight 0.30)
      3. Information mass: substantive source tokens T_t / 4,400 (~1:1 with a 4-cell ladder) (weight 0.25)
    """
    conn = connect_rag_db(db_path)
    try:
        total_chunk_rows = conn.execute(
            """
            SELECT s.topic_slug, COUNT(DISTINCT s.source_id) AS src_cnt, COUNT(c.chunk_id) AS chk_cnt
            FROM sources s
            JOIN chunks c ON c.source_id = s.source_id
            GROUP BY s.topic_slug
            """
        ).fetchall()
        totals_by_topic = {
            r["topic_slug"]: (int(r["src_cnt"]), int(r["chk_cnt"])) for r in total_chunk_rows
        }

        detail_rows = conn.execute(
            """
            SELECT c.chunk_id, s.topic_slug, s.source_id, c.section_heading, c.token_count, v.embedding
            FROM chunks c
            JOIN sources s ON s.source_id = c.source_id
            JOIN chunks_vec v ON v.chunk_id = c.chunk_id
            ORDER BY s.topic_slug, c.chunk_id
            """
        ).fetchall()
    finally:
        conn.close()

    grouped: dict[str, list[tuple[str, str, int, np.ndarray]]] = {t: [] for t in TOPICS}
    for r in detail_rows:
        t_slug = r["topic_slug"]
        if t_slug not in grouped:
            continue
        heading = r["section_heading"] or ""
        if BOILERPLATE_HEADING_RE.search(heading):
            continue
        vec = np.array(struct.unpack("384f", r["embedding"]), dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec = vec / norm
        grouped[t_slug].append((r["source_id"], heading, int(r["token_count"]), vec))

    metrics_by_topic: dict[str, TopicSizingMetrics] = {}
    for t_slug, t_info in TOPICS.items():
        src_cnt, all_chk_cnt = totals_by_topic.get(t_slug, (0, 0))
        items = grouped.get(t_slug, [])
        sub_chunks = len(items)
        distinct_secs = len({(sid, sec) for sid, sec, _, _ in items})
        sub_tokens = sum(tok for _, _, tok, _ in items)
        clusters = _count_greedy_semantic_clusters(
            [vec for _, _, _, vec in items],
            cosine_threshold=cosine_threshold,
        )

        # Data-driven concept count formula (minimum 2 concepts = 8 pilot cells if topic has data)
        raw_concepts = (
            0.45 * clusters
            + 0.30 * (distinct_secs / 4.0)
            + 0.25 * (sub_tokens / 4400.0)
        )
        rec_concepts = max(1, int(round(raw_concepts))) if sub_chunks > 0 else 0
        rec_cells = rec_concepts * 4

        metrics_by_topic[t_slug] = TopicSizingMetrics(
            topic_slug=t_slug,
            topic_title=t_info["title"],
            verified_sources=src_cnt,
            total_chunks=all_chk_cnt,
            substantive_chunks=sub_chunks,
            distinct_sections=distinct_secs,
            substantive_tokens=sub_tokens,
            semantic_clusters_cos83=clusters,
            recommended_concepts=rec_concepts,
            recommended_cells=rec_cells,
            tokens_per_cell=round(sub_tokens / max(rec_cells, 1), 1),
            chunks_per_cell=round(sub_chunks / max(rec_cells, 1), 2),
        )

    total_sources = sum(m.verified_sources for m in metrics_by_topic.values())
    total_chunks = sum(m.total_chunks for m in metrics_by_topic.values())
    total_sub_chunks = sum(m.substantive_chunks for m in metrics_by_topic.values())
    total_sections = sum(m.distinct_sections for m in metrics_by_topic.values())
    total_tokens = sum(m.substantive_tokens for m in metrics_by_topic.values())
    total_clusters = sum(m.semantic_clusters_cos83 for m in metrics_by_topic.values())
    total_concepts = sum(m.recommended_concepts for m in metrics_by_topic.values())
    total_cells = sum(m.recommended_cells for m in metrics_by_topic.values())

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology": {
            "description": (
                "Empirical per-topic concept sizing combining 384-d semantic cluster diversity "
                "(cosine < 0.83), non-boilerplate section breadth, and 1:1 token mass parity."
            ),
            "cosine_cluster_threshold": cosine_threshold,
            "weights": {
                "semantic_clusters": 0.45,
                "sections_div_4": 0.30,
                "tokens_div_4400": 0.25,
            },
            "tiers_per_concept": 4,
        },
        "totals": {
            "verified_sources": total_sources,
            "total_rag_chunks": total_chunks,
            "substantive_rag_chunks": total_sub_chunks,
            "distinct_sections": total_sections,
            "substantive_tokens": total_tokens,
            "semantic_clusters_cos83": total_clusters,
            "recommended_concepts": total_concepts,
            "recommended_cells": total_cells,
        },
        "topics": [asdict(m) for m in metrics_by_topic.values()],
    }

    if report_out_path is not None:
        report_out_path.parent.mkdir(parents=True, exist_ok=True)
        report_out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    return metrics_by_topic, report
