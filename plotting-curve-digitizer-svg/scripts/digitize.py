#!/usr/bin/env python3
"""
digitize.py — Curve/bar plot image data recovery and editable pure-vector SVG
redrawer for challenge-c429b75d.

Usage:
    python3 digitize.py <image_path> <meta.json> <output_dir>
"""

from __future__ import annotations

import csv
import html
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


NAMED_COLORS: Dict[str, Tuple[int, int, int]] = {
    "red": (214, 39, 40),
    "blue": (31, 119, 180),
    "green": (44, 160, 44),
    "orange": (255, 127, 14),
    "purple": (148, 103, 189),
    "brown": (140, 86, 75),
    "pink": (227, 119, 194),
    "gray": (127, 127, 127),
    "grey": (127, 127, 127),
    "olive": (188, 189, 34),
    "cyan": (23, 190, 207),
    "teal": (0, 128, 128),
    "navy": (0, 0, 128),
    "black": (20, 20, 20),
    "magenta": (200, 30, 160),
}


def _parse_color(c: Any) -> Tuple[int, int, int]:
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        vals = [float(x) for x in c[:3]]
        if max(vals) <= 1.0:
            return (int(vals[0] * 255), int(vals[1] * 255), int(vals[2] * 255))
        return (int(vals[0]), int(vals[1]), int(vals[2]))
    s = str(c or "blue").strip().lower()
    if s.startswith("#") and len(s) in (4, 7):
        if len(s) == 4:
            return tuple(int(ch * 2, 16) for ch in s[1:])  # type: ignore[return-value]
        return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
    return NAMED_COLORS.get(s, (31, 119, 180))


