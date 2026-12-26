#!/usr/bin/env python3
"""
render_series_svg.py (v3) — Deterministic modular SVG (<defs> icon/asset/marker reuse)
+ multi-backend PNG preview renderer for plotting-g01-series-asset-style-unify (G01).

Upgrades over v2:
  - 14 crisp scientific built-in icons + safe external SVG asset inlining (<defs>) &
    base64 raster icon embedding.
  - Exact visual object counts (1..6 mini-icons, >6 draws 5 + xK badge).
  - Non-overlapping layouts: explicit x/y, row/col grid, OR auto multi-row wrapping
    (>4 landscape, >5 portrait); optional labeled stage zones & panel_label.
  - CJK + Latin multi-line <tspan> text wrapping (<= 3 lines).
  - Smart edge routing: solid/dashed, activation/inhibition(T-bar)/bidirectional,
    midpoint label pill, and quadratic Bezier arcs for non-adjacent/feedback edges.
  - Semantic <g class="series-node" data-node-id=... data-asset=... data-count=...>
    tags for deterministic overlap & node-count auditing.
  - Incremental single-figure mode (--figure-id) + optional legend strip (show_legend).
"""

from __future__ import annotations

import argparse
import base64
import html
import importlib.util
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

ICON_SHAPES: Dict[str, str] = {
    "circle": '<circle cx="0" cy="0" r="11" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "hexagon": '<polygon points="-11,0 -5.5,-9.5 5.5,-9.5 11,0 5.5,9.5 -5.5,9.5" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "diamond": '<polygon points="0,-11 11,0 0,11 -11,0" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "pill": '<rect x="-13" y="-7.5" width="26" height="15" rx="7.5" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "flask": '<path d="M-4,-11 L4,-11 L4,-4 L11,10 L-11,10 L-4,-4 Z" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "box": '<rect x="-11" y="-8.5" width="22" height="17" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>',
    "cell": '<circle cx="0" cy="0" r="11" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/><circle cx="2" cy="-1" r="4" fill="#FFFFFF" stroke="{stroke}" stroke-width="1"/>',
    "dna": '<path d="M-7,-10 C7,-5 -7,5 7,10 M7,-10 C-7,-5 7,5 -7,10" fill="none" stroke="{fill}" stroke-width="2.2"/><line x1="-5" y1="-6" x2="5" y2="-6" stroke="{stroke}" stroke-width="1"/><line x1="-5" y1="6" x2="5" y2="6" stroke="{stroke}" stroke-width="1"/>',
    "molecule": '<line x1="-7" y1="5" x2="0" y2="-6" stroke="{stroke}" stroke-width="1.4"/><line x1="7" y1="5" x2="0" y2="-6" stroke="{stroke}" stroke-width="1.4"/><circle cx="0" cy="-6" r="4.5" fill="{fill}" stroke="{stroke}" stroke-width="1.2"/><circle cx="-7" cy="5" r="3.8" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.2"/><circle cx="7" cy="5" r="3.8" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.2"/>',
    "membrane": '<line x1="-12" y1="-3" x2="12" y2="-3" stroke="{stroke}" stroke-width="1.2"/><line x1="-12" y1="3" x2="12" y2="3" stroke="{stroke}" stroke-width="1.2"/><circle cx="-8" cy="-6" r="2.6" fill="{fill}"/><circle cx="0" cy="-6" r="2.6" fill="{fill}"/><circle cx="8" cy="-6" r="2.6" fill="{fill}"/><circle cx="-8" cy="6" r="2.6" fill="{fill}"/><circle cx="0" cy="6" r="2.6" fill="{fill}"/><circle cx="8" cy="6" r="2.6" fill="{fill}"/>',
    "microscope": '<path d="M-8,9 L8,9 M-2,9 L-2,3 L5,-7 M2,-9 L8,-5 M-5,2 L4,2" fill="none" stroke="{stroke}" stroke-width="1.8" stroke-linecap="round"/><circle cx="4" cy="-6" r="3" fill="{fill}" stroke="{stroke}" stroke-width="1"/>',
    "catalyst": '<polygon points="0,-11 10,7 -10,7" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/><circle cx="0" cy="1" r="2.8" fill="#FFFFFF" stroke="{stroke}" stroke-width="1"/>',
    "battery": '<rect x="-10" y="-6.5" width="18" height="13" rx="2" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/><rect x="8" y="-3" width="3" height="6" rx="1" fill="{stroke}"/><line x1="-5" y1="0" x2="3" y2="0" stroke="#FFFFFF" stroke-width="1.8"/>',
    "nanoparticle": '<circle cx="0" cy="0" r="10.5" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/><circle cx="-3.5" cy="-3" r="2" fill="#FFFFFF"/><circle cx="4" cy="2" r="1.6" fill="#FFFFFF"/><circle cx="-1" cy="5" r="1.4" fill="#FFFFFF"/>',
}


