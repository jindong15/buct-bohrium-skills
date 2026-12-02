#!/usr/bin/env python3
"""
mindmap_toolkit.py — Source structure inspector, mind-map tree & cross-link
validator, multi-format compiler (Markmap Markdown, Mermaid, OPML XML, SVG
visual preview), and Harbor output_contract auditor for Writing 19.

100% Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


VALID_EPISTEMIC = {"fact", "summary", "inference"}
VALID_RELATIONS = {"supports", "contradicts", "depends_on", "causes", "contrasts", "cites", "temporal_next", "relates_to"}


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
        if isinstance(oc.get("fields"), list):
            for it in oc["fields"]:
                if isinstance(it, str):
                    keys.add(it)
                elif isinstance(it, dict) and isinstance(it.get("name"), str):
                    keys.add(it["name"])
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return keys


def run_inspect(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
    contract_keys = sorted(_extract_contract_keys(case_data))

    headings: List[str] = []
    source_files: List[str] = []
    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        source_files.append(rel)
        if p.suffix.lower() in (".md", ".txt"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            headings.extend(re.findall(r"(?m)^#{1,4}\s+(.+)$", txt)[:30])

    lines = [
        "# Mind Map Source Inspection Digest",
        f"- **Case ID**: `{case_data.get('case_id') or case_data.get('id')}` | **Files ({len(source_files)})**: `{source_files}`",
        f"- **Required `output_contract` keys**: `{contract_keys}`",
    ]
    if headings:
        lines.append("\n## Detected Source Headings")
        for h in headings[:25]:
            lines.append(f"- {h}")
    (out_dir / "mindmap_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"files": len(source_files), "headings": len(headings), "digest_path": str(out_dir / "mindmap_digest.md")}


def _compile_markdown(root_id: str, children: Dict[str, List[Dict[str, Any]]], by_id: Dict[str, Dict[str, Any]]) -> str:
    out: List[str] = []

    def walk(nid: str, depth: int) -> None:
        node = by_id[nid]
        tag = f" `[{node.get('epistemic_type', 'summary')} | {node.get('source_anchor', '-')}]`" if depth > 0 else ""
        if depth == 0:
            out.append(f"# {node['label']}")
        elif depth == 1:
            out.append(f"\n## {node['label']}{tag}")
        else:
            out.append(f"{'  ' * (depth - 2)}- {node['label']}{tag}")
        for ch in children.get(nid, []):
            walk(ch["id"], depth + 1)

    walk(root_id, 0)
    return "\n".join(out) + "\n"


def _compile_mermaid(root_id: str, children: Dict[str, List[Dict[str, Any]]], by_id: Dict[str, Dict[str, Any]], cross_links: List[Dict[str, Any]]) -> str:
    def clean(s: str) -> str:
        return s.replace('"', "'").replace("\n", " ")[:70]

    lines = ["flowchart LR"]
    for nid, node in by_id.items():
        safe_id = re.sub(r"[^A-Za-z0-9_]", "_", nid)
        lines.append(f'  {safe_id}["{clean(node["label"])}"]')
    for pid, chs in children.items():
        sp = re.sub(r"[^A-Za-z0-9_]", "_", pid)
        for ch in chs:
            sc = re.sub(r"[^A-Za-z0-9_]", "_", ch["id"])
            lines.append(f"  {sp} --> {sc}")
    for cl in cross_links:
        sf = re.sub(r"[^A-Za-z0-9_]", "_", cl["from_id"])
        st = re.sub(r"[^A-Za-z0-9_]", "_", cl["to_id"])
        rel = clean(cl.get("relation", "relates_to"))
        lines.append(f'  {sf} -. "{rel}" .-> {st}')
    return "\n".join(lines) + "\n"


def _compile_opml(title: str, root_id: str, children: Dict[str, List[Dict[str, Any]]], by_id: Dict[str, Dict[str, Any]]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<opml version="2.0">',
        f"  <head><title>{html.escape(title)}</title></head>",
        "  <body>",
    ]

    def walk(nid: str, indent: int) -> None:
        node = by_id[nid]
        sp = " " * indent
        attrs = f'text="{html.escape(node["label"])}"'
        note = node.get("source_anchor") or node.get("note") or ""
        if note:
            attrs += f' _note="{html.escape(str(note))}"'
        chs = children.get(nid, [])
        if not chs:
            lines.append(f"{sp}<outline {attrs} />")
        else:
            lines.append(f"{sp}<outline {attrs}>")
            for ch in chs:
                walk(ch["id"], indent + 2)
            lines.append(f"{sp}</outline>")

    walk(root_id, 4)
    lines.extend(["  </body>", "</opml>"])
    return "\n".join(lines) + "\n"


def _compile_svg(root_id: str, children: Dict[str, List[Dict[str, Any]]], by_id: Dict[str, Dict[str, Any]]) -> str:
    """Render a clean left-to-right tree SVG preview using pure stdlib."""
    coords: Dict[str, Tuple[int, int]] = {}
    y_cursor = [40]

    def layout(nid: str, depth: int) -> int:
        chs = children.get(nid, [])
        x = 30 + depth * 250
        if not chs:
            y = y_cursor[0]
            y_cursor[0] += 46
        else:
            ys = [layout(ch["id"], depth + 1) for ch in chs]
            y = int(sum(ys) / len(ys))
        coords[nid] = (x, y)
        return y

    layout(root_id, 0)
    max_x = max((x for x, _ in coords.values()), default=400) + 260
    max_y = max(y_cursor[0] + 30, 180)
    palette = ["#1d4ed8", "#0f766e", "#7c3aed", "#b45309", "#334155"]

    svg: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{max_x}" height="{max_y}" viewBox="0 0 {max_x} {max_y}">',
        '<rect width="100%" height="100%" fill="#f8fafc"/>',
    ]
    # Draw edges first
    for pid, chs in children.items():
        if pid not in coords:
            continue
        x1, y1 = coords[pid]
        for ch in chs:
            if ch["id"] not in coords:
                continue
            x2, y2 = coords[ch["id"]]
            mx = (x1 + 210 + x2) // 2
            svg.append(f'<path d="M {x1 + 210} {y1} C {mx} {y1}, {mx} {y2}, {x2} {y2}" fill="none" stroke="#94a3b8" stroke-width="1.8"/>')
    # Draw nodes
    for nid, (x, y) in coords.items():
        node = by_id[nid]
        depth = max(0, (x - 30) // 250)
        color = palette[min(depth, len(palette) - 1)]
        lbl = html.escape(node["label"][:32] + ("…" if len(node["label"]) > 32 else ""))
        svg.append(f'<rect x="{x}" y="{y - 16}" width="210" height="32" rx="7" fill="#ffffff" stroke="{color}" stroke-width="2"/>')
        svg.append(f'<text x="{x + 10}" y="{y + 4}" font-family="sans-serif" font-size="12" fill="#0f172a">{lbl}</text>')
    svg.append("</svg>")
    return "\n".join(svg) + "\n"


def run_compile_and_verify(
    mindmap_path: Path,
    export_dir: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    out_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    mm = json.loads(mindmap_path.read_text(encoding="utf-8"))
    nodes = mm.get("nodes") or []
    cross_links = mm.get("cross_links") or []

    by_id: Dict[str, Dict[str, Any]] = {}
    children: Dict[str, List[Dict[str, Any]]] = {}
    roots: List[str] = []

    for n in nodes:
        nid = str(n.get("id") or "").strip()
        lbl = str(n.get("label") or "").strip()
        if not nid or not lbl:
            errors.append(f"Node missing 'id' or 'label': {n}")
            continue
        if nid in by_id:
            errors.append(f"Duplicate node id: '{nid}'")
            continue
        by_id[nid] = n

    for nid, n in by_id.items():
        pid = n.get("parent_id")
        if pid is None or pid == "":
            roots.append(nid)
        elif str(pid) not in by_id:
            errors.append(f"Node '{nid}' references nonexistent parent_id '{pid}'.")
        else:
            children.setdefault(str(pid), []).append(n)
            et = str(n.get("epistemic_type") or "").lower()
            if et not in VALID_EPISTEMIC:
                errors.append(f"Node '{nid}' has invalid or missing epistemic_type '{et}' (expected fact|summary|inference).")
            if not str(n.get("source_anchor") or "").strip():
                errors.append(f"Node '{nid}' missing 'source_anchor' for traceability.")

    if len(roots) != 1:
        errors.append(f"Mind map must have exactly 1 root node (parent_id: null); found {len(roots)}: {roots}")

    # Check reachability & max depth (catches detached cycles)
    max_depth = 0
    visited: Set[str] = set()
    if len(roots) == 1:
        def _dfs(u: str, d: int) -> None:
            nonlocal max_depth
            if u in visited:
                errors.append(f"Cycle detected involving node '{u}'.")
                return
            visited.add(u)
            max_depth = max(max_depth, d)
            for ch in children.get(u, []):
                _dfs(ch["id"], d + 1)
        _dfs(roots[0], 0)
        unreachable = sorted(set(by_id.keys()) - visited)
        if unreachable:
            errors.append(f"Detached/cyclic node(s) unreachable from root: {unreachable}")
        if max_depth > 5:
            warnings.append(f"Tree depth is {max_depth} (>5); consider balancing hierarchy for readability.")

    # Validate cross-links
    for i, cl in enumerate(cross_links, start=1):
        f_id, t_id, rel = str(cl.get("from_id") or ""), str(cl.get("to_id") or ""), str(cl.get("relation") or "").lower()
        if f_id not in by_id or t_id not in by_id:
            errors.append(f"[cross_link#{i}] Dangling node reference: {f_id} -> {t_id}")
        if rel not in VALID_RELATIONS:
            errors.append(f"[cross_link#{i}] Invalid relation '{rel}'; expected one of {sorted(VALID_RELATIONS)}")

    exported_files: List[str] = []
    if len(roots) == 1 and not errors:
        export_dir.mkdir(parents=True, exist_ok=True)
        title = str(mm.get("title") or by_id[roots[0]]["label"])
        (export_dir / "mindmap.md").write_text(_compile_markdown(roots[0], children, by_id), encoding="utf-8")
        (export_dir / "mindmap.mmd").write_text(_compile_mermaid(roots[0], children, by_id, cross_links), encoding="utf-8")
        (export_dir / "mindmap.opml").write_text(_compile_opml(title, roots[0], children, by_id), encoding="utf-8")
        (export_dir / "mindmap_preview.svg").write_text(_compile_svg(roots[0], children, by_id), encoding="utf-8")
        exported_files = ["mindmap.md", "mindmap.mmd", "mindmap.opml", "mindmap_preview.svg"]

    # Harbor output_contract verification
    contract_keys: Set[str] = set()
    if result_path:
        if not result_path.is_file():
            errors.append(f"result.json not found at {result_path}")
        else:
            res = json.loads(result_path.read_text(encoding="utf-8"))
            case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
            exp_cid = case_data.get("case_id") or case_data.get("id")
            if not res.get("case_id"):
                errors.append("result.json missing 'case_id'")
            elif exp_cid and str(res["case_id"]) != str(exp_cid):
                errors.append(f"case_id mismatch: got '{res['case_id']}', expected '{exp_cid}'")
            contract_keys = _extract_contract_keys(case_data)
            missing_c = sorted(k for k in contract_keys if k not in res)
            if missing_c:
                errors.append(f"result.json missing output_contract fields: {missing_c}")
            for req in ("status", "sources", "uncertainty"):
                if req not in res:
                    errors.append(f"result.json missing required Harbor field '{req}'")

    rep = {
        "passed": len(errors) == 0,
        "node_count": len(by_id),
        "cross_link_count": len(cross_links),
        "max_depth": max_depth,
        "exported_files": exported_files,
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Scientific mind-map validator & multi-format compiler (Writing 19).")
    parser.add_argument("--mode", required=True, choices=["inspect", "compile-and-verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--mindmap", default=None)
    parser.add_argument("--export-dir", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    if args.mode == "inspect":
        print(json.dumps(run_inspect(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
        return 0
    rep = run_compile_and_verify(
        Path(args.mindmap), Path(args.export_dir),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out) if args.out else None,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