def _color_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _detect_plot_box(px: Any, w: int, h: int) -> Tuple[int, int, int, int]:
    # Find horizontal axis (bottom spine) and vertical axis (left spine) by dark-pixel density
    row_dark = [0] * h
    col_dark = [0] * w
    for y in range(h):
        cnt = 0
        for x in range(w):
            r, g, b = px[x, y][:3]
            if r < 90 and g < 90 and b < 90:
                cnt += 1
        row_dark[y] = cnt
    for x in range(w):
        cnt = 0
        for y in range(h):
            r, g, b = px[x, y][:3]
            if r < 90 and g < 90 and b < 90:
                cnt += 1
        col_dark[x] = cnt

    # Left spine: max dark count in left half; Right spine or fallback
    x0 = max(range(0, max(1, w // 2)), key=lambda x: col_dark[x])
    y1 = max(range(h // 2, h), key=lambda y: row_dark[y])

    if col_dark[x0] < h * 0.25:
        x0 = int(w * 0.12)
    if row_dark[y1] < w * 0.25:
        y1 = int(h * 0.85)

    # Top & right spines if boxed, else estimate from dark runs or standard margins
    top_cand = max(range(0, max(1, y1 - 20)), key=lambda y: row_dark[y], default=int(h * 0.1))
    y0 = top_cand if row_dark[top_cand] >= w * 0.25 else int(h * 0.1)
    right_cand = max(range(min(w - 1, x0 + 20), w), key=lambda x: col_dark[x], default=int(w * 0.92))
    x1 = right_cand if col_dark[right_cand] >= h * 0.25 else int(w * 0.92)

    if x1 - x0 < 30 or y1 - y0 < 30:
        return int(w * 0.12), int(h * 0.1), int(w * 0.92), int(h * 0.85)
    return x0, y0, x1, y1


def _y_from_py(py_val: float, y0: int, y1: int, y_min: float, y_max: float, y_scale: str) -> float:
    frac = max(0.0, min(1.0, (y1 - py_val) / max(1.0, float(y1 - y0))))
    sc = y_scale.lower()
    if "ratio" in sc or "proportion" in sc or "height" in sc:
        return frac
    if "log" in sc and y_min > 0 and y_max > 0:
        lo, hi = math.log10(y_min), math.log10(y_max)
        return 10.0 ** (lo + frac * (hi - lo))
    return y_min + frac * (y_max - y_min)


def _extract_series(
    px: Any,
    box: Tuple[int, int, int, int],
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    y_scale: str,
    chart_type: str,
    target_rgb: Tuple[int, int, int],
    n_samples: int = 45,
) -> List[Tuple[float, float]]:
    x0, y0, x1, y1 = box
    tr, tg, tb = target_rgb
    # Determine color distance threshold (tighter if target is dark)
    is_dark = (tr + tg + tb) < 120
    thresh = 65.0 if is_dark else 95.0

    def matches(r: int, g: int, b: int) -> bool:
        if r > 235 and g > 235 and b > 235:
            return False
        dist = math.sqrt((r - tr) ** 2 + (g - tg) ** 2 + (b - tb) ** 2)
        return dist <= thresh

    pts: List[Tuple[float, float]] = []
    if "bar" in chart_type.lower():
        # Detect contiguous x-clusters with matching pixels inside plot box
        col_hits: List[Tuple[int, int]] = []
        for x in range(x0 + 2, x1 - 1):
            ys = [y for y in range(y0 + 2, y1 - 1) if matches(*px[x, y][:3])]
            if len(ys) >= 3:
                col_hits.append((x, min(ys)))
        clusters: List[List[Tuple[int, int]]] = []
        for item in col_hits:
            if not clusters or item[0] - clusters[-1][-1][0] > 3:
                clusters.append([item])
            else:
                clusters[-1].append(item)
        for cl in clusters:
            if len(cl) < 2:
                continue
            cx = sum(it[0] for it in cl) / len(cl)
            top_y = sorted(it[1] for it in cl)[len(cl) // 4]
            x_val = x_min + (cx - x0) / max(1.0, float(x1 - x0)) * (x_max - x_min)
            y_val = _y_from_py(top_y, y0, y1, y_min, y_max, y_scale)
            pts.append((round(x_val, 4), round(y_val, 4)))
        return pts

    # Line plot: sample evenly across [x0+2, x1-2]
    span = max(1, x1 - x0 - 4)
    step = max(1, span // n_samples)
    for x in range(x0 + 2, x1 - 1, step):
        ys = [y for y in range(y0 + 2, y1 - 1) if matches(*px[x, y][:3])]
        if ys:
            ys.sort()
            med_y = ys[len(ys) // 2]
            x_val = x_min + (x - x0) / max(1.0, float(x1 - x0)) * (x_max - x_min)
            y_val = _y_from_py(med_y, y0, y1, y_min, y_max, y_scale)
            pts.append((round(x_val, 4), round(y_val, 4)))
    return pts


def _render_svg(
    out_svg: Path,
    series_data: List[Dict[str, Any]],
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    y_scale: str,
    x_label: str,
    y_label: str,
    title: str,
    chart_type: str,
) -> None:
    W, H = 760, 500
    mx0, my0, mx1, my1 = 90, 55, 700, 420
    pw, ph = mx1 - mx0, my1 - my0

    def map_x(xv: float) -> float:
        return mx0 + (xv - x_min) / max(1e-12, (x_max - x_min)) * pw

    def map_y(yv: float) -> float:
        sc = y_scale.lower()
        if "ratio" in sc or "proportion" in sc or "height" in sc:
            frac = max(0.0, min(1.0, yv))
        elif "log" in sc and y_min > 0 and y_max > 0 and yv > 0:
            lo, hi = math.log10(y_min), math.log10(y_max)
            frac = (math.log10(yv) - lo) / max(1e-12, (hi - lo))
        else:
            frac = (yv - y_min) / max(1e-12, (y_max - y_min))
        return my1 - frac * ph

    elems: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
    ]
    if title:
        elems.append(f'  <text x="{(mx0 + mx1) / 2:.1f}" y="30" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" font-weight="bold" fill="#111111">{html.escape(title)}</text>')

    # Gridlines & ticks (5 ticks)
    for k in range(6):
        frac = k / 5.0
        tx = mx0 + frac * pw
        xv = x_min + frac * (x_max - x_min)
        elems.append(f'  <line x1="{tx:.1f}" y1="{my0}" x2="{tx:.1f}" y2="{my1}" stroke="#eeeeee" stroke-width="1"/>')
        elems.append(f'  <line x1="{tx:.1f}" y1="{my1}" x2="{tx:.1f}" y2="{my1 + 5}" stroke="#222222" stroke-width="1.2"/>')
        elems.append(f'  <text x="{tx:.1f}" y="{my1 + 22}" text-anchor="middle" font-family="Arial, sans-serif" font-size="11" fill="#333333">{xv:.3g}</text>')

        ty = my1 - frac * ph
        if "log" in y_scale.lower() and y_min > 0 and y_max > 0:
            yv = 10.0 ** (math.log10(y_min) + frac * (math.log10(y_max) - math.log10(y_min)))
        elif "ratio" in y_scale.lower():
            yv = frac
        else:
            yv = y_min + frac * (y_max - y_min)
        elems.append(f'  <line x1="{mx0}" y1="{ty:.1f}" x2="{mx1}" y2="{ty:.1f}" stroke="#eeeeee" stroke-width="1"/>')
        elems.append(f'  <line x1="{mx0 - 5}" y1="{ty:.1f}" x2="{mx0}" y2="{ty:.1f}" stroke="#222222" stroke-width="1.2"/>')
        elems.append(f'  <text x="{mx0 - 10}" y="{ty + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="11" fill="#333333">{yv:.3g}</text>')

    # Axes box
    elems.append(f'  <rect x="{mx0}" y="{my0}" width="{pw}" height="{ph}" fill="none" stroke="#222222" stroke-width="1.5"/>')
    elems.append(f'  <text x="{(mx0 + mx1) / 2:.1f}" y="{H - 22}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#111111">{html.escape(x_label)}</text>')
    elems.append(f'  <text x="24" y="{(my0 + my1) / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#111111" transform="rotate(-90 24 {(my0 + my1) / 2:.1f})">{html.escape(y_label)}</text>')

    # Series primitives
    is_bar = "bar" in chart_type.lower()
    for s_idx, s in enumerate(series_data):
        col = s["color_hex"]
        pts = s["points"]
        if is_bar:
            bw = max(6.0, min(28.0, pw / max(8, len(pts) * max(1, len(series_data)) * 1.5)))
            for xv, yv in pts:
                sx, sy = map_x(xv) - bw / 2.0, map_y(yv)
                bh = max(1.0, my1 - sy)
                elems.append(f'  <rect x="{sx:.1f}" y="{sy:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{col}" fill-opacity="0.85"/>')
        elif pts:
            p_str = " ".join(f"{map_x(xv):.1f},{map_y(yv):.1f}" for xv, yv in pts)
            elems.append(f'  <polyline fill="none" stroke="{col}" stroke-width="2.2" points="{p_str}"/>')

    # Editable legend
    lx, ly = mx1 - 150, my0 + 16
    for idx, s in enumerate(series_data):
        yy = ly + idx * 20
        elems.append(f'  <line x1="{lx}" y1="{yy}" x2="{lx + 22}" y2="{yy}" stroke="{s["color_hex"]}" stroke-width="2.5"/>')
        elems.append(f'  <text x="{lx + 28}" y="{yy + 4}" font-family="Arial, sans-serif" font-size="12" fill="#111111">{html.escape(s["name"])}</text>')

    elems.append("</svg>")
    out_svg.write_text("\n".join(elems) + "\n", encoding="utf-8")


def digitize(img_path: Path, meta_path: Path, out_dir: Path) -> Dict[str, Any]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    meta = json.loads(meta_path.read_text(encoding="utf-8", errors="replace"))
    im = Image.open(img_path).convert("RGB")
    px = im.load()

    box = _detect_plot_box(px, im.width, im.height)
    x_min = float(meta.get("x_min", (meta.get("x_range") or [0, 10])[0]))
    x_max = float(meta.get("x_max", (meta.get("x_range") or [0, 10])[1]))
    y_min = float(meta.get("y_min", (meta.get("y_range") or [0, 1])[0]))
    y_max = float(meta.get("y_max", (meta.get("y_range") or [0, 1])[1]))
    y_scale = str(meta.get("y_scale") or meta.get("y_type") or "linear")
    chart_type = str(meta.get("chart_type") or meta.get("plot_type") or "line")
    x_label = str(meta.get("x_label") or meta.get("xlabel") or "X")
    y_label = str(meta.get("y_label") or meta.get("ylabel") or "Y")
    title = str(meta.get("title") or "")

    raw_series = meta.get("series") or [{"name": "series_1", "color": "#1f77b4"}]
    series_data: List[Dict[str, Any]] = []
    csv_rows: List[Tuple[str, float, float]] = []

    for s in raw_series:
        sname = str(s.get("name") or s.get("label") or "series")
        rgb = _parse_color(s.get("color"))
        pts = _extract_series(px, box, x_min, x_max, y_min, y_max, y_scale, chart_type, rgb)
        series_data.append({"name": sname, "color_hex": _color_hex(rgb), "points": pts})
        for xv, yv in pts:
            csv_rows.append((sname, xv, yv))

    csv_path = out_dir / "data.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["series", "x", "y"])
        for row in csv_rows:
            w.writerow(row)

    svg_path = out_dir / "figure.svg"
    _render_svg(svg_path, series_data, x_min, x_max, y_min, y_max, y_scale, x_label, y_label, title, chart_type)

    res = {
        "case_id": meta.get("case_id") or "",
        "result": {
            "csv_file": "data.csv",
            "svg_file": "figure.svg",
            "plot_box_px": list(box),
            "series_counts": {s["name"]: len(s["points"]) for s in series_data},
        },
        "evidence": [f"Digitized {len(csv_rows)} points across {len(series_data)} series from {img_path.name} into data.csv and vector figure.svg."],
        "status": "success" if csv_rows else "partial",
        "uncertainties": [] if csv_rows else ["No matching series pixels detected; verify meta.json colors."],
    }
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return res


def main() -> int:
    if len(sys.argv) < 4:
        print("Usage: digitize.py <image_path> <meta.json> <output_dir>", file=sys.stderr)
        return 2
    res = digitize(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
