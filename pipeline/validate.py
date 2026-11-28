from __future__ import annotations

from collections import defaultdict
import json
from pathlib import Path
import re
import sqlite3
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import networkx as nx
import yaml

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

from pipeline.config import (
    BLOCKED_SOURCES_PATH,
    DEPTH_LABELS,
    GRAPH_MANIFEST_PATH,
    KNOWLEDGE_DIR,
    RAG_DB_PATH,
    TOPICS,
    WORD_COUNT_VALIDATOR_MAX,
    WORD_COUNT_VALIDATOR_MIN,
)
from pipeline.discover import BLOCKED_DOMAINS, load_blocked_sources
from pipeline.rag_store import connect_rag_db

FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.DOTALL)
INLINE_CITATION_RE = re.compile(r"\[(\d{1,2})\]")


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _strip_markdown_url(raw_url: str) -> str:
    """Normalizes accidental Markdown [url](url) syntax if present, returning bare URL."""
    m = re.match(r"^\[([^\]]+)\]\(([^)]+)\)$", raw_url.strip())
    return m.group(2).strip() if m else raw_url.strip()


def parse_markdown_cell(md_path: Path) -> tuple[dict, str]:
    raw = md_path.read_text(encoding="utf-8")
    m = FRONTMATTER_RE.match(raw)
    if not m:
        raise ValueError(f"{md_path}: Missing valid YAML frontmatter block (`--- ... ---`).")
    fm = yaml.load(m.group(1), Loader=_YAML_LOADER)
    if not isinstance(fm, dict):
        raise ValueError(f"{md_path}: Frontmatter did not parse to a YAML mapping.")
    body = m.group(2).strip()
    return fm, body


def count_prose_words(body: str) -> int:
    return len(re.findall(r"\S+", body))


def compute_topic_dag_layout(
    nodes_by_id: dict[str, dict],
    topic_slug: str,
) -> dict[str, dict[str, float | int]]:
    """
    Computes Tier-Banded Barycentric Sugiyama coordinates for a single topic's DAG:
    - Y bands strictly follow depth_tier 1 (top) -> 4 (bottom), with intra-tier sub_rank
      offsets so intra-tier prerequisite arrows strictly point downward.
    - X positions ordered via 4 sweeps of downward/upward neighbor barycenter averaging.
    """
    topic_nodes = [n for n in nodes_by_id.values() if n["topic_slug"] == topic_slug]
    topic_ids = {n["id"] for n in topic_nodes}

    g = nx.DiGraph()
    for n in topic_nodes:
        g.add_node(n["id"], tier=int(n["depth_tier"]))
    for n in topic_nodes:
        nid = n["id"]
        for p in n["prerequisites"]:
            if p in topic_ids:
                g.add_edge(p, nid)
        for s in n["leads_to"]:
            if s in topic_ids:
                g.add_edge(nid, s)

    # Intra-tier sub_rank so edges within the same tier always point downward
    sub_rank: dict[str, int] = {nid: 0 for nid in topic_ids}
    for nid in nx.topological_sort(g):
        cur_tier = nodes_by_id[nid]["depth_tier"]
        same_tier_preds = [
            p for p in g.predecessors(nid) if nodes_by_id[p]["depth_tier"] == cur_tier
        ]
        if same_tier_preds:
            sub_rank[nid] = max(sub_rank[p] + 1 for p in same_tier_preds)

    # Group into visual rows (tier, sub_rank)
    rows: dict[tuple[int, int], list[str]] = defaultdict(list)
    for nid in sorted(topic_ids):
        rows[(nodes_by_id[nid]["depth_tier"], sub_rank[nid])].append(nid)

    ordered_row_keys = sorted(rows.keys())
    pos_in_row: dict[str, float] = {}
    for rk in ordered_row_keys:
        row_nodes = rows[rk]
        for idx, nid in enumerate(row_nodes):
            pos_in_row[nid] = float(idx)

    # 4 Barycenter crossing-minimization sweeps
    for _ in range(4):
        # Downward sweep
        for rk in ordered_row_keys:
            row_nodes = rows[rk]
            scored = []
            for idx, nid in enumerate(row_nodes):
                preds = list(g.predecessors(nid))
                bary = (
                    sum(pos_in_row[p] for p in preds) / len(preds)
                    if preds
                    else pos_in_row[nid]
                )
                scored.append((bary, idx, nid))
            scored.sort()
            rows[rk] = [nid for _, _, nid in scored]
            for new_i, nid in enumerate(rows[rk]):
                pos_in_row[nid] = float(new_i)

        # Upward sweep
        for rk in reversed(ordered_row_keys):
            row_nodes = rows[rk]
            scored = []
            for idx, nid in enumerate(row_nodes):
                succs = list(g.successors(nid))
                bary = (
                    sum(pos_in_row[s] for s in succs) / len(succs)
                    if succs
                    else pos_in_row[nid]
                )
                scored.append((bary, idx, nid))
            scored.sort()
            rows[rk] = [nid for _, _, nid in scored]
            for new_i, nid in enumerate(rows[rk]):
                pos_in_row[nid] = float(new_i)

    # Assign dp coordinates cleanly banded by tier 1..4
    tier_max_sub: dict[int, int] = {t: 0 for t in (1, 2, 3, 4)}
    for t, sr in ordered_row_keys:
        tier_max_sub[t] = max(tier_max_sub[t], sr)

    tier_y_start: dict[int, float] = {}
    cursor_y = 90.0
    for t in (1, 2, 3, 4):
        tier_y_start[t] = cursor_y
        num_sub_rows = tier_max_sub[t] + 1
        cursor_y += num_sub_rows * 150.0 + 110.0

    coords: dict[str, dict[str, float | int]] = {}
    node_spacing_x = 260.0
    for rk in ordered_row_keys:
        t, sr = rk
        row_nodes = rows[rk]
        count = len(row_nodes)
        row_width = max((count - 1) * node_spacing_x, 0.0)
        start_x = -row_width / 2.0
        y_dp = tier_y_start[t] + sr * 150.0
        for i, nid in enumerate(row_nodes):
            x_dp = start_x + i * node_spacing_x
            x_norm = (i + 0.5) / max(count, 1)
            coords[nid] = {
                "tier_band": t,
                "sub_rank": sr,
                "col_index": i,
                "row_count": count,
                "x_norm": round(x_norm, 4),
                "x_dp": round(x_dp, 1),
                "y_dp": round(y_dp, 1),
            }
    return coords