def _safe_id(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", raw).strip("-") or "item"


def _visual_width(text: str, font_pt: float) -> float:
    return sum(font_pt * (1.02 if CJK_RE.match(ch) else 0.56) for ch in text)


def _wrap_svg_text(text: str, max_px: float, font_pt: float, max_lines: int = 3) -> List[str]:
    clean = re.sub(r"\s+", " ", text.strip())
    if not clean:
        return [""]
    if _visual_width(clean, font_pt) <= max_px:
        return [clean]
    lines: List[str] = []
    cur = ""
    cur_w = 0.0
    for ch in clean:
        cw = font_pt * (1.02 if CJK_RE.match(ch) else 0.56)
        if cur and cur_w + cw > max_px:
            if len(lines) + 1 >= max_lines:
                lines.append((cur[:-1].rstrip() + "…") if len(cur) > 2 else cur)
                return lines
            # Prefer breaking on last space if Latin phrase
            if " " in cur and not CJK_RE.match(ch):
                sp_idx = cur.rfind(" ")
                if sp_idx > len(cur) // 3:
                    lines.append(cur[:sp_idx].rstrip())
                    rem = cur[sp_idx + 1 :] + ch
                    cur, cur_w = rem, _visual_width(rem, font_pt)
                    continue
            lines.append(cur.rstrip())
            cur = ch.lstrip()
            cur_w = _visual_width(cur, font_pt)
        else:
            cur += ch
            cur_w += cw
    if cur:
        lines.append(cur.rstrip())
    return lines[:max_lines]


def _inline_external_svg_as_group(svg_path: Path, def_id: str, target_size: float = 22.0) -> Optional[str]:
    """Strip XML decl, <script>, and outer <svg> wrapper while scaling cleanly via viewBox."""
    try:
        raw = svg_path.read_text(encoding="utf-8", errors="replace")
        raw = re.sub(r"<\?xml[^>]*\?>", "", raw, flags=re.I)
        raw = re.sub(r"<!DOCTYPE[^>]*>", "", raw, flags=re.I)
        raw = re.sub(r"<script\b[^>]*>.*?</script>", "", raw, flags=re.I | re.S)
        m_open = re.search(r"<svg\b([^>]*)>", raw, flags=re.I)
        if not m_open:
            return None
        attrs = m_open.group(1)
        m_vb = re.search(r'viewBox\s*=\s*["\']([^"\']+)["\']', attrs, flags=re.I)
        scale = 1.0
        tx, ty = 0.0, 0.0
        if m_vb:
            parts = [float(x) for x in re.split(r"[\s,]+", m_vb.group(1).strip())[:4]]
            if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
                vx, vy, vw, vh = parts
                scale = target_size / max(vw, vh)
                tx = -(vx + vw / 2.0)
                ty = -(vy + vh / 2.0)
        body = raw[m_open.end():]
        m_close = re.search(r"</svg\s*>", body, flags=re.I)
        if m_close:
            body = body[: m_close.start()]
        return f'    <g id="{def_id}" transform="scale({scale:.4f}) translate({tx:.2f},{ty:.2f})">{body.strip()}</g>'
    except Exception:
        return None


def _raster_icon_as_def(img_path: Path, def_id: str, target_size: float = 22.0) -> Optional[str]:
    try:
        ext = img_path.suffix.lower().lstrip(".")
        mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
        b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
        half = target_size / 2.0
        return f'    <g id="{def_id}"><image href="data:{mime};base64,{b64}" x="{-half:.1f}" y="{-half:.1f}" width="{target_size:.1f}" height="{target_size:.1f}"/></g>'
    except Exception:
        return None


def _svg_to_png(svg_path: Path, png_path: Path) -> str:
    if importlib.util.find_spec("cairosvg") is not None:
        try:
            import cairosvg  # type: ignore

            cairosvg.svg2png(url=str(svg_path), write_to=str(png_path))
            if png_path.is_file() and png_path.stat().st_size > 0:
                return "cairosvg"
        except Exception:
            pass
    for tool, args in (
        ("rsvg-convert", ["-o", str(png_path), str(svg_path)]),
        ("resvg", [str(svg_path), str(png_path)]),
        ("inkscape", [str(svg_path), "--export-type=png", f"--export-filename={png_path}"]),
        ("magick", [str(svg_path), str(png_path)]),
        ("convert", [str(svg_path), str(png_path)]),
    ):
        exe = shutil.which(tool)
        if exe:
            try:
                proc = subprocess.run([exe] + args, capture_output=True, timeout=60, check=False)
                if proc.returncode == 0 and png_path.is_file() and png_path.stat().st_size > 0:
                    return tool
            except Exception:
                continue
    return "skipped_no_svg_rasterizer"


def _compute_node_layout(
    nodes: List[Dict[str, Any]], W: int, H: int, orient: str, has_legend: bool
) -> Tuple[List[Tuple[float, float]], float, float]:
    n = max(1, len(nodes))
    top_pad = 68.0
    bot_pad = 72.0 if has_legend else 36.0
    side_pad = 44.0
    avail_w = W - 2 * side_pad
    avail_h = H - top_pad - bot_pad

    # Check explicit coordinates
    if all("x" in nd and "y" in nd for nd in nodes):
        coords: List[Tuple[float, float]] = []
        for nd in nodes:
            xv, yv = float(nd["x"]), float(nd["y"])
            cx = xv * W if 0.0 <= xv <= 1.0 else xv
            cy = yv * H if 0.0 <= yv <= 1.0 else yv
            coords.append((cx, cy))
        bw = min(180.0, max(120.0, avail_w / max(2.2, min(n, 4) * 1.2)))
        bh = 82.0
        return coords, bw, bh

    # Check explicit row/col grid
    if all("row" in nd and "col" in nd for nd in nodes):
        rows = sorted({int(nd["row"]) for nd in nodes})
        cols = sorted({int(nd["col"]) for nd in nodes})
        n_rows, n_cols = max(1, len(rows)), max(1, len(cols))
        r_idx = {r: i for i, r in enumerate(rows)}
        c_idx = {c: i for i, c in enumerate(cols)}
        cell_w = avail_w / n_cols
        cell_h = avail_h / n_rows
        bw = min(190.0, cell_w * 0.78)
        bh = min(92.0, cell_h * 0.66)
        coords = []
        for nd in nodes:
            cx = side_pad + (c_idx[int(nd["col"])] + 0.5) * cell_w
            cy = top_pad + (r_idx[int(nd["row"])] + 0.5) * cell_h
            coords.append((cx, cy))
        return coords, bw, bh

    # Auto non-overlapping multi-row wrap
    if orient != "portrait":
        max_cols = 4 if n > 4 else n
    else:
        max_cols = 1 if n <= 5 else 2
    n_rows = max(1, math.ceil(n / max(1, max_cols)))
    cell_h = avail_h / n_rows
    bh = min(92.0, max(62.0, cell_h * 0.62))
    coords = []
    min_cell_w = avail_w / max(1, max_cols)
    bw = min(230.0 if orient == "portrait" and max_cols == 1 else 190.0, min_cell_w * 0.78)
    for idx in range(n):
        r = idx // max_cols
        c = idx % max_cols
        items_in_row = min(max_cols, n - r * max_cols)
        row_cell_w = avail_w / max(1, items_in_row)
        cx = side_pad + (c + 0.5) * row_cell_w
        cy = top_pad + (r + 0.5) * cell_h
        coords.append((cx, cy))
    return coords, bw, bh


def render_figure_svg(
    fig: Dict[str, Any], style_cfg: Dict[str, Any], out_svg: Path, mapping_cfg: Optional[Dict[str, Any]] = None
) -> Tuple[int, int]:
    pal = style_cfg.get("palette") or {}
    typo = style_cfg.get("typography") or {}
    geom = style_cfg.get("strokes_and_geometry") or {}

    bg = pal.get("background", "#FFFFFF")
    primary = pal.get("primary", "#1D4ED8")
    secondary = pal.get("secondary", "#0F766E")
    accent = pal.get("accent", "#D97706")
    inhibit = pal.get("warning_inhibition", "#B91C1C")
    stroke = pal.get("neutral_stroke", "#1E293B")
    panel_fill = pal.get("panel_fill", "#F8FAFC")
    role_colors = {"primary": primary, "secondary": secondary, "accent": accent, "warning_inhibition": inhibit}

    font = typo.get("font_family", "Arial, Helvetica, Noto Sans CJK SC, sans-serif")
    title_pt = float(typo.get("title_pt", 15))
    label_pt = float(typo.get("node_label_pt", 11))
    legend_pt = float(typo.get("legend_pt", 9.5))
    sw_node = float(geom.get("node_stroke_width_px", 1.6))
    sw_arrow = float(geom.get("arrow_stroke_width_px", 1.8))
    rx = float(geom.get("node_corner_radius_px", 8))

    # Build canonical asset lookup from asset_mapping.json
    asset_lookup: Dict[str, Dict[str, Any]] = {}
    if mapping_cfg:
        for a in mapping_cfg.get("canonical_assets") or []:
            if isinstance(a, dict) and a.get("object_name"):
                asset_lookup[str(a["object_name"]).lower()] = a

    orient = str(fig.get("orientation") or "landscape").lower()
    nodes: List[Dict[str, Any]] = fig.get("nodes") or []
    edges: List[Dict[str, Any]] = fig.get("edges") or []
    zones: List[Dict[str, Any]] = fig.get("zones") or fig.get("groups") or []
    show_legend = bool(fig.get("show_legend", False) and (mapping_cfg and mapping_cfg.get("canonical_assets")))

    if orient != "portrait":
        n_rows_est = max(1, math.ceil(max(1, len(nodes)) / 4))
        W = int(fig.get("width") or 960)
        H = int(fig.get("height") or (540 if n_rows_est <= 2 else 680))
    else:
        W = int(fig.get("width") or 600)
        H = int(fig.get("height") or 900)

    coords, bw, bh = _compute_node_layout(nodes, W, H, orient, show_legend)
    coord_by_id: Dict[str, Tuple[int, float, float]] = {}
    for idx, nd in enumerate(nodes):
        nid = str(nd.get("id") or f"N{idx + 1}")
        coord_by_id[nid] = (idx, coords[idx][0], coords[idx][1])

    # Build <defs>: arrow/inhibit markers + 14 built-in icons + any external SVG/raster assets
    defs = [
        "  <defs>",
        '    <marker id="series-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        f'      <path d="M 0 1 L 10 5 L 0 9 z" fill="{stroke}"/>',
        "    </marker>",
        '    <marker id="series-inhibit" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="8" markerHeight="8" orient="auto">',
        f'      <line x1="5" y1="0" x2="5" y2="10" stroke="{inhibit}" stroke-width="2.4"/>',
        "    </marker>",
    ]
    for sname, tmpl in ICON_SHAPES.items():
        for rname, rcol in role_colors.items():
            defs.append(f'    <g id="icon-{sname}-{rname}">{tmpl.format(fill=rcol, stroke=stroke, sw=sw_node)}</g>')

    ext_def_by_node: Dict[int, str] = {}
    ext_defs_added: Set[str] = set()
    for idx, nd in enumerate(nodes):
        aname = str(nd.get("asset") or nd.get("object") or "").lower()
        asset_entry = asset_lookup.get(aname) or {}
        ext_svg = nd.get("asset_svg") or asset_entry.get("asset_svg") or (
            asset_entry.get("asset_path") if str(asset_entry.get("asset_path") or "").lower().endswith(".svg") else None
        )
        ext_img = nd.get("asset_image") or (
            asset_entry.get("asset_path") if str(asset_entry.get("asset_path") or "").lower().endswith((".png", ".jpg", ".jpeg")) else None
        )
        if ext_svg and Path(str(ext_svg)).is_file():
            did = f"ext-asset-{_safe_id(Path(str(ext_svg)).stem)}"
            if did not in ext_defs_added:
                grp = _inline_external_svg_as_group(Path(str(ext_svg)), did, target_size=22.0)
                if grp:
                    defs.append(grp)
                    ext_defs_added.add(did)
            if did in ext_defs_added:
                ext_def_by_node[idx] = did
        elif ext_img and Path(str(ext_img)).is_file():
            did = f"ext-img-{_safe_id(Path(str(ext_img)).stem)}"
            if did not in ext_defs_added:
                grp = _raster_icon_as_def(Path(str(ext_img)), did, target_size=22.0)
                if grp:
                    defs.append(grp)
                    ext_defs_added.add(did)
            if did in ext_defs_added:
                ext_def_by_node[idx] = did
    defs.append("  </defs>")

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        *defs,
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="{bg}"/>',
    ]

    # Panel label badge (journal-style rounded badge e.g., a, b, c)
    if fig.get("panel_label"):
        plbl = str(fig["panel_label"]).strip()
        bw_badge = max(24.0, len(plbl) * 9.0 + 14.0)
        lines.append(f'  <rect x="14" y="14" width="{bw_badge:.1f}" height="24" rx="5" fill="{primary}"/>')
        lines.append(
            f'  <text x="{14 + bw_badge/2.0:.1f}" y="31" text-anchor="middle" font-family="{html.escape(font)}" '
            f'font-size="{title_pt:.1f}" font-weight="bold" fill="#FFFFFF">{html.escape(plbl)}</text>'
        )

    title_txt = str(fig.get("title") or fig.get("figure_id") or "")
    lines.append(
        f'  <text x="{W/2:.1f}" y="36" text-anchor="middle" font-family="{html.escape(font)}" '
        f'font-size="{title_pt:.1f}" font-weight="bold" fill="{stroke}">{html.escape(title_txt)}</text>'
    )

    # Optional stage zones / group panels behind nodes
    for z in zones:
        znids = [nid for nid in (z.get("node_ids") or []) if nid in coord_by_id]
        if not znids:
            continue
        xs = [coord_by_id[nid][1] for nid in znids]
        ys = [coord_by_id[nid][2] for nid in znids]
        zx = max(10.0, min(xs) - bw / 2.0 - 16.0)
        zy = max(48.0, min(ys) - bh / 2.0 - 26.0)
        zw = min(W - zx - 10.0, (max(xs) - min(xs)) + bw + 32.0)
        zh = min(H - zy - (54.0 if show_legend else 12.0), (max(ys) - min(ys)) + bh + 40.0)
        zrole = str(z.get("color_role") or "primary")
        zcol = role_colors.get(zrole, primary)
        lines.append(
            f'  <rect x="{zx:.1f}" y="{zy:.1f}" width="{zw:.1f}" height="{zh:.1f}" rx="{rx + 4:.1f}" '
            f'fill="{panel_fill}" stroke="{zcol}" stroke-width="1.1" stroke-dasharray="5,4"/>'
        )
        if z.get("label"):
            lines.append(
                f'  <text x="{zx + 10:.1f}" y="{zy + 15:.1f}" font-family="{html.escape(font)}" '
                f'font-size="9.5" font-weight="bold" fill="{zcol}">{html.escape(str(z["label"]))}</text>'
            )

    # Edges drawn under nodes with smart routing
    for ed in edges:
        src = str(ed.get("source") or "")
        dst = str(ed.get("target") or "")
        if src not in coord_by_id or dst not in coord_by_id:
            continue
        i1, x1, y1 = coord_by_id[src]
        i2, x2, y2 = coord_by_id[dst]
        kind = str(ed.get("kind") or "activation").lower()
        estyle = str(ed.get("style") or "solid").lower()
        ecol = inhibit if kind == "inhibition" else stroke
        dash = ' stroke-dasharray="5,4"' if estyle == "dashed" else ""
        marker_end = ' marker-end="url(#series-inhibit)"' if kind == "inhibition" else ' marker-end="url(#series-arrow)"'
        marker_start = ' marker-start="url(#series-arrow)"' if kind == "bidirectional" else ""

        dx, dy = x2 - x1, y2 - y1
        if abs(dx) >= abs(dy):
            sx, sy = x1 + (bw / 2.0 if dx >= 0 else -bw / 2.0), y1
            ex, ey = x2 - (bw / 2.0 if dx >= 0 else -bw / 2.0), y2
        else:
            sx, sy = x1, y1 + (bh / 2.0 if dy >= 0 else -bh / 2.0)
            ex, ey = x2, y2 - (bh / 2.0 if dy >= 0 else -bh / 2.0)

        is_non_adj = abs(i2 - i1) > 1 or i2 < i1
        if is_non_adj:
            mx, my = (sx + ex) / 2.0, (sy + ey) / 2.0
            curve_off = -34.0 if i2 < i1 else 26.0
            if abs(dx) >= abs(dy):
                cx_q, cy_q = mx, my + curve_off
            else:
                cx_q, cy_q = mx + curve_off, my
            lines.append(
                f'  <path d="M {sx:.1f} {sy:.1f} Q {cx_q:.1f} {cy_q:.1f} {ex:.1f} {ey:.1f}" '
                f'fill="none" stroke="{ecol}" stroke-width="{sw_arrow}"{dash}{marker_start}{marker_end}/>'
            )
            lx, ly = (0.25 * sx + 0.5 * cx_q + 0.25 * ex), (0.25 * sy + 0.5 * cy_q + 0.25 * ey)
        else:
            lines.append(
                f'  <line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
                f'stroke="{ecol}" stroke-width="{sw_arrow}"{dash}{marker_start}{marker_end}/>'
            )
            lx, ly = (sx + ex) / 2.0, (sy + ey) / 2.0

        elbl = str(ed.get("label") or "").strip()
        if elbl:
            ew = max(32.0, _visual_width(elbl, 9.0) + 10.0)
            lines.append(f'  <rect x="{lx - ew/2:.1f}" y="{ly - 9:.1f}" width="{ew:.1f}" height="16" rx="4" fill="{bg}" stroke="{ecol}" stroke-width="0.8"/>')
            lines.append(
                f'  <text x="{lx:.1f}" y="{ly + 2.5:.1f}" text-anchor="middle" font-family="{html.escape(font)}" '
                f'font-size="9.0" fill="{ecol}">{html.escape(elbl)}</text>'
            )

    # Nodes with semantic class/data attributes, visual asset counts & wrapped text
    n_nodes = max(1, len(nodes))
    for idx, nd in enumerate(nodes):
        nid = str(nd.get("id") or f"N{idx + 1}")
        cx, cy = coords[idx]
        aname = str(nd.get("asset") or nd.get("object") or "").strip()
        asset_entry = asset_lookup.get(aname.lower()) or {}
        role = str(nd.get("color_role") or asset_entry.get("color_role") or ("primary" if idx == 0 else ("accent" if idx == n_nodes - 1 else "secondary")))
        if role not in role_colors:
            role = "primary"
        col = role_colors[role]
        icon_shape = str(nd.get("icon") or asset_entry.get("icon_shape") or "circle").lower()
        if icon_shape not in ICON_SHAPES:
            icon_shape = "circle"
        count_val = nd.get("count")
        count_int = int(count_val) if isinstance(count_val, (int, float)) and count_val > 0 else 1

        nx, ny = cx - bw / 2.0, cy - bh / 2.0
        lines.append(
            f'  <g class="series-node" data-node-id="{html.escape(nid)}" data-asset="{html.escape(aname or icon_shape)}" '
            f'data-count="{count_int}" data-x="{nx:.1f}" data-y="{ny:.1f}" data-w="{bw:.1f}" data-h="{bh:.1f}">'
        )
        lines.append(
            f'    <rect x="{nx:.1f}" y="{ny:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{rx}" '
            f'fill="{panel_fill}" stroke="{col}" stroke-width="{sw_node}"/>'
        )

        # Render exact visual count of canonical icons along top inside node box
        use_id = ext_def_by_node.get(idx) or f"icon-{icon_shape}-{role}"
        draw_k = min(count_int, 6) if count_int <= 6 else 5
        icon_spacing = 24.0
        total_icon_w = (draw_k - 1) * icon_spacing
        start_ix = cx - total_icon_w / 2.0 - (12.0 if count_int > 6 else 0.0)
        iy = ny + 18.0
        for ki in range(draw_k):
            lines.append(f'    <use href="#{use_id}" x="{start_ix + ki * icon_spacing:.1f}" y="{iy:.1f}" transform="translate({start_ix + ki * icon_spacing:.1f},{iy:.1f}) scale(0.76) translate({-(start_ix + ki * icon_spacing):.1f},{-iy:.1f})"/>')
        if count_int > 6:
            lines.append(
                f'    <text x="{start_ix + draw_k * icon_spacing + 6:.1f}" y="{iy + 4:.1f}" '
                f'font-family="{html.escape(font)}" font-size="10" font-weight="bold" fill="{col}">×{count_int}</text>'
            )

        # Wrapped multi-line CJK/Latin label below icons
        lbl_raw = str(nd.get("label") or nid)
        wrapped = _wrap_svg_text(lbl_raw, max(60.0, bw - 18.0), label_pt, max_lines=2 if bh < 84 else 3)
        line_h = label_pt * 1.25
        base_y = ny + 44.0 if len(wrapped) == 1 else (ny + 39.0 if len(wrapped) == 2 else ny + 35.0)
        lines.append(f'    <text x="{cx:.1f}" y="{base_y:.1f}" text-anchor="middle" font-family="{html.escape(font)}" font-size="{label_pt:.1f}" fill="{stroke}">')
        for li, ltxt in enumerate(wrapped):
            dy_attr = "0" if li == 0 else f"{line_h:.1f}"
            lines.append(f'      <tspan x="{cx:.1f}" dy="{dy_attr}">{html.escape(ltxt)}</tspan>')
        lines.append("    </text>")
        lines.append("  </g>")

    # Optional canonical legend strip
    if show_legend and mapping_cfg:
        assets = [a for a in (mapping_cfg.get("canonical_assets") or []) if isinstance(a, dict)][:6]
        if assets:
            ly_bar = H - 36.0
            lines.append(f'  <rect x="24" y="{ly_bar - 16:.1f}" width="{W - 48}" height="34" rx="6" fill="{panel_fill}" stroke="{stroke}" stroke-width="0.9"/>')
            step_w = (W - 72.0) / max(1, len(assets))
            for ai, asset in enumerate(assets):
                ax = 44.0 + ai * step_w
                ashape = str(asset.get("icon_shape") or "hexagon").lower()
                if ashape not in ICON_SHAPES:
                    ashape = "hexagon"
                arole = str(asset.get("color_role") or "primary")
                if arole not in role_colors:
                    arole = "primary"
                anm = html.escape(str(asset.get("object_name") or ""))
                lines.append(f'  <use href="#icon-{ashape}-{arole}" x="{ax:.1f}" y="{ly_bar + 1:.1f}" transform="translate({ax:.1f},{ly_bar + 1:.1f}) scale(0.62) translate({-ax:.1f},{-(ly_bar + 1):.1f})"/>')
                lines.append(f'  <text x="{ax + 14:.1f}" y="{ly_bar + 4:.1f}" font-family="{html.escape(font)}" font-size="{legend_pt:.1f}" fill="{stroke}">{anm}</text>')

    lines.append("</svg>")
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    out_svg.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return W, H


