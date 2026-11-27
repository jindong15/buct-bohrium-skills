#!/usr/bin/env python3
"""
kg_align_and_merge.py — Conservative cross-paper entity alignment, conflict
registry, and incremental-update engine for Literature Knowledge Graphs.

Core guarantees:
  1. Preserves stable canonical IDs (supports incremental update via --base-graph).
  2. Merges cross-paper entities ONLY with explicit textual/canonical justification
     (same entity type, non-generic term, matching normalized name or verified
     acronym-definition pair, and compatible physical/instance scope).
  3. Explicitly blocks unsafe merges and records them in `non_merge_conflicts[]`:
     - Generic scientific terms across papers (e.g., "baseline", "catalyst", "sample")
     - Paper-scoped physical samples, experimental setups, or numeric findings
     - Homonyms / identical acronyms with conflicting full expansions or types
  4. Never collapses findings or experimental conditions from different papers into
     one undifferentiated claim; detects & logs cross-paper relation conflicts.
"""

from __future__ import annotations

import argparse
import copy
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from kg_schema import extract_acronym_pair, is_generic_term, normalize_surface


# Node types that represent paper-specific concrete observations/conditions and should
# never be merged across independent papers even if phrased similarly.
PAPER_SCOPED_TYPES: Set[str] = {"Finding", "Condition"}


def _node_sources(node: Dict[str, Any]) -> Set[str]:
    return {
        str(pr.get("source_id"))
        for pr in (node.get("provenance") or [])
        if isinstance(pr, dict) and pr.get("source_id")
    }


def _all_surface_forms(node: Dict[str, Any]) -> Set[str]:
    forms = {str(node.get("name") or "").strip()}
    for a in (node.get("aliases") or []):
        if isinstance(a, str) and a.strip():
            forms.add(a.strip())
    return {f for f in forms if f}


def _build_acronym_index(node: Dict[str, Any]) -> Tuple[Set[str], Set[str], Dict[str, Set[str]]]:
    """Return (norm_forms, uppercase_acronyms, acronym->full_norm_expansions)."""
    norm_forms: Set[str] = set()
    acronyms: Set[str] = set()
    acr_to_full: Dict[str, Set[str]] = defaultdict(set)

    for raw in _all_surface_forms(node):
        nf = normalize_surface(raw)
        if nf:
            norm_forms.add(nf)
        full_n, acr = extract_acronym_pair(raw)
        if full_n and acr:
            norm_forms.add(full_n)
            acronyms.add(acr)
            acr_to_full[acr].add(full_n)
        elif raw.isupper() and 2 <= len(raw) <= 12 and raw.replace("-", "").isalnum():
            acronyms.add(raw)

    return norm_forms, acronyms, acr_to_full


