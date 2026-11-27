from __future__ import annotations

import json
from pathlib import Path
import re

from pipeline.rag_store import (
    chunk_source_pages,
    connect_rag_db,
    extract_verbatim_excerpt,
    hybrid_search_rrf,
    index_raw_sources_into_rag,
)


def test_chunking_token_bounds_and_hybrid_rrf(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    db_path = tmp_path / "test_rag.sqlite"

    long_prose = " ".join(
        [
            f"Section sentence {i}: Scaled dot-product attention divides QK^T by sqrt(d_k) "
            f"to prevent variance growth from pushing softmax into vanishing-gradient saturation regions."
            for i in range(1, 55)
        ]
    )
    pages = [
        {"page_number": 4, "markdown": f"## 3.2.1 Scaled Dot-Product Attention\n\n{long_prose}"},
        {
            "page_number": 5,
            "markdown": "## 3.2.2 Multi-Head Projections\n\n"
            + ("Multi-head attention allows the model to jointly attend to information from different representation subspaces. " * 35),
        },
    ]

    chunks = chunk_source_pages(pages)
    assert len(chunks) >= 3
    for ch in chunks[:-1]:
        assert 150 <= ch["token_count"] <= 620
    assert chunks[0]["page_number"] == 4
    assert "Scaled Dot-Product Attention" in chunks[0]["section_heading"]

    sample_record = {
        "source_id": "arxiv-1706-03762",
        "title": "Attention Is All You Need (Vaswani et al., 2017)",
        "authors": "Ashish Vaswani et al.",
        "year": 2017,
        "url": "https://arxiv.org/abs/1706.03762",
        "domain": "arxiv.org",
        "topic_slug": "llm-architecture",
        "source_type": "arxiv_pdf",
        "raw_path": "data/raw/arxiv-1706-03762.json",
        "sha256": "abc123sha",
        "ingested_at": "2026-01-01T00:00:00Z",
        "pages": pages,
    }
    (raw_dir / "arxiv-1706-03762.json").write_text(json.dumps(sample_record), encoding="utf-8")

    stats = index_raw_sources_into_rag(raw_dir=raw_dir, db_path=db_path)
    assert stats["total_sources"] == 1
    assert stats["total_chunks"] == len(chunks)

    conn = connect_rag_db(db_path)
    try:
        hits = hybrid_search_rrf(
            conn,
            "why divide dot product by sqrt d_k softmax vanishing gradient",
            topic_slug="llm-architecture",
            top_k=3,
        )
        assert len(hits) >= 1
        top = hits[0]
        assert top.url == "https://arxiv.org/abs/1706.03762"
        excerpt = extract_verbatim_excerpt(top.text, ["sqrt", "softmax"])
        assert re.sub(r"\s+", " ", excerpt).lower() in re.sub(r"\s+", " ", top.text).lower()
    finally:
        conn.close()
