#!/usr/bin/env python3
"""
plan_topology.py — Cycle-aware topological layering, feedback-loop outer-lane routing,
pure-SVG layout wireframe generator, and edge checklist/prompt builder for
plotting-g02-diagram-arrow-relayout (challenge-1233bebf).
"""

from __future__ import annotations

import argparse
import html
import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple


def _break_cycles_dfs(node_ids: List[str], edges: List[Dict[str, Any]]) -> Tuple[Set[str], List[Dict[str, Any]]]:
    """Identify feedback edges and minimal cycle-closing back-edges via DFS."""
    back_ids: Set[str] = set()
    # Explicitly declared feedback edges belong in outer feedback lanes rather than forward trunk layers
    for e in edges:
        if "feedback" in e.get("type", "").lower() or "feedback" in e.get("label", "").lower() or "反馈" in e.get("type", "") or "反馈" in e.get("label", ""):
            back_ids.add(e["id"])

    adj: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for e in edges:
        if e["id"] not in back_ids and e["source"] and e["target"]:
            adj[e["source"]].append(e)

    state: Dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done

    def dfs(u: str) -> None:
        state[u] = 1
        for e in adj.get(u, []):
            v = e["target"]
            if state.get(v, 0) == 1 or u == v:
                back_ids.add(e["id"])
            elif state.get(v, 0) == 0:
                dfs(v)
        state[u] = 2

    for nid in node_ids:
        if state.get(nid, 0) == 0:
            dfs(nid)

    forward_edges = [e for e in edges if e["id"] not in back_ids and e["source"] and e["target"]]
    return back_ids, forward_edges


