from __future__ import annotations

import json
from pathlib import Path
import yaml

from pipeline.rag_store import index_raw_sources_into_rag
from pipeline.validate import validate_knowledge_corpus


def _seed_mini_rag(tmp_path: Path) -> tuple[Path, Path]:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    db_path = tmp_path / "rag.sqlite"
    blocked_path = tmp_path / "blocked_sources.json"
    blocked_path.write_text(
        json.dumps([{"url": "https://evil-paywall.org/p1", "domain": "evil-paywall.org", "reason": "paywall"}]),
        encoding="utf-8",
    )

    for idx, (sid, url, title, sentence) in enumerate(
        [
            (
                "src-a",
                "https://arxiv.org/abs/1706.03762",
                "Attention Is All You Need",
                "To counteract this effect, we scale the dot products by 1/sqrt(d_k) during attention.",
            ),
            (
                "src-b",
                "https://arxiv.org/abs/1502.01852",
                "Delving Deep into Rectifiers",
                "Proper initialization keeps activation variance stable across deep neural layers.",
            ),
        ],
        start=1,
    ):
        rec = {
            "source_id": sid,
            "title": title,
            "authors": "Authors",
            "year": 2017 + idx,
            "url": url,
            "domain": "arxiv.org",
            "topic_slug": "llm-architecture",
            "source_type": "arxiv_pdf",
            "raw_path": f"raw/{sid}.json",
            "sha256": f"hash{idx}",
            "ingested_at": "2026-01-01T00:00:00Z",
            "pages": [{"page_number": 3, "markdown": f"## Section {idx}\n\n" + (sentence + " ") * 45}],
        }
        (raw_dir / f"{sid}.json").write_text(json.dumps(rec), encoding="utf-8")

    index_raw_sources_into_rag(raw_dir=raw_dir, db_path=db_path)
    return db_path, blocked_path


def _write_cell(
    kdir: Path,
    node_id: str,
    tier: int,
    prereqs: list[str],
    leads: list[str],
    excerpt_a: str = "To counteract this effect, we scale the dot products by 1/sqrt(d_k) during attention.",
    url_a: str = "https://arxiv.org/abs/1706.03762",
) -> None:
    tdir = kdir / "llm-architecture"
    tdir.mkdir(parents=True, exist_ok=True)
    labels = {1: "Overview", 2: "Idea", 3: "Details", 4: "Engineering"}
    fm = {
        "id": node_id,
        "title": f"Title {node_id}",
        "topic": "LLM Architecture",
        "topic_slug": "llm-architecture",
        "depth_tier": tier,
        "depth_label": labels[tier],
        "read_time_mins": 6,
        "prerequisites": prereqs,
        "leads_to": leads,
        "cross_topic_links": [],
        "sources": [
            {
                "ref": 1,
                "title": "Attention Is All You Need",
                "url": url_a,
                "location": "Section 1, Page 3",
                "note": "Scaling factor note.",
                "excerpt": excerpt_a,
            },
            {
                "ref": 2,
                "title": "Delving Deep into Rectifiers",
                "url": "https://arxiv.org/abs/1502.01852",
                "location": "Section 2, Page 3",
                "note": "Variance note.",
                "excerpt": "Proper initialization keeps activation variance stable across deep neural layers.",
            },
        ],
    }
    body = ("First-principles explanation grounded in [1] and verified via [2]. " * 95).strip()
    (tdir / f"{node_id}.md").write_text(
        f"---\n{yaml.safe_dump(fm, sort_keys=False)}---\n\n{body}\n",
        encoding="utf-8",
    )


def test_validator_passes_valid_dag_and_catches_cycles_and_fake_excerpts(tmp_path: Path) -> None:
    db_path, blocked_path = _seed_mini_rag(tmp_path)
    kdir = tmp_path / "knowledge"
    manifest_path = kdir / "graph_manifest.json"

    _write_cell(kdir, "llm-t1-a", 1, [], ["llm-t2-b"])
    _write_cell(kdir, "llm-t2-b", 2, ["llm-t1-a"], [])

    ok, errs, manifest = validate_knowledge_corpus(kdir, db_path, blocked_path, manifest_path)
    assert ok is True, f"Expected pass, got {errs}"
    assert manifest["total_nodes"] == 2
    assert manifest_path.exists()

    # Inject fabricated non-verbatim excerpt -> MUST FAIL
    _write_cell(kdir, "llm-t2-b", 2, ["llm-t1-a"], [], excerpt_a="Completely fabricated quote not in RAG database.")
    ok_fake, errs_fake, _ = validate_knowledge_corpus(kdir, db_path, blocked_path, None)
    assert ok_fake is False
    assert any("verbatim substring" in e for e in errs_fake)

    # Inject cycle (t1 <-> t2) -> MUST FAIL
    _write_cell(kdir, "llm-t1-a", 1, ["llm-t2-b"], ["llm-t2-b"])
    _write_cell(kdir, "llm-t2-b", 2, ["llm-t1-a"], ["llm-t1-a"])
    ok_cyc, errs_cyc, _ = validate_knowledge_corpus(kdir, db_path, blocked_path, None)
    assert ok_cyc is False
    assert any("Cycle detected" in e for e in errs_cyc)
