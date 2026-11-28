from __future__ import annotations

import json
from pathlib import Path

from pipeline.rag_store import index_raw_sources_into_rag
from pipeline.sizer import compute_empirical_corpus_sizing


def test_empirical_sizer_scales_with_topic_datapoints(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    db_path = tmp_path / "rag.sqlite"
    report_path = tmp_path / "sizing.json"

    distinct_passages = [
        ("Scaled Dot-Product Attention", "Dividing query-key dot products by sqrt(d_k) stabilizes variance before softmax normalization."),
        ("FlashAttention SRAM Tiling", "Tiling attention blocks inside on-chip SRAM avoids quadratic HBM memory reads and writes."),
        ("Chinchilla Scaling Laws", "Compute-optimal pretraining scales model parameters and training tokens in equal proportion."),
        ("LoRA Low-Rank Adapters", "Freezing pretrained weights while training rank-decomposed matrices A and B reduces optimizer memory."),
        ("Web Crawl MinHash Deduplication", "Fuzzy MinHash deduplication and heuristic quality filtering decant noisy CommonCrawl snapshots."),
        ("Group Relative Policy Optimization", "Sampling multiple completions per prompt estimates relative advantages without a separate critic model."),
    ]

    for s_idx in range(3):
        slice_items = distinct_passages[s_idx * 2 : (s_idx + 1) * 2]
        pages = [
            {
                "page_number": p + 1,
                "markdown": f"## {heading} Part {k}\n\n" + ((body + " ") * 38),
            }
            for p, (heading, body) in enumerate(slice_items)
            for k in (1, 2, 3)
        ]
        rec = {
            "source_id": f"llm-src-{s_idx}",
            "title": f"LLM Paper {s_idx}",
            "authors": "Authors",
            "year": 2024,
            "url": f"https://arxiv.org/abs/240{s_idx}.00001",
            "domain": "arxiv.org",
            "topic_slug": "llm-architecture",
            "source_type": "arxiv_pdf",
            "raw_path": f"raw/llm-{s_idx}.json",
            "sha256": f"llmsha{s_idx}",
            "ingested_at": "2026-01-01T00:00:00Z",
            "pages": pages,
        }
        (raw_dir / f"llm-{s_idx}.json").write_text(json.dumps(rec), encoding="utf-8")

    compact_rec = {
        "source_id": "mcp-src-0",
        "title": "MCP Concise Spec",
        "authors": "Authors",
        "year": 2025,
        "url": "https://modelcontextprotocol.io/spec",
        "domain": "modelcontextprotocol.io",
        "topic_slug": "mcp-and-tooling",
        "source_type": "official_spec",
        "raw_path": "raw/mcp-0.json",
        "sha256": "mcpsha0",
        "ingested_at": "2026-01-01T00:00:00Z",
        "pages": [
            {
                "page_number": None,
                "markdown": "## Transport Framing\n\n"
                + ("JSON-RPC 2.0 messages are delimited by newlines on stdio streams. " * 25),
            }
        ],
    }
    (raw_dir / "mcp-0.json").write_text(json.dumps(compact_rec), encoding="utf-8")

    index_raw_sources_into_rag(raw_dir=raw_dir, db_path=db_path)
    metrics, report = compute_empirical_corpus_sizing(db_path=db_path, report_out_path=report_path)

    assert report_path.exists()
    assert metrics["llm-architecture"].semantic_clusters_cos83 >= 4
    assert metrics["llm-architecture"].recommended_cells > metrics["mcp-and-tooling"].recommended_cells
    assert metrics["llm-architecture"].recommended_cells % 4 == 0