def validate_knowledge_corpus(
    knowledge_dir: Path = KNOWLEDGE_DIR,
    rag_db_path: Path = RAG_DB_PATH,
    blocked_path: Path = BLOCKED_SOURCES_PATH,
    manifest_out_path: Path | None = GRAPH_MANIFEST_PATH,
) -> tuple[bool, list[str], dict]:
    """
    Validates every Markdown cell in knowledge_dir against strict schema, word-count,
    networkx DAG acyclicity, non-dangling edges, blocked_sources exclusion, and verbatim
    data/rag.sqlite excerpt provenance. Exports knowledge/graph_manifest.json when valid.
    """
    errors: list[str] = []
    if not rag_db_path.exists():
        return False, [f"Missing RAG SQLite database: {rag_db_path}"], {}

    blocked_entries = load_blocked_sources(blocked_path)
    blocked_urls = {_strip_markdown_url(b["url"]) for b in blocked_entries}
    for b in blocked_entries:
        if b.get("canonical_url"):
            blocked_urls.add(_strip_markdown_url(b["canonical_url"]))

    conn = connect_rag_db(rag_db_path)
    try:
        rag_sources_by_url: dict[str, dict] = {}
        rag_norm_chunks_by_url: dict[str, list[str]] = defaultdict(list)
        for row in conn.execute("SELECT source_id, title, url FROM sources").fetchall():
            rag_sources_by_url[row["url"]] = dict(row)
        for row in conn.execute("SELECT url, text FROM chunks").fetchall():
            rag_norm_chunks_by_url[row["url"]].append(_norm_ws(row["text"]))
    except sqlite3.Error as exc:
        conn.close()
        return False, [f"SQLite error reading RAG store: {exc}"], {}
    conn.close()

    md_files = sorted(
        p for p in knowledge_dir.rglob("*.md") if p.is_file()
    )
    if not md_files:
        return False, [f"No Markdown cells found under {knowledge_dir}"], {}

    nodes_by_id: dict[str, dict] = {}
    required_keys = {
        "id",
        "title",
        "topic",
        "topic_slug",
        "depth_tier",
        "depth_label",
        "read_time_mins",
        "prerequisites",
        "leads_to",
        "cross_topic_links",
        "sources",
    }

    for md_file in md_files:
        try:
            fm, body = parse_markdown_cell(md_file)
        except Exception as exc:
            errors.append(str(exc))
            continue

        missing = required_keys - set(fm.keys())
        if missing:
            errors.append(f"{md_file.name}: Missing frontmatter keys: {sorted(missing)}")
            continue

        nid = str(fm["id"]).strip()
        if md_file.stem != nid:
            errors.append(f"{md_file}: Filename stem '{md_file.stem}' != id '{nid}'")
        if nid in nodes_by_id:
            errors.append(f"{md_file}: Duplicate node id '{nid}'")
            continue

        topic_slug = str(fm["topic_slug"]).strip()
        if topic_slug not in TOPICS:
            errors.append(f"{nid}: Invalid topic_slug '{topic_slug}'")
        if md_file.parent.name != topic_slug:
            errors.append(
                f"{nid}: Parent folder '{md_file.parent.name}' != topic_slug '{topic_slug}'"
            )

        tier = fm["depth_tier"]
        if not isinstance(tier, int) or tier not in (1, 2, 3, 4):
            errors.append(f"{nid}: depth_tier must be integer in 1..4, got {tier!r}")
            continue
        if fm["depth_label"] != DEPTH_LABELS[tier]:
            errors.append(
                f"{nid}: depth_label '{fm['depth_label']}' != expected '{DEPTH_LABELS[tier]}'"
            )

        read_mins = fm["read_time_mins"]
        if not isinstance(read_mins, int) or not (1 <= read_mins <= 10):
            errors.append(f"{nid}: read_time_mins must be int in 1..10, got {read_mins!r}")

        words = count_prose_words(body)
        if not (WORD_COUNT_VALIDATOR_MIN <= words <= WORD_COUNT_VALIDATOR_MAX):
            errors.append(
                f"{nid}: Word count {words} outside valid range [{WORD_COUNT_VALIDATOR_MIN}, {WORD_COUNT_VALIDATOR_MAX}]"
            )

        for list_field in ("prerequisites", "leads_to", "cross_topic_links"):
            if not isinstance(fm[list_field], list):
                errors.append(f"{nid}: '{list_field}' must be a YAML list")

        sources = fm["sources"]
        if not isinstance(sources, list) or len(sources) < 2:
            errors.append(f"{nid}: Must declare >= 2 verified sources, got {len(sources) if isinstance(sources, list) else 0}")
            continue

        declared_refs: set[int] = set()
        for src in sources:
            if not isinstance(src, dict):
                errors.append(f"{nid}: Source item is not a dict")
                continue
            for sk in ("ref", "title", "url", "location", "note", "excerpt"):
                if sk not in src or src[sk] in (None, ""):
                    errors.append(f"{nid}: Source missing non-empty '{sk}'")
            ref_no = src.get("ref")
            if not isinstance(ref_no, int) or ref_no < 1:
                errors.append(f"{nid}: Invalid source ref {ref_no!r}")
                continue
            if ref_no in declared_refs:
                errors.append(f"{nid}: Duplicate source ref [{ref_no}]")
            declared_refs.add(ref_no)

            clean_url = _strip_markdown_url(str(src.get("url", "")))
            if clean_url in blocked_urls:
                errors.append(f"{nid}: Source [{ref_no}] URL '{clean_url}' is quarantined in blocked_sources.json!")
            for bdom in BLOCKED_DOMAINS:
                if bdom in clean_url.lower():
                    errors.append(f"{nid}: Source [{ref_no}] URL '{clean_url}' belongs to blocked domain '{bdom}'!")

            if clean_url not in rag_sources_by_url:
                errors.append(
                    f"{nid}: Source [{ref_no}] URL '{clean_url}' does not exist in data/rag.sqlite!"
                )
            else:
                norm_excerpt = _norm_ws(str(src.get("excerpt", "")))
                if len(norm_excerpt) < 25:
                    errors.append(f"{nid}: Source [{ref_no}] excerpt too short (<25 chars)")
                elif not any(norm_excerpt in ch for ch in rag_norm_chunks_by_url[clean_url]):
                    errors.append(
                        f"{nid}: Source [{ref_no}] excerpt is NOT a verbatim substring of any ingested RAG chunk for {clean_url}"
                    )

        # Verify inline [ref] citations match declared sources (excluding fenced/inline code & math)
        body_clean = re.sub(r"```.*?```", "", body, flags=re.DOTALL)
        body_clean = re.sub(r"`[^`]*`", "", body_clean)
        body_clean = re.sub(r"\$\$.*?\$\$", "", body_clean, flags=re.DOTALL)
        body_clean = re.sub(r"\$[^$\n]+\$", "", body_clean)
        cited_in_body = {
            int(m.group(1))
            for m in re.finditer(r"(?<![a-zA-Z0-9_])\[(\d{1,2})\](?!\()", body_clean)
        }
        missing_inline = declared_refs - cited_in_body
        dangling_inline = cited_in_body - declared_refs
        if missing_inline:
            errors.append(f"{nid}: Declared sources never cited inline in body: {sorted(missing_inline)}")
        if dangling_inline:
            errors.append(f"{nid}: Inline citations in body missing from YAML sources: {sorted(dangling_inline)}")

        nodes_by_id[nid] = {
            "id": nid,
            "title": str(fm["title"]),
            "topic": str(fm["topic"]),
            "topic_slug": topic_slug,
            "depth_tier": tier,
            "depth_label": str(fm["depth_label"]),
            "read_time_mins": int(read_mins),
            "word_count": words,
            "prerequisites": [str(x) for x in fm["prerequisites"]],
            "leads_to": [str(x) for x in fm["leads_to"]],
            "cross_topic_links": [str(x) for x in fm["cross_topic_links"]],
            "source_count": len(sources),
            "rel_path": f"{topic_slug}/{nid}.md",
        }

    # Global Graph Checks via networkx
    dag = nx.DiGraph()
    for nid in nodes_by_id:
        dag.add_node(nid)

    for nid, meta in nodes_by_id.items():
        for p in meta["prerequisites"]:
            if p not in nodes_by_id:
                errors.append(f"{nid}: Dangling prerequisite ID '{p}'")
            else:
                dag.add_edge(p, nid)
        for s in meta["leads_to"]:
            if s not in nodes_by_id:
                errors.append(f"{nid}: Dangling leads_to ID '{s}'")
            else:
                dag.add_edge(nid, s)
        for c in meta["cross_topic_links"]:
            if c not in nodes_by_id:
                errors.append(f"{nid}: Dangling cross_topic_links ID '{c}'")
            elif nodes_by_id[c]["topic_slug"] == meta["topic_slug"]:
                errors.append(f"{nid}: cross_topic_link '{c}' points to same topic '{meta['topic_slug']}'")

    if not nx.is_directed_acyclic_graph(dag):
        cycle = nx.find_cycle(dag)
        errors.append(f"Cycle detected in knowledge DAG: {cycle}")

    if errors:
        return False, errors, {}

    # Compute topological rank + per-topic tier-banded layout coordinates
    topo_order = list(nx.topological_sort(dag))
    topo_index = {nid: idx for idx, nid in enumerate(topo_order)}

    topic_layouts: dict[str, dict[str, dict]] = {}
    for t_slug in TOPICS:
        if any(n["topic_slug"] == t_slug for n in nodes_by_id.values()):
            topic_layouts[t_slug] = compute_topic_dag_layout(nodes_by_id, t_slug)

    manifest_nodes: list[dict] = []
    for nid in topo_order:
        meta = dict(nodes_by_id[nid])
        meta["topo_order"] = topo_index[nid]
        meta["layout"] = topic_layouts[meta["topic_slug"]][nid]
        manifest_nodes.append(meta)

    topic_summaries = []
    for t_slug, t_info in TOPICS.items():
        t_nodes = [n for n in manifest_nodes if n["topic_slug"] == t_slug]
        tier_counts = {str(t): sum(1 for n in t_nodes if n["depth_tier"] == t) for t in (1, 2, 3, 4)}
        topic_summaries.append(
            {
                "topic_slug": t_slug,
                "title": t_info["title"],
                "subtitle": t_info["subtitle"],
                "total_nodes": len(t_nodes),
                "tier_counts": tier_counts,
            }
        )

    manifest = {
        "schema_version": 1,
        "total_nodes": len(manifest_nodes),
        "total_edges": dag.number_of_edges(),
        "topics": topic_summaries,
        "nodes": manifest_nodes,
    }

    if manifest_out_path is not None:
        manifest_out_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_out_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    return True, [], manifest


def main() -> int:
    ok, errs, manifest = validate_knowledge_corpus()
    if not ok:
        print(f"[VALIDATION FAILED] {len(errs)} error(s):", file=sys.stderr)
        for e in errs[:40]:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(
        f"[VALIDATION PASSED] {manifest['total_nodes']} cells, "
        f"{manifest['total_edges']} DAG edges, 0 cycles, 0 dangling IDs -> {GRAPH_MANIFEST_PATH}"
    )
    for t in manifest["topics"]:
        print(f"  * {t['topic_slug']}: {t['total_nodes']} cells {t['tier_counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
