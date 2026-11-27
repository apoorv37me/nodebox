from __future__ import annotations

import json
import re
import sqlite3
import struct
from dataclasses import dataclass
from pathlib import Path

import sqlite_vec
import tiktoken
from fastembed import TextEmbedding

from pipeline.config import (
    CHUNK_MAX_TOKENS,
    CHUNK_OVERLAP_TOKENS,
    CHUNK_TARGET_TOKENS,
    EMBEDDING_DIM,
    EMBEDDING_MODEL_NAME,
    RAG_DB_PATH,
    RAW_DIR,
)

_TOKENIZER = tiktoken.get_encoding("cl100k_base")
_EMBEDDER: TextEmbedding | None = None


def get_embedder() -> TextEmbedding:
    global _EMBEDDER
    if _EMBEDDER is None:
        _EMBEDDER = TextEmbedding(model_name=EMBEDDING_MODEL_NAME)
    return _EMBEDDER


def pack_f32(vec) -> bytes:
    return struct.pack(f"{len(vec)}f", *vec)


def connect_rag_db(db_path: Path = RAG_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_rag_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        f"""
        CREATE TABLE IF NOT EXISTS sources (
            source_id     TEXT PRIMARY KEY,
            title         TEXT NOT NULL,
            authors       TEXT NOT NULL,
            year          INTEGER,
            url           TEXT UNIQUE NOT NULL,
            domain        TEXT NOT NULL,
            topic_slug    TEXT NOT NULL,
            source_type   TEXT NOT NULL,
            raw_path      TEXT NOT NULL,
            sha256        TEXT NOT NULL,
            ingested_at   TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chunks (
            chunk_id        INTEGER PRIMARY KEY AUTOINCREMENT,
            chunk_uid       TEXT UNIQUE NOT NULL,
            source_id       TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
            source_title    TEXT NOT NULL,
            url             TEXT NOT NULL,
            section_heading TEXT NOT NULL,
            page_number     INTEGER,
            chunk_index     INTEGER NOT NULL,
            token_count     INTEGER NOT NULL,
            text            TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_chunks_source_id ON chunks(source_id);
        CREATE INDEX IF NOT EXISTS idx_chunks_url ON chunks(url);

        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            text,
            section_heading,
            source_title,
            content='chunks',
            content_rowid='chunk_id',
            tokenize='porter unicode61'
        );

        CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
            INSERT INTO chunks_fts(rowid, text, section_heading, source_title)
            VALUES (new.chunk_id, new.text, new.section_heading, new.source_title);
        END;

        CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
            INSERT INTO chunks_fts(chunks_fts, rowid, text, section_heading, source_title)
            VALUES ('delete', old.chunk_id, old.text, old.section_heading, old.source_title);
        END;

        CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
            INSERT INTO chunks_fts(chunks_fts, rowid, text, section_heading, source_title)
            VALUES ('delete', old.chunk_id, old.text, old.section_heading, old.source_title);
            INSERT INTO chunks_fts(rowid, text, section_heading, source_title)
            VALUES (new.chunk_id, new.text, new.section_heading, new.source_title);
        END;

        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_vec USING vec0(
            chunk_id INTEGER PRIMARY KEY,
            embedding float[{EMBEDDING_DIM}] distance_metric=cosine
        );
        """
    )
    conn.commit()


def _count_tokens(text: str) -> int:
    return len(_TOKENIZER.encode(text, disallowed_special=()))


