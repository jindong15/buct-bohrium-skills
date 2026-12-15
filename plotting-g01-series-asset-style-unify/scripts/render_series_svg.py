#!/usr/bin/env python3
"""
render_series_svg.py — Deterministic modular SVG (<defs> icon/marker reuse) +
optional PNG preview renderer for plotting-g01-series-asset-style-unify (v2).

Ensures 100% identical palette, font family, stroke weights, corner radii,
arrowheads, and canonical object icons across ALL existing, replaced, and
newly added figures in a scientific series.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Tuple


ICON_SHAPES: Dict[str, str] = {
    "circle": '<circle cx="0" cy="0" r="14" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "hexagon": '<polygon points="-14,0 -7,-12 7,-12 14,0 7,12 -7,12" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "diamond": '<polygon points="0,-14 14,0 0,14 -14,0" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "pill": '<rect x="-18" y="-10" width="36" height="20" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "flask": '<path d="M-5,-14 L5,-14 L5,-5 L13,12 L-13,12 L-5,-5 Z" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "box": '<rect x="-15" y="-11" width="30" height="22" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
}


def _svg_to_png(svg_path: Path, png_path: Path) -> str:
    if importlib.util.find_spec("cairosvg") is not None:
        try:
            import cairosvg  # type: ignore

            cairosvg.svg2png(url=str(svg_path), write_to=str(png_path))
            return "cairosvg"
        except Exception:
            pass
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        proc = subprocess.run([rsvg, "-o", str(png_path), str(svg_path)], capture_output=True, timeout=60)
        if proc.returncode == 0 and png_path.is_file():
            return "rsvg-convert"
    ink = shutil.which("inkscape")
    if ink:
        proc = subprocess.run([ink, str(svg_path), "--export-type=png", f"--export-filename={png_path}"], capture_output=True, timeout=60)
        if proc.returncode == 0 and png_path.is_file():
            return "inkscape"
    return "skipped_no_svg_rasterizer"


def render_figure_svg(fig: Dict[str, Any], style_cfg: Dict[str, Any], out_svg: Path) -> Tuple[int, int]:
    pal = style_cfg.get("palette") or {}
    typo = style_cfg.get("typography") or {}
    geom = style_cfg.get("strokes_and_geometry") or {}

    bg = pal.get("background", "#FFFFFF")
    primary = pal.get("primary", "#1D4ED8")
    secondary = pal.get("secondary", "#0F766E")
    accent = pal.get("accent", "#D97706")
    stroke = pal.get("neutral_stroke", "#1E293B")
    panel_fill = pal.get("panel_fill", "#F8FAFC")

    font = typo.get("font_family", "Arial, Helvetica, Noto Sans CJK SC, sans-serif")
    title_pt = typo.get("title_pt", 14)
    label_pt = typo.get("node_label_pt", 11)
    sw_node = geom.get("node_stroke_width_px", 1.6)
    sw_arrow = geom.get("arrow_stroke_width_px", 1.8)
    rx = geom.get("node_corner_radius_px", 8)

    orient = str(fig.get("orientation") or "landscape").lower()
    W, H = (960, 540) if orient != "portrait" else (600, 900)
    nodes: List[Dict[str, Any]] = fig.get("nodes") or []
    edges: List[Dict[str, Any]] = fig.get("edges") or []
    n_nodes = max(1, len(nodes))

    # Build reusable <defs> arrow marker + canonical icon symbols
    defs = [
        "  <defs>",
        f'    <marker id="series-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        f'      <path d="M 0 1 L 10 5 L 0 9 z" fill="{stroke}"/>',
        "    </marker>",
    ]
    role_colors = {"primary": primary, "secondary": secondary, "accent": accent}
    for sname, tmpl in ICON_SHAPES.items():
        for rname, rcol in role_colors.items():
            defs.append(f'    <g id="icon-{sname}-{rname}">{tmpl.format(fill=rcol, stroke=stroke, sw=sw_node)}</g>')
    defs.append("  </defs>")

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        *defs,
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="{bg}"/>',
        f'  <text x="{W/2:.1f}" y="38" text-anchor="middle" font-family="{html.escape(font)}" font-size="{title_pt}" font-weight="bold" fill="{stroke}">{html.escape(str(fig.get("title") or fig.get("figure_id") or ""))}</text>',
    ]

    # Auto-layout nodes evenly along main axis (landscape -> LR, portrait -> TB)
    coords: Dict[str, Tuple[float, float]] = {}
    bw, bh = (160, 74) if orient != "portrait" else (240, 70)
    for idx, nd in enumerate(nodes):
        nid = str(nd.get("id") or f"N{idx+1}")
        if orient != "portrait":
            span = W - 160
            cx = 80 + (span * (idx + 0.5) / n_nodes)
            cy = H * 0.52
        else:
            span = H - 180
            cx = W * 0.50
            cy = 90 + (span * (idx + 0.5) / n_nodes)
        coords[nid] = (cx, cy)
        role = str(nd.get("color_role") or ("primary" if idx == 0 else ("accent" if idx == n_nodes - 1 else "secondary")))
        col = role_colors.get(role, primary)
        icon_shape = str(nd.get("icon") or "circle")
        if icon_shape not in ICON_SHAPES:
            icon_shape = "circle"
        lbl = html.escape(str(nd.get("label") or nid))
        count_badge = nd.get("count")
        if count_badge is not None:
            lbl = f"{lbl} (n={count_badge})"
        lines.append(
            f'  <rect x="{cx - bw/2:.1f}" y="{cy - bh/2:.1f}" width="{bw}" height="{bh}" rx="{rx}" '
            f'fill="{panel_fill}" stroke="{col}" stroke-width="{sw_node}"/>'
        )
        lines.append(f'  <use href="#icon-{icon_shape}-{role if role in role_colors else "primary"}" x="{cx:.1f}" y="{cy - bh/2 - 22:.1f}"/>')
        lines.append(
            f'  <text x="{cx:.1f}" y="{cy + 4:.1f}" text-anchor="middle" font-family="{html.escape(font)}" '
            f'font-size="{label_pt}" fill="{stroke}">{lbl}</text>'
        )

    for ed in edges:
        src = str(ed.get("source") or "")
        dst = str(ed.get("target") or "")
        if src in coords and dst in coords:
            x1, y1 = coords[src]
            x2, y2 = coords[dst]
            if orient != "portrait":
                sx, sy, ex, ey = x1 + bw / 2, y1, x2 - bw / 2, y2
            else:
                sx, sy, ex, ey = x1, y1 + bh / 2, x2, y2 - bh / 2
            lines.append(
                f'  <line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
                f'stroke="{stroke}" stroke-width="{sw_arrow}" marker-end="url(#series-arrow)"/>'
            )

    lines.append("</svg>")
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    out_svg.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return W, H


def render_series(spec: Dict[str, Any], style_cfg: Dict[str, Any], output_dir: Path) -> Dict[str, Any]:
    results = []
    for fig in spec.get("figures") or []:
        fid = str(fig.get("figure_id") or "fig")
        svg_name = str(fig.get("output_svg") or f"{fid}.svg")
        svg_path = output_dir / svg_name
        w, h = render_figure_svg(fig, style_cfg, svg_path)
        png_backend = None
        if fig.get("output_png"):
            png_backend = _svg_to_png(svg_path, output_dir / str(fig["output_png"]))
        results.append({"figure_id": fid, "svg": str(svg_path), "dimensions": [w, h], "png_backend": png_backend})
    return {"rendered": results, "count": len(results)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Render modular <defs> unified SVG+PNG scientific figure series.")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--style", default="/app/output/style_config.json")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8", errors="replace"))
    style_cfg = json.loads(Path(args.style).read_text(encoding="utf-8", errors="replace"))
    rep = render_series(spec, style_cfg, Path(args.output_dir))
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
