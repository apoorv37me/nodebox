from __future__ import annotations

from collections import Counter
import networkx as nx

from pipeline.config import TOPICS
from pipeline.curriculum import generate_ordered_curriculum


def test_pilot_40_cells_balanced_tiers_and_acyclic() -> None:
    pilot = generate_ordered_curriculum(40)
    assert len(pilot) == 40

    by_topic_tier = Counter((n.topic_slug, n.depth_tier) for n in pilot)
    for t_slug in TOPICS:
        for tier in (1, 2, 3, 4):
            assert by_topic_tier[(t_slug, tier)] == 2, f"Expected 2 cells for {(t_slug, tier)}"

    ids = {n.node_id for n in pilot}
    assert "llm-t2-why-sqrt-dk" in ids

    g = nx.DiGraph()
    cross_count = 0
    for n in pilot:
        g.add_node(n.node_id)
        for p in n.prerequisites:
            assert p in ids
            g.add_edge(p, n.node_id)
        for s in n.leads_to:
            assert s in ids
            g.add_edge(n.node_id, s)
        for c in n.cross_topic_links:
            assert c in ids
            cross_count += 1

    assert nx.is_directed_acyclic_graph(g)
    assert cross_count >= 8


def test_full_1000_cell_curriculum_acyclic_and_non_dangling() -> None:
    full = generate_ordered_curriculum(1000)
    assert len(full) == 1000
    ids = {n.node_id for n in full}
    assert len(ids) == 1000

    g = nx.DiGraph()
    for n in full:
        g.add_node(n.node_id)
        for p in n.prerequisites:
            assert p in ids
            g.add_edge(p, n.node_id)
        for s in n.leads_to:
            assert s in ids
            g.add_edge(n.node_id, s)
        for c in n.cross_topic_links:
            assert c in ids

    assert nx.is_directed_acyclic_graph(g)