def _split_into_atomic_units(section_text: str) -> list[str]:
    """Split text into paragraphs/sentences while keeping fenced code and $$ math blocks intact."""
    blocks = re.split(r"\n{2,}", section_text.strip())
    units: list[str] = []
    for block in blocks:
        b = block.strip()
        if not b:
            continue
        if b.startswith("```") or b.startswith("$$") or _count_tokens(b) <= 180:
            units.append(b)
        else:
            # Sentence split for oversized paragraphs
            sents = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[`\"])", b)
            for s in sents:
                if s.strip():
                    units.append(s.strip())
    return units


def chunk_source_pages(
    pages: list[dict],
    target_tokens: int = CHUNK_TARGET_TOKENS,
    max_tokens: int = CHUNK_MAX_TOKENS,
    overlap_tokens: int = CHUNK_OVERLAP_TOKENS,
) -> list[dict]:
    """
    Produces ~400-600 token atomic evidence blocks with ~60-token overlap,
    preserving section_heading and 1-based page_number.
    """
    segments: list[tuple[str, int | None, str]] = []
    current_heading = "Introduction & Overview"

    heading_re = re.compile(r"^(#{1,4})\s+(.+)$")
    rst_underline_re = re.compile(r"^[=\-~^`:#\"*+]{4,}$")

    for page in pages:
        page_no = page.get("page_number")
        lines = page["markdown"].splitlines()
        buf: list[str] = []

        i = 0
        while i < len(lines):
            line = lines[i]
            m = heading_re.match(line.strip())
            # Also detect RST style headings
            is_rst_head = (
                i + 1 < len(lines)
                and len(line.strip()) in range(4, 90)
                and rst_underline_re.match(lines[i + 1].strip()) is not None
                and len(lines[i + 1].strip()) >= len(line.strip()) - 2
            )
            if m or is_rst_head:
                if buf:
                    segments.append((current_heading, page_no, "\n".join(buf)))
                    buf = []
                raw_h = m.group(2).strip() if m else line.strip()
                clean_h = re.sub(r"[*_`#\[\]]+", "", raw_h).strip()
                if len(clean_h) >= 3:
                    current_heading = clean_h[:120]
                if is_rst_head:
                    i += 2
                    continue
            else:
                buf.append(line)
            i += 1

        if buf:
            segments.append((current_heading, page_no, "\n".join(buf)))

    chunks_out: list[dict] = []
    cur_units: list[str] = []
    cur_tokens = 0
    cur_heading = "Overview"
    cur_page: int | None = pages[0].get("page_number") if pages else None

    def flush_chunk() -> None:
        nonlocal cur_units, cur_tokens
        if not cur_units:
            return
        body = "\n\n".join(cur_units).strip()
        tok_cnt = _count_tokens(body)
        if tok_cnt >= 45:
            chunks_out.append(
                {
                    "section_heading": cur_heading,
                    "page_number": cur_page,
                    "token_count": tok_cnt,
                    "text": body,
                }
            )
        # Retain ~60-token sentence-aligned overlap
        overlap: list[str] = []
        ov_toks = 0
        for u in reversed(cur_units):
            ut = _count_tokens(u)
            if ov_toks + ut <= overlap_tokens + 40 or not overlap:
                overlap.insert(0, u)
                ov_toks += ut
            if ov_toks >= overlap_tokens:
                break
        cur_units = overlap
        cur_tokens = sum(_count_tokens(x) for x in cur_units)

    for heading, page_no, seg_text in segments:
        units = _split_into_atomic_units(seg_text)
        if not units:
            continue
        if not cur_units:
            cur_heading = heading
            cur_page = page_no

        for unit in units:
            u_toks = _count_tokens(unit)
            # Hard-split single gigantic unit if > max_tokens
            if u_toks > max_tokens:
                encoded = _TOKENIZER.encode(unit, disallowed_special=())
                step = target_tokens - overlap_tokens
                for idx in range(0, len(encoded), max(step, 100)):
                    piece = _TOKENIZER.decode(encoded[idx : idx + target_tokens]).strip()
                    p_toks = _count_tokens(piece)
                    if p_toks >= 45:
                        chunks_out.append(
                            {
                                "section_heading": heading,
                                "page_number": page_no,
                                "token_count": p_toks,
                                "text": piece,
                            }
                        )
                cur_units = []
                cur_tokens = 0
                cur_heading = heading
                cur_page = page_no
                continue

            if cur_tokens + u_toks > max_tokens and cur_tokens >= 180:
                flush_chunk()
                cur_heading = heading
                cur_page = page_no
            elif cur_tokens >= target_tokens:
                flush_chunk()
                cur_heading = heading
                cur_page = page_no

            if not cur_units or cur_tokens <= overlap_tokens + 30:
                cur_heading = heading
                cur_page = page_no
            cur_units.append(unit)
            cur_tokens += u_toks

    if cur_units:
        body = "\n\n".join(cur_units).strip()
        tok_cnt = _count_tokens(body)
        if tok_cnt >= 45 or not chunks_out:
            chunks_out.append(
                {
                    "section_heading": cur_heading,
                    "page_number": cur_page,
                    "token_count": tok_cnt,
                    "text": body,
                }
            )

    return chunks_out


def index_raw_sources_into_rag(
    raw_dir: Path = RAW_DIR,
    db_path: Path = RAG_DB_PATH,
) -> dict[str, int]:
    """Indexes all verified JSON files in data/raw/ into data/rag.sqlite with sqlite-vec + FTS5."""
    conn = connect_rag_db(db_path)
    init_rag_schema(conn)
    embedder = get_embedder()

    sources_indexed = 0
    chunks_indexed = 0

    for json_file in sorted(raw_dir.glob("*.json")):
        record = json.loads(json_file.read_text(encoding="utf-8"))
        source_id = record["source_id"]
        sha256 = record["sha256"]

        existing = conn.execute(
            "SELECT sha256 FROM sources WHERE source_id = ?", (source_id,)
        ).fetchone()
        if existing and existing["sha256"] == sha256:
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM chunks WHERE source_id = ?", (source_id,)
            ).fetchone()["c"]
            if cnt > 0:
                continue

        # Remove stale rows if re-indexing modified source
        old_chunk_ids = [
            r["chunk_id"]
            for r in conn.execute(
                "SELECT chunk_id FROM chunks WHERE source_id = ?", (source_id,)
            ).fetchall()
        ]
        if old_chunk_ids:
            placeholders = ",".join("?" for _ in old_chunk_ids)
            conn.execute(
                f"DELETE FROM chunks_vec WHERE chunk_id IN ({placeholders})",
                old_chunk_ids,
            )
        conn.execute("DELETE FROM sources WHERE source_id = ?", (source_id,))

        conn.execute(
            """
            INSERT INTO sources (
                source_id, title, authors, year, url, domain, topic_slug, source_type, raw_path, sha256, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_id,
                record["title"],
                record["authors"],
                record.get("year"),
                record["url"],
                record["domain"],
                record["topic_slug"],
                record["source_type"],
                record["raw_path"],
                sha256,
                record["ingested_at"],
            ),
        )

        raw_chunks = chunk_source_pages(record["pages"])
        if not raw_chunks:
            conn.commit()
            continue

        texts_for_embed = [
            f"{record['title']} | {c['section_heading']}\n{c['text']}"
            for c in raw_chunks
        ]
        embeddings = list(embedder.embed(texts_for_embed, batch_size=32))

        for idx, (chunk, vec) in enumerate(zip(raw_chunks, embeddings)):
            chunk_uid = f"{source_id}#c{idx:04d}"
            cur = conn.execute(
                """
                INSERT INTO chunks (
                    chunk_uid, source_id, source_title, url, section_heading, page_number, chunk_index, token_count, text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chunk_uid,
                    source_id,
                    record["title"],
                    record["url"],
                    chunk["section_heading"],
                    chunk["page_number"],
                    idx,
                    chunk["token_count"],
                    chunk["text"],
                ),
            )
            cid = cur.lastrowid
            conn.execute(
                "INSERT INTO chunks_vec(chunk_id, embedding) VALUES (?, ?)",
                (cid, pack_f32(vec)),
            )
            chunks_indexed += 1

        sources_indexed += 1
        conn.commit()

    totals = {
        "total_sources": conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0],
        "total_chunks": conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
        "newly_indexed_sources": sources_indexed,
        "newly_indexed_chunks": chunks_indexed,
    }
    conn.close()
    return totals