def _evaluate_pair(
    a: Dict[str, Any],
    b: Dict[str, Any],
) -> Tuple[str, str, str]:
    """
    Classify candidate pair (a, b) into:
      ("merge", rationale_code, explanation)
      ("non_merge_conflict", conflict_type, explanation)
      ("uncertain", reason_code, explanation)
      ("unrelated", "", "")
    """
    norms_a, acrs_a, map_a = _build_acronym_index(a)
    norms_b, acrs_b, map_b = _build_acronym_index(b)

    shared_norms = norms_a & norms_b
    shared_acrs = acrs_a & acrs_b
    # Also check if one node's acronym matches the other's defined acronym-expansion pair
    defined_acr_match = False
    matched_acr_detail = ""
    for acr in shared_acrs:
        fulls_a = map_a.get(acr, set())
        fulls_b = map_b.get(acr, set())
        if fulls_a and fulls_b:
            if fulls_a & fulls_b:
                defined_acr_match = True
                matched_acr_detail = f"Acronym '{acr}' expands identically to '{sorted(fulls_a & fulls_b)[0]}'"
            else:
                return (
                    "non_merge_conflict",
                    "homonym_acronym_clash",
                    f"Shared acronym '{acr}' has conflicting expansions: {sorted(fulls_a)} vs {sorted(fulls_b)}; kept distinct.",
                )
        elif (fulls_a and (fulls_a & norms_b)) or (fulls_b and (fulls_b & norms_a)):
            defined_acr_match = True
            matched_acr_detail = f"Acronym '{acr}' matches explicit expansion in peer node"

    if not shared_norms and not shared_acrs:
        return "unrelated", "", ""

    src_a = _node_sources(a)
    src_b = _node_sources(b)
    cross_paper = bool(src_a and src_b and src_a != src_b)
    type_a = str(a.get("type") or "")
    type_b = str(b.get("type") or "")

    # 1. Explicit instance-scope mismatch (e.g. physical sample/dataset version/model checkpoint)
    scope_a = a.get("instance_scope")
    scope_b = b.get("instance_scope")
    if scope_a and scope_b and scope_a != scope_b:
        return (
            "non_merge_conflict",
            "different_instance_scope",
            f"Distinct instance_scope ('{scope_a}' vs '{scope_b}') despite surface overlap; kept separate.",
        )

    # 2. Incompatible entity types
    if type_a != type_b:
        return (
            "non_merge_conflict",
            "incompatible_entity_type",
            f"Surface match on {sorted(shared_norms or shared_acrs)}, but entity types differ ('{type_a}' vs '{type_b}'); kept separate.",
        )

    # 3. Paper-scoped concrete observations/conditions cannot be collapsed across papers
    if cross_paper and type_a in PAPER_SCOPED_TYPES:
        return (
            "non_merge_conflict",
            "different_experimental_condition_or_finding",
            f"Type '{type_a}' represents paper-specific findings/conditions across {sorted(src_a)} and {sorted(src_b)}; must not be merged.",
        )

    # 4. Generic scientific terms cannot be force-merged across papers
    if cross_paper and (is_generic_term(str(a.get("name", ""))) or is_generic_term(str(b.get("name", "")))):
        return (
            "non_merge_conflict",
            "generic_term_different_instance",
            f"Generic term '{a.get('name')}' / '{b.get('name')}' across independent papers ({sorted(src_a)} vs {sorted(src_b)}) "
            f"does not prove identical physical sample, model instance, dataset, or experimental condition; kept separate.",
        )

    # 5. Safe verified merge: exact canonical surface match or verified acronym-expansion match
    if shared_norms or defined_acr_match:
        rationale = matched_acr_detail if defined_acr_match else f"Exact normalized canonical surface match on {sorted(shared_norms)} with identical type '{type_a}'"
        return "merge", "verified_canonical_or_acronym_match", rationale

    # 6. Bare shared acronym without verified expansion in both papers -> flag uncertain, do NOT force merge
    if shared_acrs:
        return (
            "uncertain",
            "unverified_bare_acronym_overlap",
            f"Shared bare acronym {sorted(shared_acrs)} without confirmed identical full expansion across {sorted(src_a)} and {sorted(src_b)}; left unmerged pending verification.",
        )

    return "unrelated", "", ""


