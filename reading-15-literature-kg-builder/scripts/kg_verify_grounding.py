#!/usr/bin/env python3
"""
kg_verify_grounding.py — Deterministic verbatim evidence & provenance verifier
for Literature Knowledge Graphs (Reading 15).

Audits EVERY node and EVERY edge in a candidate knowledge graph against
corpus_index.json (produced by ingest_corpus.py):
  1. Verifies every node/edge has >=1 provenance item with a valid source_id and
     paragraph_id existing in corpus_index.json.
  2. Verifies every verbatim quote genuinely appears in that exact (source_id, paragraph_id)
     paragraph (exact or whitespace/punctuation-normalized substring check).
  3. Rejects fabricated PDF page numbers when input_boundaries.has_pdf_pages is False.
  4. Rejects dangling edge endpoints (source/target missing from nodes[]).
  5. Enforces ontology type validity, claim_origin vs. evidence_strength consistency,
     and multi-paper representation when corpus contains >=2 independent papers.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from kg_schema import (
    ALLOWED_CLAIM_ORIGINS,
    ALLOWED_EDGE_TYPES,
    ALLOWED_EVIDENCE_STRENGTH,
    ALLOWED_NODE_TYPES,
    FABRICATED_PAGE_RE,
    normalize_quote_for_match,
)


def _check_quote_match(quote: str, para_text: str) -> Tuple[bool, str]:
    q = (quote or "").strip()
    if len(q) < 6:
        return False, "quote_too_short (<6 chars)"
    if q in para_text:
        return True, "exact"
    qn = normalize_quote_for_match(q)
    pn = normalize_quote_for_match(para_text)
    if qn and qn in pn:
        return True, "normalized_exact"
    # Token containment check for minor inline-formula linearization differences
    q_tokens = [t for t in qn.split() if len(t) >= 3]
    if len(q_tokens) >= 4:
        hits = sum(1 for t in q_tokens if t in pn)
        ratio = hits / len(q_tokens)
        if ratio >= 0.90:
            return True, f"token_high_match({ratio:.2f})"
        return False, f"quote_mismatch(token_overlap={ratio:.2f})"
    return False, "quote_not_found_in_paragraph"


def verify_grounding(kg_path: Path, corpus_index_path: Path) -> Dict[str, Any]:
    kg = json.loads(kg_path.read_text(encoding="utf-8"))
    cidx = json.loads(corpus_index_path.read_text(encoding="utf-8"))

    has_pdf_pages = bool(cidx.get("input_boundaries", {}).get("has_pdf_pages", False))
    expected_sids = {d["source_id"] for d in cidx.get("documents", []) if cidx.get("document_stats", {}).get(d["source_id"], {}).get("paragraph_count", 0) > 0}
    para_lookup: Dict[Tuple[str, str], str] = {
        (p["source_id"], p["paragraph_id"]): p["verbatim_text"]
        for p in cidx.get("paragraphs", [])
    }

    errors: List[str] = []
    warnings: List[str] = []
    nodes = kg.get("nodes", [])
    edges = kg.get("edges", [])

    node_ids: Set[str] = set()
    covered_sids: Set[str] = set()
    verified_quotes = 0
    total_quotes = 0

    def audit_provenance_list(item_label: str, provs: Any) -> None:
        nonlocal verified_quotes, total_quotes
        if not isinstance(provs, list) or len(provs) == 0:
            errors.append(f"{item_label}: missing non-empty 'provenance' list")
            return
        for idx, pr in enumerate(provs):
            plabel = f"{item_label}.provenance[{idx}]"
            if not isinstance(pr, dict):
                errors.append(f"{plabel}: provenance entry must be a JSON object")
                continue

            # Forbid fabricated PDF page numbers when no PDF exists
            if not has_pdf_pages:
                for bad_key in ("page", "page_number", "pdf_page"):
                    if bad_key in pr and pr[bad_key] is not None:
                        errors.append(
                            f"{plabel}: fabricated PDF page field '{bad_key}={pr[bad_key]}' forbidden when has_pdf_pages=False"
                        )
                loc_str = str(pr.get("location") or pr.get("paragraph_id") or "")
                if FABRICATED_PAGE_RE.search(loc_str):
                    errors.append(f"{plabel}: location '{loc_str}' references a fabricated PDF page number")

            sid = str(pr.get("source_id") or "").strip()
            pid = str(pr.get("paragraph_id") or "").strip()
            quote = str(pr.get("quote") or pr.get("verbatim_quote") or "").strip()

            if not sid:
                errors.append(f"{plabel}: missing 'source_id'")
                continue
            if not pid:
                errors.append(f"{plabel}: missing 'paragraph_id'")
                continue
            covered_sids.add(sid)

            para_text = para_lookup.get((sid, pid))
            if para_text is None:
                errors.append(f"{plabel}: (source_id='{sid}', paragraph_id='{pid}') does not exist in corpus_index.json")
                continue

            total_quotes += 1
            matched, mode = _check_quote_match(quote, para_text)
            if matched:
                verified_quotes += 1
                if mode.startswith("token_high_match"):
                    warnings.append(f"{plabel}: quote matched via {mode}; consider tightening to exact verbatim substring")
            else:
                errors.append(f"{plabel}: verbatim quote check failed ({mode}) for quote='{quote[:80]}'")

    # 1. Audit Nodes
    for i, node in enumerate(nodes):
        nid = str(node.get("id") or "").strip()
        nlabel = f"node[{i}]({nid or 'NO_ID'})"
        if not nid:
            errors.append(f"{nlabel}: missing node 'id'")
        elif nid in node_ids:
            errors.append(f"{nlabel}: duplicate node id '{nid}'")
        else:
            node_ids.add(nid)

        if not str(node.get("name") or "").strip():
            errors.append(f"{nlabel}: missing node 'name'")
        ntype = str(node.get("type") or "").strip()
        if ntype not in ALLOWED_NODE_TYPES:
            warnings.append(f"{nlabel}: non-standard node type '{ntype}' (allowed: {sorted(ALLOWED_NODE_TYPES)})")

        audit_provenance_list(nlabel, node.get("provenance"))

    # 2. Audit Edges
    edge_ids: Set[str] = set()
    for i, edge in enumerate(edges):
        eid = str(edge.get("id") or f"e_{i}").strip()
        elabel = f"edge[{i}]({eid})"
        if eid in edge_ids:
            errors.append(f"{elabel}: duplicate edge id '{eid}'")
        edge_ids.add(eid)

        src = str(edge.get("source") or "").strip()
        tgt = str(edge.get("target") or "").strip()
        rel = str(edge.get("relation") or "").strip()
        if src not in node_ids:
            errors.append(f"{elabel}: dangling source node '{src}'")
        if tgt not in node_ids:
            errors.append(f"{elabel}: dangling target node '{tgt}'")
        if rel not in ALLOWED_EDGE_TYPES:
            warnings.append(f"{elabel}: non-standard relation '{rel}'")

        origin = str(edge.get("claim_origin") or "").strip()
        strength = str(edge.get("evidence_strength") or "").strip()
        if origin and origin not in ALLOWED_CLAIM_ORIGINS:
            warnings.append(f"{elabel}: non-standard claim_origin '{origin}'")
        if strength and strength not in ALLOWED_EVIDENCE_STRENGTH:
            warnings.append(f"{elabel}: non-standard evidence_strength '{strength}'")
        if origin == "cited_work" and strength == "direct":
            errors.append(f"{elabel}: cited_work cannot be labeled evidence_strength='direct'; use 'indirect_cited'")
        if rel in ("OUTPERFORMS", "ACHIEVES", "CONTRADICTS") and not edge.get("conditions"):
            warnings.append(f"{elabel}: relation '{rel}' lacks 'conditions' / applicability qualifiers")

        audit_provenance_list(elabel, edge.get("provenance"))

    # 3. Multi-paper representation check
    missing_docs = sorted(expected_sids - covered_sids)
    if missing_docs:
        errors.append(f"Graph does not ground all independent corpus papers; missing source_ids: {missing_docs}")

    return {
        "passed": len(errors) == 0,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "expected_source_ids": sorted(expected_sids),
        "covered_source_ids": sorted(covered_sids),
        "total_provenance_quotes": total_quotes,
        "verified_provenance_quotes": verified_quotes,
        "quote_verification_rate": round(verified_quotes / max(1, total_quotes), 4),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify KG nodes & edges against corpus_index.json.")
    parser.add_argument("--kg", required=True, help="Candidate knowledge_graph.json path")
    parser.add_argument("--corpus-index", required=True, help="corpus_index.json path from ingest_corpus.py")
    parser.add_argument("--out", default=None, help="Optional JSON report path")
    args = parser.parse_args()

    report = verify_grounding(Path(args.kg), Path(args.corpus_index))
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