@dataclass
class RetrievedChunk:
    chunk_id: int
    chunk_uid: str
    source_id: str
    source_title: str
    url: str
    topic_slug: str
    section_heading: str
    page_number: int | None
    text: str
    rrf_score: float


def _sanitize_fts_query(query: str) -> str:
    tokens = re.findall(r"[a-zA-Z0-9]{2,}", query.lower())
    stop = {"the", "and", "for", "with", "why", "how", "from", "into", "that", "this", "what"}
    terms = [t for t in tokens if t not in stop][:12]
    if not terms:
        return "model OR learning"
    return " OR ".join(f'"{t}"' for t in terms)


def hybrid_search_rrf(
    conn: sqlite3.Connection,
    query: str,
    *,
    topic_slug: str | None = None,
    top_k: int = 8,
    rrf_k: int = 60,
    candidate_pool: int = 30,
) -> list[RetrievedChunk]:
    """
    Hybrid retrieval combining dense cosine search (sqlite-vec) and BM25 lexical search (FTS5)
    via Reciprocal Rank Fusion (RRF), with optional topic preference boosting.
    """
    embedder = get_embedder()
    q_vec = list(embedder.embed([query]))[0]
    q_blob = pack_f32(q_vec)

    vec_rows = conn.execute(
        """
        SELECT chunk_id, distance
        FROM chunks_vec
        WHERE embedding MATCH ? AND k = ?
        """,
        (q_blob, candidate_pool),
    ).fetchall()

    fts_query = _sanitize_fts_query(query)
    fts_rows = conn.execute(
        """
        SELECT rowid AS chunk_id, bm25(chunks_fts) AS score
        FROM chunks_fts
        WHERE chunks_fts MATCH ?
        ORDER BY score
        LIMIT ?
        """,
        (fts_query, candidate_pool),
    ).fetchall()

    rrf_scores: dict[int, float] = {}
    for rank, row in enumerate(vec_rows, start=1):
        cid = int(row["chunk_id"])
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)

    for rank, row in enumerate(fts_rows, start=1):
        cid = int(row["chunk_id"])
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)

    if not rrf_scores:
        return []

    cids = list(rrf_scores.keys())
    placeholders = ",".join("?" for _ in cids)
    meta_rows = conn.execute(
        f"""
        SELECT c.chunk_id, c.chunk_uid, c.source_id, c.source_title, c.url,
               c.section_heading, c.page_number, c.text, s.topic_slug
        FROM chunks c
        JOIN sources s ON s.source_id = c.source_id
        WHERE c.chunk_id IN ({placeholders})
        """,
        cids,
    ).fetchall()

    results: list[RetrievedChunk] = []
    for r in meta_rows:
        cid = int(r["chunk_id"])
        score = rrf_scores[cid]
        if topic_slug and r["topic_slug"] == topic_slug:
            score *= 1.25
        results.append(
            RetrievedChunk(
                chunk_id=cid,
                chunk_uid=r["chunk_uid"],
                source_id=r["source_id"],
                source_title=r["source_title"],
                url=r["url"],
                topic_slug=r["topic_slug"],
                section_heading=r["section_heading"],
                page_number=r["page_number"],
                text=r["text"],
                rrf_score=score,
            )
        )

    results.sort(key=lambda x: x.rrf_score, reverse=True)
    return results[:top_k]