def _assign_layers(node_ids: List[str], forward_edges: List[Dict[str, Any]]) -> Dict[str, int]:
    indeg = {nid: 0 for nid in node_ids}
    adj: Dict[str, List[str]] = defaultdict(list)
    for e in forward_edges:
        adj[e["source"]].append(e["target"])
        indeg[e["target"]] = indeg.get(e["target"], 0) + 1

    q = deque([nid for nid in node_ids if indeg.get(nid, 0) == 0])
    layer = {nid: 0 for nid in node_ids}
    seen = 0
    while q:
        u = q.popleft()
        seen += 1
        for v in adj.get(u, []):
            layer[v] = max(layer[v], layer[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    return layer


def build_topology_artifacts(brief: Dict[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    nodes = brief.get("nodes") or []
    edges = brief.get("edges") or []
    orient = str(brief.get("target_orientation") or "vertical")
    node_ids = [n["id"] for n in nodes]
    node_map = {n["id"]: n for n in nodes}

    back_ids, fwd_edges = _break_cycles_dfs(node_ids, edges)
    layers = _assign_layers(node_ids, fwd_edges)

    buckets: Dict[int, List[str]] = defaultdict(list)
    for nid in node_ids:
        buckets[layers.get(nid, 0)].append(nid)
    max_layer = max(buckets.keys(), default=0)
    max_width = max((len(v) for v in buckets.values()), default=1)

    is_vertical = orient != "horizontal"
    box_w, box_h = 160, 56
    gap_main, gap_cross = 68, 44
    margin = 70

    if is_vertical:
        W = max(560, margin * 2 + max_width * box_w + max(0, max_width - 1) * gap_cross + 80)
        H = max(720, margin * 2 + (max_layer + 1) * box_h + max_layer * gap_main)
    else:
        W = max(840, margin * 2 + (max_layer + 1) * box_w + max_layer * gap_main)
        H = max(520, margin * 2 + max_width * box_h + max(0, max_width - 1) * gap_cross + 80)

    pos: Dict[str, Tuple[float, float]] = {}
    for l_idx in range(max_layer + 1):
        row = buckets.get(l_idx, [])
        cnt = len(row)
        for i, nid in enumerate(row):
            if is_vertical:
                row_w = cnt * box_w + max(0, cnt - 1) * gap_cross
                sx = (W - 60 - row_w) / 2.0 + i * (box_w + gap_cross)
                sy = margin + l_idx * (box_h + gap_main)
            else:
                col_h = cnt * box_h + max(0, cnt - 1) * gap_cross
                sx = margin + l_idx * (box_w + gap_main)
                sy = (H - 60 - col_h) / 2.0 + i * (box_h + gap_cross)
            pos[nid] = (sx, sy)

    # Render clean SVG wireframe
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
        '  <defs>',
        '    <marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#1e293b"/></marker>',
        '    <marker id="tbar" markerWidth="8" markerHeight="12" refX="4" refY="6" orient="auto"><line x1="4" y1="0" x2="4" y2="12" stroke="#b91c1c" stroke-width="2.5"/></marker>',
        '  </defs>',
    ]
    for nid in node_ids:
        x, y = pos[nid]
        lbl = html.escape(node_map[nid]["label"])
        svg.append(f'  <rect x="{x:.1f}" y="{y:.1f}" width="{box_w}" height="{box_h}" rx="8" fill="#f1f5f9" stroke="#334155" stroke-width="1.5"/>')
        svg.append(f'  <text x="{x + box_w/2:.1f}" y="{y + box_h/2 + 4:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#0f172a">{lbl}</text>')

    checklist_edges: List[Dict[str, Any]] = []
    lane_idx = 0
    for e in edges:
        s, t = e["source"], e["target"]
        is_back = e["id"] in back_ids
        is_inhib = "inhib" in e["type"].lower() or "-|" in e["type"] or "抑制" in e["type"]
        marker = 'url(#tbar)' if is_inhib else 'url(#arrow)'
        stroke = "#b91c1c" if is_inhib else ("#2563eb" if is_back else "#1e293b")
        dash = ' stroke-dasharray="6,4"' if (is_back or "dash" in e["style"].lower()) else ""
        if s in pos and t in pos:
            sx, sy = pos[s]
            tx, ty = pos[t]
            if is_back:
                lane_idx += 1
                if is_vertical:
                    rx = W - 32 - lane_idx * 18
                    path_d = f"M {sx + box_w:.1f},{sy + box_h/2:.1f} L {rx:.1f},{sy + box_h/2:.1f} L {rx:.1f},{ty + box_h/2:.1f} L {tx + box_w:.1f},{ty + box_h/2:.1f}"
                else:
                    ry = H - 32 - lane_idx * 18
                    path_d = f"M {sx + box_w/2:.1f},{sy + box_h:.1f} L {sx + box_w/2:.1f},{ry:.1f} L {tx + box_w/2:.1f},{ry:.1f} L {tx + box_w/2:.1f},{ty + box_h:.1f}"
                svg.append(f'  <path d="{path_d}" fill="none" stroke="{stroke}" stroke-width="1.8"{dash} marker-end="{marker}"/>')
            else:
                x1 = sx + box_w / 2 if is_vertical else sx + box_w
                y1 = sy + box_h if is_vertical else sy + box_h / 2
                x2 = tx + box_w / 2 if is_vertical else tx
                y2 = ty if is_vertical else ty + box_h / 2
                svg.append(f'  <line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" stroke-width="1.8"{dash} marker-end="{marker}"/>')

        checklist_edges.append(
            {
                "id": e["id"],
                "from": s,
                "to": t,
                "arrow_type": e["type"],
                "style": e["style"],
                "label": e["label"],
                "routing_lane": "outer_feedback_lane" if is_back else "primary_forward_flow",
                "from_layer": layers.get(s, 0),
                "to_layer": layers.get(t, 0),
                "is_correction": e["is_correction"],
                "fix_note": e["fix_note"],
            }
        )
    svg.append("</svg>")

    checklist = {
        "case_id": brief.get("case_id") or "",
        "target_orientation": orient,
        "recommended_canvas_size": [W, H],
        "node_count": len(nodes),
        "edge_count": len(checklist_edges),
        "layer_assignments": {str(k): v for k, v in sorted(buckets.items())},
        "edges": checklist_edges,
    }

    prompt_lines = [
        "Redraw / edit the scientific diagram matching ALL exact node names, corrected edge directions, arrowhead types, and target layout orientation.",
        "",
        f"[TARGET_ORIENTATION]\n- Layout flow: {'VERTICAL TOP-TO-BOTTOM (portrait, width < height)' if is_vertical else 'HORIZONTAL LEFT-TO-RIGHT (landscape, width > height)'}",
        f"- Preserve ALL {len(nodes)} nodes and ALL {len(checklist_edges)} edges; ZERO node or label deletions.",
        "",
        "[LAYER_ORDER]",
    ]
    for l_idx, row in sorted(buckets.items()):
        prompt_lines.append(f"- Layer {l_idx}: {', '.join(node_map[n]['label'] for n in row)}")

    prompt_lines.extend(["", "[EXACT_EDGES_AND_ARROW_DIRECTIONS]"])
    for ce in checklist_edges:
        sym = "-|" if "inhib" in ce["arrow_type"].lower() else ("<->" if "bi" in ce["arrow_type"].lower() else "-->")
        note = f" [FIX: {ce['fix_note']}]" if ce["fix_note"] else ""
        lbl = f" (label: {ce['label']})" if ce["label"] else ""
        prompt_lines.append(
            f"- {ce['id']}: {ce['from']} {sym} {ce['to']} | type={ce['arrow_type']} style={ce['style']} lane={ce['routing_lane']}{lbl}{note}"
        )

    prompt_lines.extend(
        [
            "",
            "[ROUTING_AND_LEGIBILITY_GUARDS]",
            "- Point EVERY arrowhead tip precisely into its listed target node border.",
            "- Route dashed/feedback back-edges cleanly along the outer right/bottom margin so they never cross through boxes or labels.",
            "- Place edge annotations beside lines with clear padding; zero clipped or overlapping text.",
        ]
    )
    return "\n".join(svg) + "\n", checklist, "\n".join(prompt_lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build G02 topological wireframe, edge checklist, and locked prompt.")
    parser.add_argument("--brief", default="/app/work/case_brief.json")
    parser.add_argument("--wireframe-out", default="/app/work/layout_wireframe.svg")
    parser.add_argument("--checklist-out", default="/app/work/edge_checklist.json")
    parser.add_argument("--prompt-out", default="/app/work/diagram_prompt.txt")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8", errors="replace"))
    svg_txt, checklist, prompt_txt = build_topology_artifacts(brief)

    for path_str, content in (
        (args.wireframe_out, svg_txt),
        (args.checklist_out, json.dumps(checklist, ensure_ascii=False, indent=2) + "\n"),
        (args.prompt_out, prompt_txt),
    ):
        p = Path(path_str)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    print(f"Planned G02 topology: layers={len(checklist['layer_assignments'])} edges={checklist['edge_count']} orient={checklist['target_orientation']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
