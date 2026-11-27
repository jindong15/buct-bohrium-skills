#!/usr/bin/env python3
"""
kg_export_and_validate.py — Multi-format exporter (GraphML, Mermaid, Markdown,
optional PNG preview) and Harbor output_contract & grounding validator for
Reading 15 (Literature Knowledge Graph Construction).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from kg_schema import FABRICATED_PAGE_RE
from kg_verify_grounding import verify_grounding


def export_graphml(kg: Dict[str, Any], out_path: Path) -> None:
    """Export knowledge graph to standard GraphML XML using pure stdlib."""
    ns = "http://graphml.graphdrawing.org/xmlns"
    ET.register_namespace("", ns)
    root = ET.Element(f"{{{ns}}}graphml")

    keys = [
        ("d_name", "node", "name", "string"),
        ("d_type", "node", "type", "string"),
        ("d_sources", "node", "source_ids", "string"),
        ("d_aliases", "node", "aliases", "string"),
        ("d_rel", "edge", "relation", "string"),
        ("d_origin", "edge", "claim_origin", "string"),
        ("d_strength", "edge", "evidence_strength", "string"),
        ("d_cond", "edge", "conditions", "string"),
        ("d_esrc", "edge", "source_ids", "string"),
    ]
    for kid, kfor, kname, ktype in keys:
        ET.SubElement(root, f"{{{ns}}}key", id=kid, **{"for": kfor, "attr.name": kname, "attr.type": ktype})

    graph = ET.SubElement(root, f"{{{ns}}}graph", id="literature_kg", edgedefault="directed")

    for n in kg.get("nodes", []):
        nel = ET.SubElement(graph, f"{{{ns}}}node", id=str(n["id"]))
        for kid, val in [
            ("d_name", str(n.get("name", ""))),
            ("d_type", str(n.get("type", ""))),
            ("d_sources", ",".join(n.get("source_ids") or [])),
            ("d_aliases", "; ".join(n.get("aliases") or [])),
        ]:
            d = ET.SubElement(nel, f"{{{ns}}}data", key=kid)
            d.text = val

    for e in kg.get("edges", []):
        eel = ET.SubElement(graph, f"{{{ns}}}edge", id=str(e["id"]), source=str(e["source"]), target=str(e["target"]))
        for kid, val in [
            ("d_rel", str(e.get("relation", ""))),
            ("d_origin", str(e.get("claim_origin", ""))),
            ("d_strength", str(e.get("evidence_strength", ""))),
            ("d_cond", str(e.get("conditions") or "")),
            ("d_esrc", ",".join(e.get("source_ids") or [])),
        ]:
            d = ET.SubElement(eel, f"{{{ns}}}data", key=kid)
            d.text = val

    tree = ET.ElementTree(root)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(out_path), encoding="utf-8", xml_declaration=True)


def _safe_mmd_id(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", raw)


def export_mermaid(kg: Dict[str, Any], out_path: Path, max_nodes: int = 45) -> None:
    """Export a clean Mermaid diagram grouped into Shared vs per-paper subgraphs."""
    nodes = kg.get("nodes", [])[:max_nodes]
    kept = {n["id"] for n in nodes}

    shared = [n for n in nodes if len(n.get("source_ids") or []) >= 2]
    by_paper: Dict[str, List[Dict[str, Any]]] = {}
    for n in nodes:
        sids = n.get("source_ids") or ["unknown"]
        if len(sids) < 2:
            by_paper.setdefault(sids[0], []).append(n)

    lines = ["```mermaid", "flowchart LR"]
    if shared:
        lines.append('  subgraph Shared_Aligned["Cross-Paper Aligned Concepts"]')
        for n in shared:
            label = f"{n['name']} ({n['type']})".replace('"', "'")
            lines.append(f'    {_safe_mmd_id(n["id"])}["{label}"]')
        lines.append("  end")

    for sid, pnodes in sorted(by_paper.items()):
        sg_id = _safe_mmd_id(f"paper_{sid}")
        lines.append(f'  subgraph {sg_id}["Paper: {sid}"]')
        for n in pnodes:
            label = f"{n['name']} ({n['type']})".replace('"', "'")
            lines.append(f'    {_safe_mmd_id(n["id"])}["{label}"]')
        lines.append("  end")

    for e in kg.get("edges", []):
        if e["source"] in kept and e["target"] in kept:
            rel = str(e.get("relation", "")).replace('"', "'")
            lines.append(f'  {_safe_mmd_id(e["source"])} -->|"{rel}"| {_safe_mmd_id(e["target"])}')

    lines.append("```")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_preview_png(kg: Dict[str, Any], out_path: Path) -> bool:
    """Render a clean static PNG preview if matplotlib is available; skip gracefully otherwise."""
    if importlib.util.find_spec("matplotlib") is None:
        return False
    try:
        import matplotlib  # type: ignore
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore

        nodes = kg.get("nodes", [])[:36]
        if not nodes:
            return False
        kept = {n["id"] for n in nodes}
        edges = [e for e in kg.get("edges", []) if e["source"] in kept and e["target"] in kept]

        # Deterministic circular layout grouped by source_ids
        ordered = sorted(nodes, key=lambda n: (len(n.get("source_ids") or []) < 2, ",".join(n.get("source_ids") or []), n["type"], n["id"]))
        pos: Dict[str, tuple] = {}
        count = len(ordered)
        for i, n in enumerate(ordered):
            ang = 2.0 * math.pi * i / max(1, count)
            r = 1.0 if len(n.get("source_ids") or []) < 2 else 0.45
            pos[n["id"]] = (r * math.cos(ang), r * math.sin(ang))

        fig, ax = plt.subplots(figsize=(11, 8), dpi=160)
        ax.set_axis_off()
        for e in edges:
            x0, y0 = pos[e["source"]]
            x1, y1 = pos[e["target"]]
            ax.annotate(
                "",
                xy=(x1, y1),
                xytext=(x0, y0),
                arrowprops=dict(arrowstyle="->", color="#6b7280", lw=1.0, alpha=0.75, shrinkA=14, shrinkB=14),
            )
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            ax.text(mx, my, e["relation"], fontsize=6.5, color="#374151", ha="center", va="center")

        palette = {"shared": "#2563eb", "p1": "#059669", "p2": "#d97706"}
        all_sids = sorted({s for n in ordered for s in (n.get("source_ids") or [])})
        for n in ordered:
            x, y = pos[n["id"]]
            sids = n.get("source_ids") or []
            if len(sids) >= 2:
                col = palette["shared"]
            elif all_sids and sids and sids[0] == all_sids[0]:
                col = palette["p1"]
            else:
                col = palette["p2"]
            ax.scatter([x], [y], s=420, color=col, edgecolors="white", linewidths=1.5, zorder=3)
            short_lbl = (n["name"][:24] + "...") if len(n["name"]) > 24 else n["name"]
            ax.text(x, y - 0.11, f"{short_lbl}\n[{n['type']}]", fontsize=7.5, ha="center", va="top", zorder=4)

        ax.set_title("Literature Knowledge Graph Preview (Blue=Shared, Green=Paper1, Amber=Paper2)", fontsize=11)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.tight_layout()
        fig.savefig(str(out_path))
        plt.close(fig)
        return True
    except Exception:
        return False


def export_markdown_report(kg: Dict[str, Any], queries: Optional[Dict[str, Any]], out_path: Path) -> None:
    lines = [
        "# Literature Knowledge Graph Audit Report",
        "",
        f"- **Nodes**: {len(kg.get('nodes', []))}",
        f"- **Edges**: {len(kg.get('edges', []))}",
        f"- **Verified Cross-Paper Merges**: {len(kg.get('merge_decisions', []))}",
        f"- **Non-Merge Conflicts Preserved**: {len(kg.get('non_merge_conflicts', []))}",
        f"- **Uncertain Alignments Flagged**: {len(kg.get('uncertain_alignments', []))}",
        "",
        "## 1. Merge Decisions (Evidence-Backed)",
    ]
    if kg.get("merge_decisions"):
        lines.append("| Canonical ID | Name | Merged Surface | Sources | Rationale |")
        lines.append("| --- | --- | --- | --- | --- |")
        for m in kg["merge_decisions"]:
            lines.append(
                f"| `{m.get('canonical_id')}` | {m.get('canonical_name')} | {m.get('merged_surface_name')} | "
                f"{', '.join(m.get('sources_combined') or [])} | {m.get('rationale')} |"
            )
    else:
        lines.append("- None (no cross-paper pairs met strict merge criteria).")

    lines.extend(["", "## 2. Non-Merge Conflicts (Explicitly Kept Separate)"])
    if kg.get("non_merge_conflicts"):
        lines.append("| Node A | Node B | Conflict Type | Reason |")
        lines.append("| --- | --- | --- | --- |")
        for c in kg["non_merge_conflicts"]:
            na = c.get("node_a", {})
            nb = c.get("node_b", {})
            lines.append(
                f"| `{na.get('id')}` ({na.get('name')}) | `{nb.get('id')}` ({nb.get('name')}) | "
                f"`{c.get('conflict_type')}` | {c.get('reason')} |"
            )
    else:
        lines.append("- None triggered.")

    if queries and queries.get("queries"):
        lines.extend(["", "## 3. Executed Graph Queries"])
        for q in queries["queries"]:
            lines.append(f"### {q['query_id']} (`{q['status']}`)")
            lines.append(f"- **Question**: {q['question']}")
            lines.append(f"- **Answer**: {q['answer_summary']}")
            lines.append(f"- **Subgraph**: {q['subgraph']['node_count']} nodes, {q['subgraph']['edge_count']} edges")
            if q.get("indeterminable_relations"):
                lines.append(f"- **Indeterminable / Boundaries**: {json.dumps(q['indeterminable_relations'], ensure_ascii=False)}")
            lines.append("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for list_key in ("required_fields", "required"):
            if isinstance(oc.get(list_key), list):
                keys.update(k for k in oc[list_key] if isinstance(k, str))
        if isinstance(oc.get("properties"), dict):
            keys.update(oc["properties"].keys())
        if isinstance(oc.get("fields"), dict):
            keys.update(oc["fields"].keys())
        elif isinstance(oc.get("fields"), list):
            for it in oc["fields"]:
                if isinstance(it, str):
                    keys.add(it)
                elif isinstance(it, dict) and isinstance(it.get("name"), str):
                    keys.add(it["name"])
        meta_keys = {"required_fields", "properties", "required", "fields", "type", "description", "schema", "format", "artifacts"}
        direct = [k for k in oc.keys() if k not in meta_keys]
        if direct and not keys:
            keys.update(direct)
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return keys


def _scan_fabricated_pages(obj: Any, path: str, errors: List[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("page", "page_number", "pdf_page") and v is not None:
                errors.append(f"Fabricated PDF page field '{path}.{k}={v}' present when corpus has no PDF pages")
            else:
                _scan_fabricated_pages(v, f"{path}.{k}", errors)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _scan_fabricated_pages(item, f"{path}[{i}]", errors)
    elif isinstance(obj, str):
        # Ignore explanatory boundary statements that explicitly say "no PDF pages" / "not page 1"
        if FABRICATED_PAGE_RE.search(obj) and "no pdf" not in obj.lower() and "not " not in obj.lower() and "do not" not in obj.lower() and "无pdf" not in obj.lower() and "不得" not in obj:
            if "paragraph_id" in path or "location" in path or "provenance" in path:
                errors.append(f"Suspicious fabricated page citation at {path}: '{obj[:100]}'")


def validate_submission(
    result_path: Path,
    case_path: Optional[Path],
    kg_path: Path,
    corpus_index_path: Path,
    queries_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not result_path.is_file():
        return {"passed": False, "errors": [f"result.json not found at {result_path}"], "warnings": []}

    result = json.loads(result_path.read_text(encoding="utf-8"))
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
    cidx = json.loads(corpus_index_path.read_text(encoding="utf-8"))

    # 1. case_id & output_contract
    expected_cid = case_data.get("case_id") or case_data.get("id")
    if not result.get("case_id"):
        errors.append("Missing required top-level 'case_id' in result.json")
    elif expected_cid and str(result["case_id"]) != str(expected_cid):
        errors.append(f"case_id mismatch: got '{result['case_id']}', expected '{expected_cid}'")

    contract_keys = _extract_contract_keys(case_data)
    missing_contract = sorted(k for k in contract_keys if k not in result)
    if missing_contract:
        errors.append(f"Missing output_contract fields in result.json: {missing_contract}")

    for req in ("status", "sources", "uncertainty"):
        if req not in result:
            errors.append(f"Missing Harbor required field '{req}' in result.json")
    if "change_records" not in result and "change_log" not in result:
        warnings.append("Recommended field 'change_records' missing in result.json")

    # 2. Grounding audit on knowledge_graph.json
    grounding = verify_grounding(kg_path, corpus_index_path)
    if not grounding["passed"]:
        errors.extend([f"[grounding] {e}" for e in grounding["errors"]])
    warnings.extend([f"[grounding] {w}" for w in grounding["warnings"]])

    # 3. Query execution gate (>= 3 real executed queries)
    if queries_path and queries_path.is_file():
        qdata = json.loads(queries_path.read_text(encoding="utf-8"))
        qlist = qdata.get("queries") or []
        if len(qlist) < 3:
            errors.append(f"At least 3 executed queries required, found {len(qlist)}")
    else:
        qlist = result.get("queries") or result.get("query_results") or []
        if not isinstance(qlist, list) or len(qlist) < 3:
            errors.append("At least 3 executed queries with subgraphs & evidence are required")

    # 4. No fabricated PDF pages when has_pdf_pages is False
    if not cidx.get("input_boundaries", {}).get("has_pdf_pages", False):
        _scan_fabricated_pages(result, "$", errors)

    return {
        "passed": len(errors) == 0,
        "result_path": str(result_path),
        "case_id": result.get("case_id"),
        "checked_contract_keys": sorted(contract_keys),
        "grounding_quote_rate": grounding["quote_verification_rate"],
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export multi-format KG files and validate Harbor result.json.")
    parser.add_argument("--kg", required=True, help="Aligned knowledge_graph.json path")
    parser.add_argument("--corpus-index", required=True, help="corpus_index.json path")
    parser.add_argument("--queries", default=None, help="query_results.json path")
    parser.add_argument("--export-dir", required=True, help="Directory for GraphML/Mermaid/Markdown/PNG exports")
    parser.add_argument("--result", default=None, help="Optional /app/output/result.json to validate")
    parser.add_argument("--case", default=None, help="Optional /input/case.json for contract check")
    parser.add_argument("--report-out", default=None, help="Optional validation_report.json path")
    args = parser.parse_args()

    kg_path = Path(args.kg)
    kg = json.loads(kg_path.read_text(encoding="utf-8"))
    queries = json.loads(Path(args.queries).read_text(encoding="utf-8")) if (args.queries and Path(args.queries).is_file()) else None
    export_dir = Path(args.export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)

    export_graphml(kg, export_dir / "knowledge_graph.graphml")
    export_mermaid(kg, export_dir / "knowledge_graph.mmd")
    export_markdown_report(kg, queries, export_dir / "kg_report.md")
    png_ok = export_preview_png(kg, export_dir / "kg_preview.png")

    summary: Dict[str, Any] = {
        "exports": {
            "graphml": str(export_dir / "knowledge_graph.graphml"),
            "mermaid": str(export_dir / "knowledge_graph.mmd"),
            "markdown_report": str(export_dir / "kg_report.md"),
            "preview_png_generated": png_ok,
        }
    }

    rc = 0
    if args.result:
        val = validate_submission(
            result_path=Path(args.result),
            case_path=Path(args.case) if args.case else None,
            kg_path=kg_path,
            corpus_index_path=Path(args.corpus_index),
            queries_path=Path(args.queries) if args.queries else None,
        )
        summary["validation"] = val
        if args.report_out:
            Path(args.report_out).write_text(json.dumps(val, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if not val["passed"]:
            rc = 1

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
