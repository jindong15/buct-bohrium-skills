#!/usr/bin/env python3
"""
kg_query_engine.py — Executable graph query engine for Literature Knowledge Graphs.

Executes reproducible, declarative graph queries directly over knowledge_graph.json
and returns for EVERY query:
  - query_id, question, executable query_spec
  - status ("answered" | "partially_answered" | "indeterminable")
  - matched subgraph (nodes[], edges[], paths[])
  - verbatim supporting_evidence[] (source_id, paragraph_id, quote)
  - indeterminable_relations[] explaining explicitly what cannot be concluded

Supports both custom query lists (--queries) and automatic generation of >=4
high-value scientific queries covering cross-paper alignment, multi-hop method-to-finding
chains, non-merge/conflict boundaries, and cross-paper direct comparability.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


def _collect_evidence(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    ev: List[Dict[str, Any]] = []
    for item_kind, items in (("edge", edges), ("node", nodes)):
        for it in items:
            for pr in (it.get("provenance") or []):
                key = (pr.get("source_id"), pr.get("paragraph_id"), (pr.get("quote") or "")[:100])
                if key not in seen:
                    seen.add(key)
                    ev.append({
                        "anchored_to": f"{item_kind}:{it['id']}",
                        "source_id": pr.get("source_id"),
                        "paragraph_id": pr.get("paragraph_id"),
                        "quote": pr.get("quote") or pr.get("verbatim_quote"),
                    })
    return ev


def _shortest_paths(
    adj: Dict[str, List[Tuple[str, Dict[str, Any]]]],
    start_ids: List[str],
    target_ids: Set[str],
    max_depth: int = 3,
    allowed_relations: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    paths: List[Dict[str, Any]] = []
    for start in start_ids:
        queue: deque = deque([(start, [start], [])])
        visited_depth = {start: 0}
        while queue:
            cur, node_seq, edge_seq = queue.popleft()
            if len(edge_seq) >= max_depth:
                continue
            for nxt, edge in adj.get(cur, []):
                if allowed_relations and edge.get("relation") not in allowed_relations:
                    continue
                if nxt in node_seq:
                    continue
                new_nodes = node_seq + [nxt]
                new_edges = edge_seq + [edge["id"]]
                if nxt in target_ids:
                    paths.append({"node_ids": new_nodes, "edge_ids": new_edges})
                if len(new_edges) < max_depth and visited_depth.get(nxt, 99) >= len(new_edges):
                    visited_depth[nxt] = len(new_edges)
                    queue.append((nxt, new_nodes, new_edges))
    return paths[:20]


def execute_single_query(kg: Dict[str, Any], spec: Dict[str, Any]) -> Dict[str, Any]:
    nodes_by_id = {n["id"]: n for n in kg.get("nodes", [])}
    edges_by_id = {e["id"]: e for e in kg.get("edges", [])}
    adj_dir: Dict[str, List[Tuple[str, Dict[str, Any]]]] = defaultdict(list)
    adj_undir: Dict[str, List[Tuple[str, Dict[str, Any]]]] = defaultdict(list)
    for e in kg.get("edges", []):
        adj_dir[e["source"]].append((e["target"], e))
        adj_undir[e["source"]].append((e["target"], e))
        adj_undir[e["target"]].append((e["source"], e))

    qid = spec.get("query_id", "Q_custom")
    qtype = spec.get("query_type", "entity_neighborhood")
    question = spec.get("question", "")

    matched_node_ids: Set[str] = set()
    matched_edge_ids: Set[str] = set()
    paths: List[Dict[str, Any]] = []
    indeterminable: List[Dict[str, Any]] = []
    answer_summary = ""
    status = "answered"

    if qtype == "cross_paper_shared_concepts":
        shared_nodes = [
            n for n in kg.get("nodes", [])
            if len({p.get("source_id") for p in (n.get("provenance") or []) if p.get("source_id")}) >= 2
        ]
        for n in shared_nodes:
            matched_node_ids.add(n["id"])
            for _, e in adj_undir.get(n["id"], []):
                matched_edge_ids.add(e["id"])
                matched_node_ids.add(e["source"])
                matched_node_ids.add(e["target"])
        if shared_nodes:
            names = [f"{n['name']} ({n['type']})" for n in shared_nodes]
            answer_summary = f"Found {len(shared_nodes)} evidence-backed canonical concept(s) shared across independent papers: {', '.join(names)}."
            if kg.get("non_merge_conflicts"):
                indeterminable.append({
                    "scope": "cross_paper_non_merged_candidates",
                    "reason": f"{len(kg['non_merge_conflicts'])} surface-similar candidate pair(s) were intentionally NOT merged due to generic terms, distinct physical instances, or type/condition conflicts.",
                })
        else:
            status = "indeterminable"
            answer_summary = "No canonical entities met conservative cross-paper merge criteria across the independent papers."
            indeterminable.append({
                "scope": "cross_paper_entity_identity",
                "reason": "The two papers share no verified identical non-generic named entities with explicit textual alignment evidence.",
            })

    elif qtype == "method_metric_finding_trace":
        src_types = set(spec.get("start_types") or ["Method", "Model_or_System", "Material"])
        tgt_types = set(spec.get("target_types") or ["Finding", "Metric", "Task"])
        max_depth = int(spec.get("max_depth", 3))
        start_ids = [n["id"] for n in kg.get("nodes", []) if n.get("type") in src_types]
        target_ids = {n["id"] for n in kg.get("nodes", []) if n.get("type") in tgt_types}
        paths = _shortest_paths(adj_dir, start_ids, target_ids, max_depth=max_depth)
        for p in paths:
            matched_node_ids.update(p["node_ids"])
            matched_edge_ids.update(p["edge_ids"])
        if paths:
            answer_summary = f"Traced {len(paths)} directed evidence chain(s) from {sorted(src_types)} to {sorted(tgt_types)} across {len(matched_node_ids)} nodes and {len(matched_edge_ids)} edges."
            # Check if any chain lacks explicit experimental condition
            for eid in matched_edge_ids:
                e = edges_by_id[eid]
                if e["relation"] in ("ACHIEVES", "OUTPERFORMS") and not e.get("conditions"):
                    indeterminable.append({
                        "edge_id": eid,
                        "reason": "Experimental conditions/applicability were not reported in the linked text.",
                    })
        else:
            status = "indeterminable"
            answer_summary = f"No directed multi-hop path connects {sorted(src_types)} to {sorted(tgt_types)} within depth {max_depth}."
            indeterminable.append({
                "scope": "method_to_finding_linkage",
                "reason": "Graph contains no directed edge sequence connecting the queried entity types.",
            })

    elif qtype == "non_merge_and_conflict_audit":
        nm = kg.get("non_merge_conflicts") or []
        rc = kg.get("relation_conflicts") or []
        ua = kg.get("uncertain_alignments") or []
        for item in nm + ua:
            for k in ("node_a", "node_b"):
                nid = (item.get(k) or {}).get("id")
                if nid in nodes_by_id:
                    matched_node_ids.add(nid)
        for item in rc:
            for k in ("edge_a", "edge_b"):
                eid = item.get(k)
                if eid in edges_by_id:
                    matched_edge_ids.add(eid)
                    matched_node_ids.add(edges_by_id[eid]["source"])
                    matched_node_ids.add(edges_by_id[eid]["target"])
        answer_summary = (
            f"Audited {len(nm)} non-merge conflict(s), {len(ua)} uncertain alignment candidate(s), "
            f"and {len(rc)} cross-paper relation conflict(s)."
        )
        if not nm and not rc and not ua:
            status = "partially_answered"
            indeterminable.append({
                "scope": "conflict_audit",
                "reason": "No conflicting alignments or opposing edges were triggered; absence of conflict does not imply identical experimental conditions.",
            })
        else:
            for item in nm:
                indeterminable.append({
                    "pair": [item["node_a"]["id"], item["node_b"]["id"]],
                    "conflict_type": item.get("conflict_type"),
                    "reason": item.get("reason"),
                })

    elif qtype == "cross_paper_direct_comparison":
        # Check whether an explicit direct OUTPERFORMS / COMPARES_WITH edge connects nodes from distinct papers
        all_sids = sorted({
            pr.get("source_id")
            for n in kg.get("nodes", [])
            for pr in (n.get("provenance") or [])
            if pr.get("source_id")
        })
        direct_cross_edges = []
        for e in kg.get("edges", []):
            if e.get("relation") not in ("OUTPERFORMS", "COMPARES_WITH", "CONTRADICTS", "SUPPORTS"):
                continue
            src_n = nodes_by_id.get(e["source"])
            tgt_n = nodes_by_id.get(e["target"])
            if not src_n or not tgt_n:
                continue
            s_a = {p.get("source_id") for p in (src_n.get("provenance") or []) if p.get("source_id")}
            s_b = {p.get("source_id") for p in (tgt_n.get("provenance") or []) if p.get("source_id")}
            if s_a and s_b and s_a.isdisjoint(s_b):
                direct_cross_edges.append(e)

        if direct_cross_edges:
            for e in direct_cross_edges:
                matched_edge_ids.add(e["id"])
                matched_node_ids.add(e["source"])
                matched_node_ids.add(e["target"])
            answer_summary = f"Found {len(direct_cross_edges)} direct cross-paper comparative edge(s)."
        else:
            status = "indeterminable"
            # Include representative primary method/material nodes from each paper as evidence of why they cannot be directly ranked
            for sid in all_sids:
                for n in kg.get("nodes", []):
                    ns = {p.get("source_id") for p in (n.get("provenance") or [])}
                    if sid in ns and n.get("type") in ("Method", "Material", "Model_or_System"):
                        matched_node_ids.add(n["id"])
                        break
            answer_summary = (
                "Indeterminable: No direct head-to-head comparative evidence links Paper 1's and Paper 2's "
                "methods/materials under identical experimental conditions, datasets, or samples."
            )
            indeterminable.append({
                "scope": "cross_paper_head_to_head_superiority",
                "papers_checked": all_sids,
                "reason": (
                    "The two independent papers report measurements under separate protocols/datasets without a direct "
                    "controlled comparison; numeric values from separate papers cannot be merged or ranked as equivalent. "
                    "Images, supplementary files, and raw underlying data are also absent from the text corpus."
                ),
            })

    elif qtype == "entity_neighborhood":
        target_name = str(spec.get("entity_name") or "").strip().lower()
        target_id = spec.get("entity_id")
        seeds = []
        for n in kg.get("nodes", []):
            if target_id and n["id"] == target_id:
                seeds.append(n["id"])
            elif target_name and (
                target_name in n["name"].lower()
                or any(target_name in str(a).lower() for a in (n.get("aliases") or []))
            ):
                seeds.append(n["id"])
        for sid in seeds:
            matched_node_ids.add(sid)
            for nb, e in adj_undir.get(sid, []):
                matched_node_ids.add(nb)
                matched_edge_ids.add(e["id"])
        if seeds:
            answer_summary = f"Matched {len(seeds)} seed node(s) with {len(matched_edge_ids)} incident evidence-backed edge(s)."
        else:
            status = "indeterminable"
            answer_summary = f"No entity matching '{target_name or target_id}' exists in the verified knowledge graph."
            indeterminable.append({
                "scope": "entity_lookup",
                "reason": f"Entity '{target_name or target_id}' is not reported in the indexed corpus.",
            })

    elif qtype == "multi_hop_path":
        src_id = spec.get("source_id")
        tgt_id = spec.get("target_id")
        max_depth = int(spec.get("max_depth", 4))
        if src_id in nodes_by_id and tgt_id in nodes_by_id:
            paths = _shortest_paths(adj_undir, [src_id], {tgt_id}, max_depth=max_depth)
            for p in paths:
                matched_node_ids.update(p["node_ids"])
                matched_edge_ids.update(p["edge_ids"])
        if paths:
            answer_summary = f"Found {len(paths)} path(s) between '{src_id}' and '{tgt_id}' (<= {max_depth} hops)."
        else:
            status = "indeterminable"
            answer_summary = f"No verified graph path connects '{src_id}' and '{tgt_id}' within {max_depth} hops."
            indeterminable.append({
                "scope": "path_connectivity",
                "reason": f"No evidence-backed edge sequence connects '{src_id}' to '{tgt_id}'.",
            })

    matched_nodes = [nodes_by_id[nid] for nid in sorted(matched_node_ids) if nid in nodes_by_id]
    matched_edges = [edges_by_id[eid] for eid in sorted(matched_edge_ids) if eid in edges_by_id]
    evidence = _collect_evidence(matched_nodes, matched_edges)

    return {
        "query_id": qid,
        "question": question,
        "query_spec": spec,
        "status": status,
        "answer_summary": answer_summary,
        "subgraph": {
            "node_count": len(matched_nodes),
            "edge_count": len(matched_edges),
            "node_ids": [n["id"] for n in matched_nodes],
            "edge_ids": [e["id"] for e in matched_edges],
            "nodes": [
                {"id": n["id"], "name": n["name"], "type": n["type"], "source_ids": n.get("source_ids", [])}
                for n in matched_nodes
            ],
            "edges": [
                {
                    "id": e["id"],
                    "source": e["source"],
                    "relation": e["relation"],
                    "target": e["target"],
                    "conditions": e.get("conditions"),
                    "claim_origin": e.get("claim_origin"),
                    "evidence_strength": e.get("evidence_strength"),
                }
                for e in matched_edges
            ],
            "paths": paths,
        },
        "supporting_evidence": evidence,
        "indeterminable_relations": indeterminable,
    }


def default_query_suite() -> List[Dict[str, Any]]:
    return [
        {
            "query_id": "Q1_cross_paper_shared_concepts",
            "query_type": "cross_paper_shared_concepts",
            "question": "Which canonical scientific concepts, methods, materials, or metrics are shared with explicit alignment evidence across both independent papers, and what is their supporting subgraph?",
        },
        {
            "query_id": "Q2_method_metric_finding_chains",
            "query_type": "method_metric_finding_trace",
            "question": "What evidence-backed directed chains link Methods/Models/Materials to Tasks, Metrics, and Findings in each paper, including experimental applicability conditions?",
            "start_types": ["Method", "Model_or_System", "Material"],
            "target_types": ["Finding", "Metric", "Task"],
            "max_depth": 3,
        },
        {
            "query_id": "Q3_non_merge_and_conflict_audit",
            "query_type": "non_merge_and_conflict_audit",
            "question": "Which cross-paper candidate pairs or relations exhibit surface overlap, generic-term ambiguity, or polarity conflicts and were explicitly kept unmerged or flagged?",
        },
        {
            "query_id": "Q4_cross_paper_direct_comparison",
            "query_type": "cross_paper_direct_comparison",
            "question": "Can a direct head-to-head superiority or equivalence relation be established between Paper 1's and Paper 2's methods/materials from the corpus, or is cross-paper ranking indeterminable?",
        },
    ]


def run_queries(kg_path: Path, queries_path: Optional[Path], out_path: Path) -> Dict[str, Any]:
    kg = json.loads(kg_path.read_text(encoding="utf-8"))
    if queries_path and queries_path.is_file():
        q_specs = json.loads(queries_path.read_text(encoding="utf-8"))
        if isinstance(q_specs, dict) and isinstance(q_specs.get("queries"), list):
            q_specs = q_specs["queries"]
    else:
        q_specs = default_query_suite()

    results = [execute_single_query(kg, spec) for spec in q_specs]
    payload = {
        "kg_source": str(kg_path),
        "executed_query_count": len(results),
        "queries": results,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute verifiable queries over a literature knowledge graph.")
    parser.add_argument("--kg", required=True, help="Aligned knowledge_graph.json path")
    parser.add_argument("--queries", default=None, help="Optional custom JSON query specs list")
    parser.add_argument("--out", required=True, help="Output query_results.json path")
    args = parser.parse_args()

    res = run_queries(Path(args.kg), Path(args.queries) if args.queries else None, Path(args.out))
    print(json.dumps({
        "executed_query_count": res["executed_query_count"],
        "statuses": {q["query_id"]: q["status"] for q in res["queries"]},
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
