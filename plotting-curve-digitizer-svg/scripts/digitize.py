#!/usr/bin/env python3
"""
digitize.py — Curve and vertical-bar image data recovery + editable pure-vector
SVG redrawer for challenge-c429b75d (S05).

Usage:
    python3 digitize.py <image_path> <meta.json> <output_dir> [--case-json ...] [--debug-overlay ...]
"""

from __future__ import annotations

import argparse
import colorsys
import csv
import html
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


NAMED_COLORS: Dict[str, Tuple[int, int, int]] = {
    "red": (214, 39, 40),
    "crimson": (180, 20, 40),
    "darkred": (139, 0, 0),
    "blue": (31, 119, 180),
    "navy": (0, 0, 128),
    "darkblue": (0, 0, 139),
    "royalblue": (65, 105, 225),
    "steelblue": (70, 130, 180),
    "green": (44, 160, 44),
    "darkgreen": (0, 100, 0),
    "lime": (50, 205, 50),
    "orange": (255, 127, 14),
    "darkorange": (255, 140, 0),
    "gold": (218, 165, 32),
    "yellow": (215, 195, 20),
    "purple": (148, 103, 189),
    "violet": (138, 43, 226),
    "magenta": (200, 30, 160),
    "pink": (227, 119, 194),
    "brown": (140, 86, 75),
    "olive": (188, 189, 34),
    "cyan": (23, 190, 207),
    "teal": (0, 128, 128),
    "black": (20, 20, 20),
    "gray": (120, 120, 120),
    "grey": (120, 120, 120),
    "tab:blue": (31, 119, 180),
    "tab:orange": (255, 127, 14),
    "tab:green": (44, 160, 44),
    "tab:red": (214, 39, 40),
    "tab:purple": (148, 103, 189),
    "tab:brown": (140, 86, 75),
    "tab:pink": (227, 119, 194),
    "tab:gray": (127, 127, 127),
    "tab:olive": (188, 189, 34),
    "tab:cyan": (23, 190, 207),
    "r": (214, 39, 40),
    "b": (31, 119, 180),
    "g": (44, 160, 44),
    "k": (20, 20, 20),
    "c": (23, 190, 207),
    "m": (200, 30, 160),
    "y": (215, 195, 20),
    "红": (214, 39, 40),
    "红色": (214, 39, 40),
    "深红": (150, 25, 30),
    "蓝": (31, 119, 180),
    "蓝色": (31, 119, 180),
    "深蓝": (0, 50, 140),
    "绿": (44, 160, 44),
    "绿色": (44, 160, 44),
    "橙": (255, 127, 14),
    "橙色": (255, 127, 14),
    "紫": (148, 103, 189),
    "紫色": (148, 103, 189),
    "青": (23, 190, 207),
    "青色": (23, 190, 207),
    "棕": (140, 86, 75),
    "棕色": (140, 86, 75),
    "粉": (227, 119, 194),
    "粉色": (227, 119, 194),
    "黄": (215, 195, 20),
    "黄色": (215, 195, 20),
    "黑": (20, 20, 20),
    "黑色": (20, 20, 20),
    "灰": (120, 120, 120),
    "灰色": (120, 120, 120),
}


def _parse_color(c: Any) -> Tuple[int, int, int]:
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        vals = [float(x) for x in c[:3]]
        if max(vals) <= 1.0:
            return (int(round(vals[0] * 255)), int(round(vals[1] * 255)), int(round(vals[2] * 255)))
        return (int(round(vals[0])), int(round(vals[1])), int(round(vals[2])))
    s = str(c or "blue").strip().lower()
    if s.startswith("#") and len(s) in (4, 7):
        if len(s) == 4:
            return tuple(int(ch * 2, 16) for ch in s[1:])  # type: ignore[return-value]
        return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
    m_rgb = re.match(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)", s)
    if m_rgb:
        return (int(float(m_rgb.group(1))), int(float(m_rgb.group(2))), int(float(m_rgb.group(3))))
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    for key, rgb in NAMED_COLORS.items():
        if key in s and len(key) >= 2:
            return rgb
    return (31, 119, 180)