def _dedup_provenance(provs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for p in provs:
        key = (p.get("source_id"), p.get("paragraph_id"), (p.get("quote") or "").strip()[:120])
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def align_and_merge(
    incoming_kg: Dict[str, Any],
    base_kg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Align and conservatively merge entities across papers (or incrementally merge
    `incoming_kg` into `base_kg` while preserving base node IDs).
    """
    is_incremental = base_kg is not None
    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    id_remap: Dict[str, str] = {}

    merge_decisions: List[Dict[str, Any]] = list((base_kg or {}).get("merge_decisions") or [])
    non_merge_conflicts: List[Dict[str, Any]] = list((base_kg or {}).get("non_merge_conflicts") or [])
    uncertain_alignments: List[Dict[str, Any]] = list((base_kg or {}).get("uncertain_alignments") or [])
    incremental_log: Dict[str, Any] = {
        "mode": "incremental_update" if is_incremental else "full_corpus_alignment",
        "added_node_ids": [],
        "merged_into_existing_ids": [],
        "added_edge_ids": [],
        "cross_paper_relation_conflicts": [],
    }

    if base_kg is not None:
        for bn in base_kg.get("nodes", []):
            nodes.append(copy.deepcopy(bn))
        for be in base_kg.get("edges", []):
            edges.append(copy.deepcopy(be))

    existing_ids = {n["id"] for n in nodes}
    seen_conflict_pairs: Set[Tuple[str, str]] = set()

    for raw_node in incoming_kg.get("nodes", []):
        cand = copy.deepcopy(raw_node)
        cand_id = str(cand["id"])
        merged_target: Optional[Dict[str, Any]] = None

        for existing in nodes:
            if existing["id"] == cand_id:
                merged_target = existing
                decision_reason = "Exact same node ID preserved during incremental update"
                decision_code = "exact_id_match"
                break
            verdict, code, explanation = _evaluate_pair(existing, cand)
            pair_key = tuple(sorted((existing["id"], cand_id)))
            if verdict == "merge":
                merged_target = existing
                decision_reason = explanation
                decision_code = code
                break
            elif verdict == "non_merge_conflict" and pair_key not in seen_conflict_pairs:
                seen_conflict_pairs.add(pair_key)
                non_merge_conflicts.append({
                    "node_a": {"id": existing["id"], "name": existing["name"], "type": existing["type"], "sources": sorted(_node_sources(existing))},
                    "node_b": {"id": cand_id, "name": cand["name"], "type": cand["type"], "sources": sorted(_node_sources(cand))},
                    "conflict_type": code,
                    "decision": "kept_separate",
                    "reason": explanation,
                })
            elif verdict == "uncertain" and pair_key not in seen_conflict_pairs:
                seen_conflict_pairs.add(pair_key)
                uncertain_alignments.append({
                    "node_a": {"id": existing["id"], "name": existing["name"], "type": existing["type"], "sources": sorted(_node_sources(existing))},
                    "node_b": {"id": cand_id, "name": cand["name"], "type": cand["type"], "sources": sorted(_node_sources(cand))},
                    "reason_code": code,
                    "decision": "left_unmerged_for_review",
                    "reason": explanation,
                })

        if merged_target is not None:
            canon_id = merged_target["id"]
            id_remap[cand_id] = canon_id
            # Merge aliases and provenance without losing any paper-level evidence
            merged_aliases = sorted(
                (_all_surface_forms(merged_target) | _all_surface_forms(cand)) - {merged_target["name"]}
            )
            merged_target["aliases"] = merged_aliases
            merged_target["provenance"] = _dedup_provenance(
                (merged_target.get("provenance") or []) + (cand.get("provenance") or [])
            )
            merged_target["source_ids"] = sorted(_node_sources(merged_target))
            incremental_log["merged_into_existing_ids"].append({"incoming_id": cand_id, "canonical_id": canon_id})
            merge_decisions.append({
                "canonical_id": canon_id,
                "canonical_name": merged_target["name"],
                "merged_node_id": cand_id,
                "merged_surface_name": cand["name"],
                "entity_type": merged_target["type"],
                "rationale_code": decision_code,
                "rationale": decision_reason,
                "sources_combined": merged_target["source_ids"],
            })
        else:
            # Ensure unique ID when adding new node
            new_id = cand_id
            suffix = 2
            while new_id in existing_ids:
                new_id = f"{cand_id}_v{suffix}"
                suffix += 1
            id_remap[cand_id] = new_id
            cand["id"] = new_id
            cand["aliases"] = sorted(set(cand.get("aliases") or []) - {cand["name"]})
            cand["source_ids"] = sorted(_node_sources(cand))
            existing_ids.add(new_id)
            nodes.append(cand)
            incremental_log["added_node_ids"].append(new_id)

    # Preserve existing manual merge/non-merge annotations from incoming KG if supplied
    for extra_m in (incoming_kg.get("merge_decisions") or []):
        if extra_m not in merge_decisions:
            merge_decisions.append(extra_m)
    for extra_nm in (incoming_kg.get("non_merge_conflicts") or []):
        if extra_nm not in non_merge_conflicts:
            non_merge_conflicts.append(extra_nm)

    # Remap & add edges (keeping per-paper edges distinct whenever source_ids or conditions differ!)
    existing_edge_sigs = {
        (e["source"], e["relation"], e["target"], str(e.get("conditions") or ""), tuple(sorted(p.get("source_id", "") for p in (e.get("provenance") or []))))
        for e in edges
    }
    existing_edge_ids = {e["id"] for e in edges}

    for raw_edge in incoming_kg.get("edges", []):
        e = copy.deepcopy(raw_edge)
        e["source"] = id_remap.get(e["source"], e["source"])
        e["target"] = id_remap.get(e["target"], e["target"])
        e_sources = tuple(sorted({str(p.get("source_id", "")) for p in (e.get("provenance") or []) if p.get("source_id")}))
        sig = (e["source"], e["relation"], e["target"], str(e.get("conditions") or ""), e_sources)
        if sig in existing_edge_sigs:
            continue
        eid = str(e.get("id") or f"e_{len(edges)+1:04d}")
        suffix = 2
        while eid in existing_edge_ids:
            eid = f"{e.get('id', 'e')}_{suffix}"
            suffix += 1
        e["id"] = eid
        e["source_ids"] = list(e_sources)
        existing_edge_ids.add(eid)
        existing_edge_sigs.add(sig)
        edges.append(e)
        incremental_log["added_edge_ids"].append(eid)

    # Detect cross-paper relation conflicts (e.g. SUPPORTS vs CONTRADICTS or opposing OUTPERFORMS)
    rel_conflicts: List[Dict[str, Any]] = []
    for i in range(len(edges)):
        for j in range(i + 1, len(edges)):
            e1, e2 = edges[i], edges[j]
            s1, s2 = set(e1.get("source_ids") or []), set(e2.get("source_ids") or [])
            if not s1 or not s2 or s1 == s2:
                continue
            same_pair = (e1["source"] == e2["source"] and e1["target"] == e2["target"])
            rev_pair = (e1["source"] == e2["target"] and e1["target"] == e2["source"])
            if same_pair and {e1["relation"], e2["relation"]} == {"SUPPORTS", "CONTRADICTS"}:
                rel_conflicts.append({
                    "conflict_type": "opposing_polarity",
                    "edge_a": e1["id"],
                    "edge_b": e2["id"],
                    "description": f"Opposing relations ({e1['relation']} vs {e2['relation']}) between {e1['source']} and {e1['target']} across {sorted(s1)} vs {sorted(s2)}; both preserved with separate conditions.",
                })
            elif rev_pair and e1["relation"] == "OUTPERFORMS" and e2["relation"] == "OUTPERFORMS":
                rel_conflicts.append({
                    "conflict_type": "reversed_outperforms",
                    "edge_a": e1["id"],
                    "edge_b": e2["id"],
                    "description": f"Reversed OUTPERFORMS direction between {e1['source']} and {e1['target']} across {sorted(s1)} vs {sorted(s2)}; preserved with per-paper experimental conditions.",
                })
    incremental_log["cross_paper_relation_conflicts"] = rel_conflicts

    return {
        "schema_version": "1.0",
        "metadata": incoming_kg.get("metadata") or (base_kg or {}).get("metadata") or {},
        "nodes": nodes,
        "edges": edges,
        "merge_decisions": merge_decisions,
        "non_merge_conflicts": non_merge_conflicts,
        "uncertain_alignments": uncertain_alignments,
        "relation_conflicts": rel_conflicts,
        "incremental_update_log": incremental_log,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Conservative cross-paper KG entity alignment & incremental merge.")
    parser.add_argument("--incoming", required=True, help="Incoming candidate KG JSON path")
    parser.add_argument("--base-graph", default=None, help="Optional existing base KG JSON for incremental update")
    parser.add_argument("--out", required=True, help="Aligned KG output JSON path")
    args = parser.parse_args()

    incoming = json.loads(Path(args.incoming).read_text(encoding="utf-8"))
    base = json.loads(Path(args.base_graph).read_text(encoding="utf-8")) if args.base_graph else None
    aligned = align_and_merge(incoming, base)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(aligned, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "mode": aligned["incremental_update_log"]["mode"],
        "node_count": len(aligned["nodes"]),
        "edge_count": len(aligned["edges"]),
        "merge_decisions": len(aligned["merge_decisions"]),
        "non_merge_conflicts": len(aligned["non_merge_conflicts"]),
        "uncertain_alignments": len(aligned["uncertain_alignments"]),
        "relation_conflicts": len(aligned["relation_conflicts"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