def render_series(
    spec: Dict[str, Any],
    style_cfg: Dict[str, Any],
    output_dir: Path,
    mapping_cfg: Optional[Dict[str, Any]] = None,
    figure_id: Optional[str] = None,
) -> Dict[str, Any]:
    results = []
    for fig in spec.get("figures") or []:
        fid = str(fig.get("figure_id") or "fig")
        if figure_id and fid != figure_id:
            continue
        svg_name = str(fig.get("output_svg") or f"{fid}.svg")
        svg_path = output_dir / svg_name
        w, h = render_figure_svg(fig, style_cfg, svg_path, mapping_cfg=mapping_cfg)
        png_backend = None
        if fig.get("output_png"):
            png_backend = _svg_to_png(svg_path, output_dir / str(fig["output_png"]))
        results.append({"figure_id": fid, "svg": str(svg_path), "dimensions": [w, h], "node_count": len(fig.get("nodes") or []), "png_backend": png_backend})
    return {"rendered": results, "count": len(results)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Render modular <defs> unified SVG+PNG scientific figure series (v3).")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--style", default="/app/output/style_config.json")
    parser.add_argument("--mapping", default=None, help="Optional asset_mapping.json for canonical icon/asset lookup")
    parser.add_argument("--figure-id", default=None, help="Optional single figure_id for incremental replace/add")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8", errors="replace"))
    style_cfg = json.loads(Path(args.style).read_text(encoding="utf-8", errors="replace"))
    mapping_cfg = json.loads(Path(args.mapping).read_text(encoding="utf-8", errors="replace")) if (args.mapping and Path(args.mapping).is_file()) else None
    rep = render_series(spec, style_cfg, Path(args.output_dir), mapping_cfg=mapping_cfg, figure_id=args.figure_id)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