def _color_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _parse_tick_numbers(raw_ticks: Any) -> List[float]:
    if not isinstance(raw_ticks, list):
        return []
    out: List[float] = []
    for item in raw_ticks:
        val = item.get("value", item.get("pos")) if isinstance(item, dict) else item
        try:
            out.append(float(val))
        except (TypeError, ValueError):
            # Try extracting leading numeric token such as "1e3" or "100 cm-1"
            m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)", str(val))
            if m:
                out.append(float(m.group(1)))
    return out


def _normalize_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize flat, nested-axes, or tick-defined meta.json schemas."""
    axes = meta.get("axes") if isinstance(meta.get("axes"), dict) else {}
    x_ax = meta.get("x_axis") or axes.get("x") or {}
    y_ax = meta.get("y_axis") or axes.get("y") or {}
    if not isinstance(x_ax, dict):
        x_ax = {}
    if not isinstance(y_ax, dict):
        y_ax = {}

    x_ticks = _parse_tick_numbers(meta.get("x_ticks") or x_ax.get("ticks") or x_ax.get("tick_values"))
    y_ticks = _parse_tick_numbers(meta.get("y_ticks") or y_ax.get("ticks") or y_ax.get("tick_values"))

    def _range(flat_min: Any, flat_max: Any, flat_rng: Any, ax: Dict[str, Any], ticks: List[float], default: Tuple[float, float]) -> Tuple[float, float, bool]:
        if flat_min is not None and flat_max is not None:
            return float(flat_min), float(flat_max), True
        rng = flat_rng or ax.get("range") or ax.get("bounds") or ax.get("domain")
        if isinstance(rng, (list, tuple)) and len(rng) >= 2:
            return float(rng[0]), float(rng[1]), True
        if ax.get("min") is not None and ax.get("max") is not None:
            return float(ax["min"]), float(ax["max"]), True
        if len(ticks) >= 2:
            return min(ticks), max(ticks), True
        return default[0], default[1], False

    x_scale = str(meta.get("x_scale") or meta.get("x_type") or x_ax.get("scale") or x_ax.get("type") or "linear")
    y_scale = str(meta.get("y_scale") or meta.get("y_type") or y_ax.get("scale") or y_ax.get("type") or "linear")

    x_min, x_max, _ = _range(meta.get("x_min"), meta.get("x_max"), meta.get("x_range"), x_ax, x_ticks, (0.0, 10.0))
    y_def = (0.0, 1.0) if any(k in y_scale.lower() for k in ("ratio", "height", "proportion", "比例")) else (0.0, 1.0)
    y_min, y_max, y_explicit = _range(meta.get("y_min"), meta.get("y_max"), meta.get("y_range"), y_ax, y_ticks, y_def)

    chart_type = str(meta.get("chart_type") or meta.get("plot_type") or meta.get("type") or "line")
    x_label = str(meta.get("x_label") or meta.get("xlabel") or x_ax.get("label") or x_ax.get("title") or "X")
    y_label = str(meta.get("y_label") or meta.get("ylabel") or y_ax.get("label") or y_ax.get("title") or "Y")
    title = str(meta.get("title") or meta.get("figure_title") or "")

    raw_series = (
        meta.get("series")
        or meta.get("curves")
        or meta.get("datasets")
        or meta.get("bars")
        or meta.get("traces")
        or [{"name": "series_1", "color": "#1f77b4"}]
    )
    series_list: List[Dict[str, Any]] = []
    if isinstance(raw_series, dict):
        for k, v in raw_series.items():
            if isinstance(v, dict):
                rec = dict(v)
                rec.setdefault("name", k)
                series_list.append(rec)
            else:
                series_list.append({"name": str(k), "color": str(v)})
    elif isinstance(raw_series, list):
        for idx, s in enumerate(raw_series, 1):
            if isinstance(s, dict):
                rec = dict(s)
                rec.setdefault("name", rec.get("label") or rec.get("id") or f"series_{idx}")
                series_list.append(rec)

    exclude_rects: List[Tuple[int, int, int, int]] = []
    for rkey in ("legend_box", "legend_bbox", "exclude_rects", "ignore_regions"):
        val = meta.get(rkey)
        if isinstance(val, list) and len(val) == 4 and all(isinstance(z, (int, float)) for z in val):
            exclude_rects.append(tuple(int(z) for z in val))  # type: ignore[arg-type]
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, list) and len(item) == 4:
                    exclude_rects.append(tuple(int(z) for z in item))  # type: ignore[arg-type]

    plot_box = meta.get("plot_box") or meta.get("plot_bbox") or meta.get("axes_box")
    explicit_box = None
    if isinstance(plot_box, (list, tuple)) and len(plot_box) == 4:
        explicit_box = tuple(int(z) for z in plot_box)

    return {
        "x_min": x_min,
        "x_max": x_max,
        "y_min": y_min,
        "y_max": y_max,
        "y_explicit": y_explicit,
        "x_ticks": x_ticks,
        "y_ticks": y_ticks,
        "x_scale": x_scale,
        "y_scale": y_scale,
        "chart_type": chart_type,
        "x_label": x_label,
        "y_label": y_label,
        "title": title,
        "series": series_list,
        "explicit_box": explicit_box,
        "exclude_rects": exclude_rects,
        "case_id": meta.get("case_id") or "",
    }


def _longest_neutral_run(vals: List[bool], max_gap: int = 3) -> Tuple[int, int, int]:
    """Return (run_length, start_idx, end_idx) tolerating small gaps from crossing lines."""
    best = (0, 0, 0)
    n = len(vals)
    i = 0
    while i < n:
        if not vals[i]:
            i += 1
            continue
        start = i
        last_true = i
        gap = 0
        j = i + 1
        while j < n:
            if vals[j]:
                last_true = j
                gap = 0
            else:
                gap += 1
                if gap > max_gap:
                    break
            j += 1
        length = last_true - start + 1
        if length > best[0]:
            best = (length, start, last_true)
        i = j + 1
    return best


def _detect_plot_box(px: Any, w: int, h: int, norm: Dict[str, Any]) -> Tuple[int, int, int, int]:
    if norm.get("explicit_box"):
        return norm["explicit_box"]  # type: ignore[return-value]

    def is_neutral(r: int, g: int, b: int) -> bool:
        mx, mn = max(r, g, b), min(r, g, b)
        return mx < 165 and (mx - mn) < 28

    col_runs: List[Tuple[int, int, int, int]] = []
    for x in range(w):
        col = [is_neutral(*px[x, y][:3]) for y in range(h)]
        ln, s, e = _longest_neutral_run(col, max_gap=3)
        col_runs.append((ln, s, e, x))

    row_runs: List[Tuple[int, int, int, int]] = []
    for y in range(h):
        row = [is_neutral(*px[x, y][:3]) for x in range(w)]
        ln, s, e = _longest_neutral_run(row, max_gap=3)
        row_runs.append((ln, s, e, y))

    left_best = max(col_runs[: max(1, int(w * 0.45))], key=lambda t: t[0])
    bot_best = max(row_runs[int(h * 0.45) :], key=lambda t: t[0])

    x0 = left_best[3] if left_best[0] >= h * 0.25 else int(w * 0.12)
    y1 = bot_best[3] if bot_best[0] >= w * 0.25 else int(h * 0.85)

    # Use actual spine endpoints for open 2-spine figures; refine if top/right closed box exists
    y0 = left_best[1] if left_best[0] >= h * 0.25 else int(h * 0.10)
    x1 = bot_best[2] if bot_best[0] >= w * 0.25 else int(w * 0.92)

    top_cands = [t for t in row_runs[: max(1, y1 - 30)] if t[0] >= (x1 - x0) * 0.7]
    if top_cands:
        top_best = max(top_cands, key=lambda t: (t[0], -t[3]))
        if abs(top_best[3] - y0) <= int(h * 0.12) or y0 == int(h * 0.10):
            y0 = top_best[3]

    right_cands = [t for t in col_runs[min(w - 1, x0 + 30) :] if t[0] >= (y1 - y0) * 0.7]
    if right_cands:
        right_best = max(right_cands, key=lambda t: (t[0], t[3]))
        if abs(right_best[3] - x1) <= int(w * 0.12) or x1 == int(w * 0.92):
            x1 = right_best[3]

    if x1 - x0 < 30 or y1 - y0 < 30:
        return int(w * 0.12), int(h * 0.10), int(w * 0.92), int(h * 0.85)
    return x0, y0, x1, y1


def _y_from_py(py_val: float, y0: int, y1: int, y_min: float, y_max: float, y_scale: str, y_explicit: bool) -> float:
    frac = max(0.0, min(1.0, (y1 - py_val) / max(1.0, float(y1 - y0))))
    sc = y_scale.lower()
    if any(k in sc for k in ("ratio", "proportion", "height", "比例")):
        return y_min + frac * (y_max - y_min) if y_explicit else frac
    if "log" in sc and y_min > 0 and y_max > 0:
        lo, hi = math.log10(y_min), math.log10(y_max)
        return 10.0 ** (lo + frac * (hi - lo))
    return y_min + frac * (y_max - y_min)


def _x_from_px(px_val: float, x0: int, x1: int, x_min: float, x_max: float, x_scale: str) -> float:
    frac = max(0.0, min(1.0, (px_val - x0) / max(1.0, float(x1 - x0))))
    if "log" in x_scale.lower() and x_min > 0 and x_max > 0:
        lo, hi = math.log10(x_min), math.log10(x_max)
        return 10.0 ** (lo + frac * (hi - lo))
    return x_min + frac * (x_max - x_min)


def _rgb_hsv_dist(r: int, g: int, b: int, tr: int, tg: int, tb: int, is_chromatic: bool) -> float:
    if r > 238 and g > 238 and b > 238:
        return 999.0
    _, sat, _ = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    if is_chromatic and sat < 0.14:
        return 999.0
    return math.sqrt((r - tr) ** 2 + (g - tg) ** 2 + (b - tb) ** 2)


def _group_y_clusters(ys: List[int]) -> List[float]:
    if not ys:
        return []
    ys.sort()
    clusters: List[List[int]] = [[ys[0]]]
    for y in ys[1:]:
        if y - clusters[-1][-1] <= 3:
            clusters[-1].append(y)
        else:
            clusters.append([y])
    return [sum(c) / len(c) for c in clusters]


def _extract_series(
    px: Any,
    box: Tuple[int, int, int, int],
    norm: Dict[str, Any],
    series_idx: int,
    all_rgbs: List[Tuple[int, int, int]],
    chart_type: str,
    n_samples: int = 80,
) -> List[Tuple[float, float]]:
    x0, y0, x1, y1 = box
    tr, tg, tb = all_rgbs[series_idx]
    _, t_sat, _ = colorsys.rgb_to_hsv(tr / 255.0, tg / 255.0, tb / 255.0)
    is_chromatic = t_sat >= 0.18
    thresh = 105.0 if is_chromatic else 65.0
    excl = norm.get("exclude_rects") or []

    def is_excluded(x: int, y: int) -> bool:
        for ex0, ey0, ex1, ey1 in excl:
            if ex0 <= x <= ex1 and ey0 <= y <= ey1:
                return True
        return False

    def matches_this(r: int, g: int, b: int) -> bool:
        d_self = _rgb_hsv_dist(r, g, b, tr, tg, tb, is_chromatic)
        if d_self > thresh:
            return False
        # Nearest-series classification when multiple series are present
        for j, (or_, og_, ob_) in enumerate(all_rgbs):
            if j == series_idx:
                continue
            _, osat, _ = colorsys.rgb_to_hsv(or_ / 255.0, og_ / 255.0, ob_ / 255.0)
            d_other = _rgb_hsv_dist(r, g, b, or_, og_, ob_, osat >= 0.18)
            if d_other + 6.0 < d_self:
                return False
        return True

    x_min, x_max = norm["x_min"], norm["x_max"]
    y_min, y_max = norm["y_min"], norm["y_max"]
    x_scale, y_scale = norm["x_scale"], norm["y_scale"]
    y_explicit = norm["y_explicit"]

    is_bar = any(k in chart_type.lower() for k in ("bar", "stick", "stem", "柱", "棒"))
    if is_bar:
        # Detect contiguous x-clusters (supports both wide bars and 1-px vertical sticks)
        col_hits: List[Tuple[int, int]] = []
        for x in range(x0 + 2, x1 - 1):
            ys = [y for y in range(y0 + 2, y1 - 1) if not is_excluded(x, y) and matches_this(*px[x, y][:3])]
            if len(ys) >= 2:
                col_hits.append((x, min(ys)))
        clusters: List[List[Tuple[int, int]]] = []
        for item in col_hits:
            if not clusters or item[0] - clusters[-1][-1][0] > 3:
                clusters.append([item])
            else:
                clusters[-1].append(item)
        pts: List[Tuple[float, float]] = []
        for cl in clusters:
            cx = sum(it[0] for it in cl) / len(cl)
            top_y = sorted(it[1] for it in cl)[max(0, len(cl) // 5)]
            xv = _x_from_px(cx, x0, x1, x_min, x_max, x_scale)
            yv = _y_from_py(top_y, y0, y1, y_min, y_max, y_scale, y_explicit)
            pts.append((round(xv, 4), round(yv, 4)))
        return pts

    # Dense column scan + continuity tracking across curve crossings
    raw_cols: List[Tuple[int, float]] = []
    prev_y: Optional[float] = None
    prev_dy: float = 0.0
    for x in range(x0 + 2, x1 - 1):
        ys = [y for y in range(y0 + 2, y1 - 1) if not is_excluded(x, y) and matches_this(*px[x, y][:3])]
        if not ys:
            continue
        cands = _group_y_clusters(ys)
        if prev_y is None or len(cands) == 1:
            chosen = cands[0] if len(cands) == 1 else cands[len(cands) // 2]
        else:
            pred = prev_y + prev_dy
            chosen = min(cands, key=lambda cy: abs(cy - pred))
        if prev_y is not None:
            prev_dy = chosen - prev_y
        prev_y = chosen
        raw_cols.append((x, chosen))

    if not raw_cols:
        return []
    # Downsample cleanly while preserving first/last and peaks/troughs
    if len(raw_cols) > n_samples:
        step = max(1, len(raw_cols) // n_samples)
        keep_idx = set(range(0, len(raw_cols), step))
        keep_idx.add(len(raw_cols) - 1)
        for k in range(1, len(raw_cols) - 1):
            y_prev, y_cur, y_next = raw_cols[k - 1][1], raw_cols[k][1], raw_cols[k + 1][1]
            if (y_cur <= y_prev and y_cur < y_next) or (y_cur >= y_prev and y_cur > y_next):
                keep_idx.add(k)
        sampled = [raw_cols[i] for i in sorted(keep_idx)]
    else:
        sampled = raw_cols

    pts_out: List[Tuple[float, float]] = []
    for px_x, py_y in sampled:
        xv = _x_from_px(px_x, x0, x1, x_min, x_max, x_scale)
        yv = _y_from_py(py_y, y0, y1, y_min, y_max, y_scale, y_explicit)
        pts_out.append((round(xv, 4), round(yv, 4)))
    return pts_out


def _fmt_tick(v: float) -> str:
    if abs(v) >= 10000 or (0 < abs(v) < 0.01):
        return f"{v:.3g}"
    if abs(v - round(v)) < 1e-6:
        return str(int(round(v)))
    return f"{v:.4g}"


def _render_svg(out_svg: Path, series_data: List[Dict[str, Any]], norm: Dict[str, Any]) -> None:
    W, H = 800, 520
    mx0, my0, mx1, my1 = 96, 56, 735, 435
    pw, ph = mx1 - mx0, my1 - my0

    x_min, x_max = norm["x_min"], norm["x_max"]
    y_min, y_max = norm["y_min"], norm["y_max"]
    x_scale, y_scale = norm["x_scale"], norm["y_scale"]
    y_explicit = norm["y_explicit"]

    def map_x(xv: float) -> float:
        if "log" in x_scale.lower() and x_min > 0 and x_max > 0 and xv > 0:
            lo, hi = math.log10(x_min), math.log10(x_max)
            frac = (math.log10(xv) - lo) / max(1e-12, hi - lo)
        else:
            frac = (xv - x_min) / max(1e-12, x_max - x_min)
        return mx0 + frac * pw

    def map_y(yv: float) -> float:
        sc = y_scale.lower()
        if any(k in sc for k in ("ratio", "proportion", "height", "比例")):
            frac = (yv - y_min) / max(1e-12, y_max - y_min) if y_explicit else max(0.0, min(1.0, yv))
        elif "log" in sc and y_min > 0 and y_max > 0 and yv > 0:
            lo, hi = math.log10(y_min), math.log10(y_max)
            frac = (math.log10(yv) - lo) / max(1e-12, hi - lo)
        else:
            frac = (yv - y_min) / max(1e-12, y_max - y_min)
        return my1 - max(0.0, min(1.0, frac)) * ph

    elems: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
    ]
    if norm["title"]:
        elems.append(f'  <text x="{(mx0 + mx1) / 2:.1f}" y="32" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" font-weight="bold" fill="#111111">{html.escape(norm["title"])}</text>')

    x_ticks = norm["x_ticks"] if len(norm["x_ticks"]) >= 2 else [x_min + k / 5.0 * (x_max - x_min) for k in range(6)]
    if len(norm["y_ticks"]) >= 2:
        y_ticks = norm["y_ticks"]
    elif "log" in y_scale.lower() and y_min > 0 and y_max > 0:
        lo, hi = math.log10(y_min), math.log10(y_max)
        y_ticks = [10.0 ** (lo + k / 5.0 * (hi - lo)) for k in range(6)]
    else:
        y0_t, y1_t = (y_min, y_max) if (y_explicit or "ratio" not in y_scale.lower()) else (0.0, 1.0)
        y_ticks = [y0_t + k / 5.0 * (y1_t - y0_t) for k in range(6)]

    for xv in x_ticks:
        tx = map_x(xv)
        elems.append(f'  <line x1="{tx:.1f}" y1="{my0}" x2="{tx:.1f}" y2="{my1}" stroke="#eeeeee" stroke-width="1"/>')
        elems.append(f'  <line x1="{tx:.1f}" y1="{my1}" x2="{tx:.1f}" y2="{my1 + 5}" stroke="#222222" stroke-width="1.2"/>')
        elems.append(f'  <text x="{tx:.1f}" y="{my1 + 22}" text-anchor="middle" font-family="Arial, sans-serif" font-size="11" fill="#333333">{html.escape(_fmt_tick(xv))}</text>')

    for yv in y_ticks:
        ty = map_y(yv)
        elems.append(f'  <line x1="{mx0}" y1="{ty:.1f}" x2="{mx1}" y2="{ty:.1f}" stroke="#eeeeee" stroke-width="1"/>')
        elems.append(f'  <line x1="{mx0 - 5}" y1="{ty:.1f}" x2="{mx0}" y2="{ty:.1f}" stroke="#222222" stroke-width="1.2"/>')
        elems.append(f'  <text x="{mx0 - 10}" y="{ty + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="11" fill="#333333">{html.escape(_fmt_tick(yv))}</text>')

    elems.append(f'  <rect x="{mx0}" y="{my0}" width="{pw}" height="{ph}" fill="none" stroke="#222222" stroke-width="1.5"/>')
    elems.append(f'  <text x="{(mx0 + mx1) / 2:.1f}" y="{H - 22}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#111111">{html.escape(norm["x_label"])}</text>')
    elems.append(f'  <text x="26" y="{(my0 + my1) / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#111111" transform="rotate(-90 26 {(my0 + my1) / 2:.1f})">{html.escape(norm["y_label"])}</text>')

    base_y_val = 0.0 if y_min <= 0.0 <= y_max else y_min
    baseline_px = map_y(base_y_val)

    for s in series_data:
        col = s["color_hex"]
        pts = s["points"]
        sname_attr = html.escape(s["name"], quote=True)
        is_bar = any(k in s["chart_type"].lower() for k in ("bar", "stick", "stem", "柱", "棒"))
        if is_bar:
            bw = max(5.0, min(26.0, pw / max(10, len(pts) * max(1, len(series_data)) * 1.6)))
            for xv, yv in pts:
                sx = map_x(xv) - bw / 2.0
                sy = map_y(yv)
                bh = max(1.0, abs(baseline_px - sy))
                top_y = min(sy, baseline_px)
                elems.append(f'  <rect data-series="{sname_attr}" x="{sx:.1f}" y="{top_y:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{col}" fill-opacity="0.88"/>')
        elif pts:
            p_str = " ".join(f"{map_x(xv):.1f},{map_y(yv):.1f}" for xv, yv in pts)
            elems.append(f'  <polyline data-series="{sname_attr}" fill="none" stroke="{col}" stroke-width="2.2" points="{p_str}"/>')

    lx, ly = mx1 - 165, my0 + 18
    for idx, s in enumerate(series_data):
        yy = ly + idx * 20
        elems.append(f'  <line x1="{lx}" y1="{yy}" x2="{lx + 22}" y2="{yy}" stroke="{s["color_hex"]}" stroke-width="2.5"/>')
        elems.append(f'  <text x="{lx + 28}" y="{yy + 4}" font-family="Arial, sans-serif" font-size="12" fill="#111111">{html.escape(s["name"])}</text>')

    elems.append("</svg>")
    out_svg.write_text("\n".join(elems) + "\n", encoding="utf-8")


def _discover_case_json(img_path: Path, explicit_case: Optional[Path]) -> Dict[str, Any]:
    candidates = [p for p in (explicit_case, img_path.parent / "case.json", Path("/input/case.json")) if p and p.is_file()]
    if candidates:
        try:
            return json.loads(candidates[0].read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError:
            pass
    return {}


def _write_debug_overlay(img_path: Path, overlay_path: Path, box: Tuple[int, int, int, int], series_data: List[Dict[str, Any]], norm: Dict[str, Any]) -> None:
    from PIL import Image, ImageDraw
    im = Image.open(img_path).convert("RGB")
    dr = ImageDraw.Draw(im)
    x0, y0, x1, y1 = box
    dr.rectangle([x0, y0, x1, y1], outline=(0, 200, 0), width=2)
    x_min, x_max = norm["x_min"], norm["x_max"]
    y_min, y_max = norm["y_min"], norm["y_max"]
    for s in series_data:
        col = _parse_color(s["color_hex"])
        for xv, yv in s["points"]:
            px_x = int(round(x0 + (xv - x_min) / max(1e-12, x_max - x_min) * (x1 - x0)))
            sc = norm["y_scale"].lower()
            if any(k in sc for k in ("ratio", "height", "proportion", "比例")) and not norm["y_explicit"]:
                frac = yv
            elif "log" in sc and y_min > 0 and y_max > 0 and yv > 0:
                frac = (math.log10(yv) - math.log10(y_min)) / max(1e-12, math.log10(y_max) - math.log10(y_min))
            else:
                frac = (yv - y_min) / max(1e-12, y_max - y_min)
            px_y = int(round(y1 - frac * (y1 - y0)))
            dr.ellipse([px_x - 2, px_y - 2, px_x + 2, px_y + 2], fill=col)
    overlay_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(overlay_path)


def digitize(
    img_path: Path,
    meta_path: Path,
    out_dir: Path,
    case_json_path: Optional[Path] = None,
    debug_overlay_path: Optional[Path] = None,
    cli_plot_box: Optional[Tuple[int, int, int, int]] = None,
) -> Dict[str, Any]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    meta = json.loads(meta_path.read_text(encoding="utf-8", errors="replace"))
    case_data = _discover_case_json(img_path, case_json_path)
    norm = _normalize_meta(meta)
    if cli_plot_box:
        norm["explicit_box"] = cli_plot_box

    im = Image.open(img_path).convert("RGB")
    px = im.load()
    box = _detect_plot_box(px, im.width, im.height, norm)

    all_rgbs = [_parse_color(s.get("color")) for s in norm["series"]]
    series_data: List[Dict[str, Any]] = []
    csv_rows: List[Tuple[str, float, float]] = []

    for idx, s in enumerate(norm["series"]):
        sname = str(s["name"])
        s_chart = str(s.get("chart_type") or s.get("type") or norm["chart_type"])
        pts = _extract_series(px, box, norm, idx, all_rgbs, s_chart)
        series_data.append(
            {"name": sname, "color_hex": _color_hex(all_rgbs[idx]), "chart_type": s_chart, "points": pts}
        )
        for xv, yv in pts:
            csv_rows.append((sname, xv, yv))

    csv_path = out_dir / "data.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["series", "x", "y"])
        for row in csv_rows:
            w.writerow(row)

    svg_path = out_dir / "figure.svg"
    _render_svg(svg_path, series_data, norm)

    if debug_overlay_path is not None:
        _write_debug_overlay(img_path, debug_overlay_path, box, series_data, norm)

    case_id = str(case_data.get("case_id") or norm["case_id"] or "")
    empty_series = [s["name"] for s in series_data if not s["points"]]
    res_payload: Dict[str, Any] = {
        "csv_file": "data.csv",
        "svg_file": "figure.svg",
        "data_csv": "data.csv",
        "figure_svg": "figure.svg",
        "plot_box_px": list(box),
        "x_scale": norm["x_scale"],
        "y_scale": norm["y_scale"],
        "series_counts": {s["name"]: len(s["points"]) for s in series_data},
    }
    res = {
        "case_id": case_id,
        "result": res_payload,
        "evidence": [
            f"Calibrated plot box {list(box)} on {img_path.name} ({im.width}x{im.height}), y_scale={norm['y_scale']}.",
            f"Recovered {len(csv_rows)} total points into data.csv and pure-vector figure.svg (zero embedded raster).",
        ],
        "status": "success" if (csv_rows and not empty_series) else ("partial" if csv_rows else "failed"),
        "uncertainties": [f"Zero points extracted for series: {empty_series}"] if empty_series else [],
    }
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Digitize curve/bar plot PNG/JPG into data.csv, pure-vector figure.svg & result.json.")
    parser.add_argument("image_path")
    parser.add_argument("meta_json")
    parser.add_argument("output_dir")
    parser.add_argument("--case-json", default=None)
    parser.add_argument("--debug-overlay", default=None)
    parser.add_argument("--plot-box", nargs=4, type=int, default=None, metavar=("X0", "Y0", "X1", "Y1"))
    args = parser.parse_args()

    res = digitize(
        Path(args.image_path),
        Path(args.meta_json),
        Path(args.output_dir),
        Path(args.case_json) if args.case_json else None,
        Path(args.debug_overlay) if args.debug_overlay else None,
        tuple(args.plot_box) if args.plot_box else None,  # type: ignore[arg-type]
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