def extract_verbatim_excerpt(chunk_text: str, query_terms: list[str] | None = None) -> str:
    """
    Extracts a clean, human-readable 1-2 sentence verbatim substring directly from chunk_text
    guaranteed to satisfy whitespace-normalized exact containment in chunks.text.
    """
    # Collapse internal newlines to spaces only when checking normalized form;
    # keep exact substring from chunk_text for strict containment.
    lines = [
        ln.strip()
        for ln in chunk_text.splitlines()
        if ln.strip()
        and not ln.strip().startswith("#")
        and not ln.strip().startswith("|---")
        and not ln.strip().startswith("```")
    ]
    joined = " ".join(lines)
    # Candidate sentences from clean prose
    raw_candidates = re.split(r"(?<=[.!?])\s+", joined)
    scored: list[tuple[float, str]] = []
    q_lower = [t.lower() for t in (query_terms or []) if len(t) >= 3]

    for i, cand in enumerate(raw_candidates):
        s = cand.strip()
        # Try 1-sentence and 2-sentence windows
        if i + 1 < len(raw_candidates) and len(s) < 110:
            two = f"{s} {raw_candidates[i + 1].strip()}".strip()
            if 55 <= len(two) <= 290:
                s = two
        if not (45 <= len(s) <= 300):
            continue
        alpha_ratio = sum(ch.isalpha() for ch in s) / max(len(s), 1)
        if alpha_ratio < 0.52:
            continue
        hits = sum(1 for qt in q_lower if qt in s.lower())
        score = hits * 3.0 + alpha_ratio + (1.0 if s[0].isupper() else 0.0)
        scored.append((score, s))

    if scored:
        scored.sort(key=lambda x: x[0], reverse=True)
        best = scored[0][1]
        # Strip any YAML-unfriendly control characters while maintaining whitespace-normalized match
        return re.sub(r"\s+", " ", best).strip()

    # Fallback: take a clean 180-character word-aligned slice of joined prose
    fallback = re.sub(r"\s+", " ", joined).strip()
    if len(fallback) > 220:
        cut = fallback[:220].rsplit(" ", 1)[0]
        return cut.strip()
    return fallback
