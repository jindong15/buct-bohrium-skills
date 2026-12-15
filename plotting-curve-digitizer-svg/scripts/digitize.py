#!/usr/bin/env python3
"""
digitize.py — Curve and vertical-bar/stick image data recovery + editable
pure-vector SVG redrawer for challenge-c429b75d (S05, v3).

Key v3 capabilities:
  - Robust open/closed plot-box detection (immune to gray gridlines)
  - Outward/inward tick-mark detection + least-squares sub-pixel axis calibration
    (handles Matplotlib margins/inset ticks and reversed axes such as FTIR)
  - Automatic interior legend-box & gray-gridline detection/masking
  - Two-stage adaptive empirical RGB/HSV color calibration per series
  - Crossing-aware curve tracking + isolated spike filtering + thin-stick/bar separation
  - Pure-vector editable figure.svg (zero embedded <image>) + data.csv + result.json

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
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


NAMED_COLORS: Dict[str, Tuple[int, int, int]] = {
    "red": (214, 39, 40),
    "crimson": (180, 20, 40),
    "darkred": (139, 0, 0),
    "firebrick": (178, 34, 34),
    "blue": (31, 119, 180),
    "navy": (0, 0, 128),
    "darkblue": (0, 0, 139),
    "royalblue": (65, 105, 225),
    "steelblue": (70, 130, 180),
    "dodgerblue": (30, 144, 255),
    "skyblue": (100, 175, 230),
    "green": (44, 160, 44),
    "darkgreen": (0, 100, 0),
    "forestgreen": (34, 139, 34),
    "lime": (50, 205, 50),
    "orange": (255, 127, 14),
    "darkorange": (255, 140, 0),
    "amber": (230, 159, 0),
    "gold": (218, 165, 32),
    "yellow": (215, 195, 20),
    "purple": (148, 103, 189),
    "violet": (138, 43, 226),
    "indigo": (75, 0, 130),
    "magenta": (200, 30, 160),
    "pink": (227, 119, 194),
    "brown": (140, 86, 75),
    "chocolate": (165, 82, 42),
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
    "浅蓝": (100, 175, 230),
    "绿": (44, 160, 44),
    "绿色": (44, 160, 44),
    "深绿": (0, 100, 0),
    "橙": (255, 127, 14),
    "橙色": (255, 127, 14),
    "橘": (255, 127, 14),
    "紫": (148, 103, 189),
    "紫色": (148, 103, 189),
    "青": (23, 190, 207),
    "青色": (23, 190, 207),
    "棕": (140, 86, 75),
    "棕色": (140, 86, 75),
    "褐": (140, 86, 75),
    "粉": (227, 119, 194),
    "粉色": (227, 119, 194),
    "黄": (215, 195, 20),
    "黄色": (215, 195, 20),
    "黑": (20, 20, 20),
    "黑色": (20, 20, 20),
    "灰": (120, 120, 120),
    "灰色": (120, 120, 120),
}


def _parse_color(c: Any, fallback_text: str = "") -> Tuple[int, int, int]:
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        vals = [float(x) for x in c[:3]]
        if max(vals) <= 1.0:
            return (int(round(vals[0] * 255)), int(round(vals[1] * 255)), int(round(vals[2] * 255)))
        return (int(round(vals[0])), int(round(vals[1])), int(round(vals[2])))
    raw = str(c or "").strip().lower()
    for s in (raw, fallback_text.strip().lower()):
        if not s:
            continue
        m_hex = re.search(r"#([0-9a-f]{6}|[0-9a-f]{3})\b", s)
        if m_hex:
            hx = m_hex.group(1)
            if len(hx) == 3:
                return tuple(int(ch * 2, 16) for ch in hx)  # type: ignore[return-value]
            return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))
        m_rgb = re.search(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)", s)
        if m_rgb:
            return (int(float(m_rgb.group(1))), int(float(m_rgb.group(2))), int(float(m_rgb.group(3))))
        if s in NAMED_COLORS:
            return NAMED_COLORS[s]
        for key in sorted(NAMED_COLORS.keys(), key=len, reverse=True):
            if len(key) >= 2 and key in s:
                return NAMED_COLORS[key]
        for key in ("红", "蓝", "绿", "橙", "紫", "青", "棕", "粉", "黄", "黑", "灰"):
            if key in s:
                return NAMED_COLORS[key]
    return (31, 119, 180)


def _color_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _hue_dist(h1: float, h2: float) -> float:
    d = abs(h1 - h2)
    return min(d, 1.0 - d)


def _median(vals: Sequence[float]) -> float:
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return 0.0
    mid = n // 2
    return s[mid] if n % 2 == 1 else 0.5 * (s[mid - 1] + s[mid])


def _parse_tick_numbers(raw_ticks: Any) -> List[float]:
    if not isinstance(raw_ticks, list):
        return []
    out: List[float] = []
    for item in raw_ticks:
        val = item.get("value", item.get("pos", item.get("label"))) if isinstance(item, dict) else item
        try:
            out.append(float(val))
        except (TypeError, ValueError):
            s = str(val or "").strip().replace("−", "-").replace("×10^", "e").replace("10^", "1e")
            m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)", s)
            if m:
                out.append(float(m.group(1)))
    return out


def _normalize_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize flat, nested-axes, or tick-defined meta.json schemas, preserving axis direction."""
    axes = meta.get("axes") if isinstance(meta.get("axes"), dict) else {}
    x_ax = meta.get("x_axis") or axes.get("x") or {}
    y_ax = meta.get("y_axis") or axes.get("y") or {}
    if not isinstance(x_ax, dict):
        x_ax = {}
    if not isinstance(y_ax, dict):
        y_ax = {}

    x_ticks = _parse_tick_numbers(meta.get("x_ticks") or x_ax.get("ticks") or x_ax.get("tick_values"))
    y_ticks = _parse_tick_numbers(meta.get("y_ticks") or y_ax.get("ticks") or y_ax.get("tick_values"))

    def _bounds(
        flat_min: Any,
        flat_max: Any,
        flat_rng: Any,
        ax: Dict[str, Any],
        ticks: List[float],
        default: Tuple[float, float],
    ) -> Tuple[float, float, bool]:
        if flat_min is not None and flat_max is not None:
            return float(flat_min), float(flat_max), True
        rng = flat_rng or ax.get("range") or ax.get("bounds") or ax.get("domain") or ax.get("limits") or ax.get("lim")
        if isinstance(rng, (list, tuple)) and len(rng) >= 2:
            return float(rng[0]), float(rng[1]), True
        if ax.get("min") is not None and ax.get("max") is not None:
            return float(ax["min"]), float(ax["max"]), True
        if len(ticks) >= 2:
            # Preserve exact ordering (supports reversed axes such as FTIR 4000 -> 400)
            return float(ticks[0]), float(ticks[-1]), True
        return default[0], default[1], False

    x_scale = str(meta.get("x_scale") or meta.get("x_type") or x_ax.get("scale") or x_ax.get("type") or "linear")
    y_scale = str(meta.get("y_scale") or meta.get("y_type") or y_ax.get("scale") or y_ax.get("type") or "linear")

    x_left, x_right, x_explicit = _bounds(
        meta.get("x_min"), meta.get("x_max"), meta.get("x_range") or meta.get("xlim"), x_ax, x_ticks, (0.0, 10.0)
    )
    if x_ax.get("inverted") or x_ax.get("reversed") or meta.get("x_inverted"):
        if x_left < x_right:
            x_left, x_right = x_right, x_left

    y_bot, y_top, y_explicit = _bounds(
        meta.get("y_min"), meta.get("y_max"), meta.get("y_range") or meta.get("ylim"), y_ax, y_ticks, (0.0, 1.0)
    )
    if y_ax.get("inverted") or y_ax.get("reversed") or meta.get("y_inverted"):
        if y_bot < y_top:
            y_bot, y_top = y_top, y_bot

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
        "x_left": x_left,
        "x_right": x_right,
        "x_min": min(x_left, x_right),
        "x_max": max(x_left, x_right),
        "x_explicit": x_explicit,
        "y_bot": y_bot,
        "y_top": y_top,
        "y_min": min(y_bot, y_top),
        "y_max": max(y_bot, y_top),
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


def _longest_run(vals: List[bool], max_gap: int = 3) -> Tuple[int, int, int]:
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
    """Detect plot spines robustly, preferring outermost dark axes over interior gray gridlines."""
    if norm.get("explicit_box"):
        return norm["explicit_box"]  # type: ignore[return-value]

    def _scan_with_lum(lum_max: int) -> Optional[Tuple[int, int, int, int]]:
        def is_dark_neutral(r: int, g: int, b: int) -> bool:
            mx, mn = max(r, g, b), min(r, g, b)
            return mx < lum_max and (mx - mn) < 28

        col_runs: List[Tuple[int, int, int, int, float]] = []
        for x in range(w):
            col_flags = []
            lums = []
            for y in range(h):
                r, g, b = px[x, y][:3]
                ok = is_dark_neutral(r, g, b)
                col_flags.append(ok)
                if ok:
                    lums.append((r + g + b) / 3.0)
            ln, s, e = _longest_run(col_flags, max_gap=3)
            mean_lum = sum(lums) / len(lums) if lums else 255.0
            col_runs.append((ln, s, e, x, mean_lum))

        row_runs: List[Tuple[int, int, int, int, float]] = []
        for y in range(h):
            row_flags = []
            lums = []
            for x in range(w):
                r, g, b = px[x, y][:3]
                ok = is_dark_neutral(r, g, b)
                row_flags.append(ok)
                if ok:
                    lums.append((r + g + b) / 3.0)
            ln, s, e = _longest_run(row_flags, max_gap=3)
            mean_lum = sum(lums) / len(lums) if lums else 255.0
            row_runs.append((ln, s, e, y, mean_lum))

        left_pool = col_runs[: max(1, int(w * 0.45))]
        bot_pool = row_runs[int(h * 0.45) :]
        max_left = max(t[0] for t in left_pool)
        max_bot = max(t[0] for t in bot_pool)
        if max_left < h * 0.25 or max_bot < w * 0.25:
            return None

        # Pick LEFTMOST among strong left-spine candidates (avoids picking an interior vertical gridline!)
        left_strong = [t for t in left_pool if t[0] >= max_left * 0.90]
        left_best = min(left_strong, key=lambda t: (t[3], t[4]))

        # Pick BOTTOMMOST among strong bottom-spine candidates (avoids picking an interior horizontal gridline!)
        bot_strong = [t for t in bot_pool if t[0] >= max_bot * 0.90]
        bot_best = max(bot_strong, key=lambda t: (t[3], -t[4]))

        x0 = left_best[3]
        y1 = bot_best[3]
        y0 = left_best[1]
        x1 = bot_best[2]

        # Refine top spine if present (pick topmost spanning near [x0, x1])
        top_cands = [t for t in row_runs[: max(1, y1 - 30)] if t[0] >= (x1 - x0) * 0.78 and t[1] <= x0 + 15]
        if top_cands:
            top_best = min(top_cands, key=lambda t: t[3])
            if abs(top_best[3] - y0) <= int(h * 0.14):
                y0 = top_best[3]

        # Refine right spine if present (pick rightmost spanning near [y0, y1])
        right_cands = [t for t in col_runs[min(w - 1, x0 + 30) :] if t[0] >= (y1 - y0) * 0.78 and t[2] >= y1 - 15]
        if right_cands:
            right_best = max(right_cands, key=lambda t: t[3])
            if abs(right_best[3] - x1) <= int(w * 0.14):
                x1 = right_best[3]

        if x1 - x0 < 30 or y1 - y0 < 30:
            return None
        return (x0, y0, x1, y1)

    for lum_thresh in (130, 175, 210):
        res = _scan_with_lum(lum_thresh)
        if res is not None:
            return res
    return int(w * 0.12), int(h * 0.10), int(w * 0.92), int(h * 0.85)


def _cluster_positions(pos: List[int], max_gap: int = 2) -> List[float]:
    if not pos:
        return []
    pos = sorted(pos)
    groups: List[List[int]] = [[pos[0]]]
    for p in pos[1:]:
        if p - groups[-1][-1] <= max_gap:
            groups[-1].append(p)
        else:
            groups.append([p])
    return [sum(g) / len(g) for g in groups]


def _fit_linear_mapping(vals: List[float], pixels: List[float]) -> Optional[Tuple[float, float, float]]:
    """Fit pixel = slope * val + intercept; return (slope, intercept, max_abs_px_err)."""
    n = len(vals)
    if n < 2 or len(pixels) != n:
        return None
    mx = sum(vals) / n
    my = sum(pixels) / n
    sxx = sum((v - mx) ** 2 for v in vals)
    if sxx < 1e-12:
        return None
    slope = sum((v - mx) * (p - my) for v, p in zip(vals, pixels)) / sxx
    intercept = my - slope * mx
    max_err = max(abs((slope * v + intercept) - p) for v, p in zip(vals, pixels))
    return slope, intercept, max_err


def _detect_axis_tick_calibration(
    px: Any, w: int, h: int, box: Tuple[int, int, int, int], norm: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Detect outward/inward tick marks along bottom & left spines and calibrate
    val <-> pixel directly when detected ticks match meta x_ticks / y_ticks.
    Automatically handles Matplotlib default 5% data margins!
    """
    x0, y0, x1, y1 = box
    cal: Dict[str, Any] = {"x_mode": "spine", "y_mode": "spine"}

    def is_tick_dark(r: int, g: int, b: int) -> bool:
        mx, mn = max(r, g, b), min(r, g, b)
        return mx < 165 and (mx - mn) < 30

    # --- X ticks along bottom spine (y1) ---
    x_ticks = norm.get("x_ticks") or []
    if len(x_ticks) >= 2:
        x_tvals = [math.log10(v) for v in x_ticks] if ("log" in norm["x_scale"].lower() and all(v > 0 for v in x_ticks)) else list(x_ticks)
        # Try outward ticks first (below y1), then inward ticks (above y1)
        for dy_range in (range(y1 + 2, min(h, y1 + 9)), range(max(y0 + 2, y1 - 8), max(y0 + 2, y1 - 1))):
            rows = list(dy_range)
            if len(rows) < 2:
                continue
            hit_xs: List[int] = []
            for x in range(max(0, x0 - 2), min(w, x1 + 3)):
                cnt = sum(1 for y in rows if is_tick_dark(*px[x, y][:3]))
                if cnt >= max(2, len(rows) // 2):
                    hit_xs.append(x)
            centers = _cluster_positions(hit_xs, max_gap=2)
            # Filter out tiny noise or double-edges; exact count match gives highest confidence
            if len(centers) == len(x_tvals):
                fit = _fit_linear_mapping(x_tvals, centers)
                if fit and fit[2] <= 3.0 and abs(fit[0]) > 1e-9:
                    cal["x_mode"] = "tick_fit"
                    cal["x_slope"] = fit[0]
                    cal["x_intercept"] = fit[1]
                    cal["x_tick_px"] = [round(c, 2) for c in centers]
                    cal["x_fit_err_px"] = round(fit[2], 3)
                    break

    # --- Y ticks along left spine (x0) ---
    y_ticks = norm.get("y_ticks") or []
    y_sc = norm["y_scale"].lower()
    if len(y_ticks) >= 2 and not any(k in y_sc for k in ("ratio", "proportion", "height", "比例")):
        y_tvals = [math.log10(v) for v in y_ticks] if ("log" in y_sc and all(v > 0 for v in y_ticks)) else list(y_ticks)
        # Bottom-to-top ticks correspond to descending pixel y
        for dx_range in (range(max(0, x0 - 8), max(0, x0 - 1)), range(min(w - 1, x0 + 2), min(w, x0 + 9))):
            cols = list(dx_range)
            if len(cols) < 2:
                continue
            hit_ys: List[int] = []
            for y in range(max(0, y0 - 2), min(h, y1 + 3)):
                cnt = sum(1 for x in cols if is_tick_dark(*px[x, y][:3]))
                if cnt >= max(2, len(cols) // 2):
                    hit_ys.append(y)
            centers = _cluster_positions(hit_ys, max_gap=2)
            if len(centers) == len(y_tvals):
                # Ascending y_ticks map to descending pixel y (bottom -> top)
                ordered_centers = list(reversed(centers)) if y_tvals[-1] > y_tvals[0] else centers
                fit = _fit_linear_mapping(y_tvals, ordered_centers)
                if fit and fit[2] <= 3.0 and abs(fit[0]) > 1e-9:
                    cal["y_mode"] = "tick_fit"
                    cal["y_slope"] = fit[0]
                    cal["y_intercept"] = fit[1]
                    cal["y_tick_px"] = [round(c, 2) for c in ordered_centers]
                    cal["y_fit_err_px"] = round(fit[2], 3)
                    break

    return cal


def _x_from_px(px_val: float, box: Tuple[int, int, int, int], norm: Dict[str, Any], cal: Dict[str, Any]) -> float:
    x0, _, x1, _ = box
    is_log = "log" in norm["x_scale"].lower() and norm["x_left"] > 0 and norm["x_right"] > 0
    if cal.get("x_mode") == "tick_fit":
        tval = (px_val - cal["x_intercept"]) / cal["x_slope"]
        return (10.0 ** tval) if is_log else tval
    frac = (px_val - x0) / max(1.0, float(x1 - x0))
    if is_log:
        lo, hi = math.log10(norm["x_left"]), math.log10(norm["x_right"])
        return 10.0 ** (lo + frac * (hi - lo))
    return norm["x_left"] + frac * (norm["x_right"] - norm["x_left"])


def _y_from_py(py_val: float, box: Tuple[int, int, int, int], norm: Dict[str, Any], cal: Dict[str, Any]) -> float:
    _, y0, _, y1 = box
    sc = norm["y_scale"].lower()
    if any(k in sc for k in ("ratio", "proportion", "height", "比例")):
        frac = max(0.0, min(1.0, (y1 - py_val) / max(1.0, float(y1 - y0))))
        return norm["y_bot"] + frac * (norm["y_top"] - norm["y_bot"]) if norm["y_explicit"] else frac
    is_log = "log" in sc and norm["y_bot"] > 0 and norm["y_top"] > 0
    if cal.get("y_mode") == "tick_fit":
        tval = (py_val - cal["y_intercept"]) / cal["y_slope"]
        return (10.0 ** tval) if is_log else tval
    frac = (y1 - py_val) / max(1.0, float(y1 - y0))
    if is_log:
        lo, hi = math.log10(norm["y_bot"]), math.log10(norm["y_top"])
        return 10.0 ** (lo + frac * (hi - lo))
    return norm["y_bot"] + frac * (norm["y_top"] - norm["y_bot"])


def _detect_grid_and_legends(
    px: Any, box: Tuple[int, int, int, int]
) -> Tuple[set[int], set[int], List[Tuple[int, int, int, int]]]:
    """Auto-detect interior gray gridlines and rectangular legend frames inside the plot area."""
    x0, y0, x1, y1 = box
    pw = max(1, x1 - x0)
    ph = max(1, y1 - y0)

    def is_gray_line(r: int, g: int, b: int) -> bool:
        mx, mn = max(r, g, b), min(r, g, b)
        return (mx - mn) < 22 and 95 <= mx <= 235

    grid_rows: set[int] = set()
    grid_cols: set[int] = set()
    for y in range(y0 + 3, y1 - 2):
        cnt = sum(1 for x in range(x0 + 3, x1 - 2, 2) if is_gray_line(*px[x, y][:3]))
        if cnt >= max(8, int(pw * 0.30 / 2)):
            grid_rows.add(y)
    for x in range(x0 + 3, x1 - 2):
        cnt = sum(1 for y in range(y0 + 3, y1 - 2, 2) if is_gray_line(*px[x, y][:3]))
        if cnt >= max(8, int(ph * 0.30 / 2)):
            grid_cols.add(x)

    # Detect framed legend boxes inside interior (not touching spines, width 45..60% pw, height 18..50% ph)
    def is_frame_px(r: int, g: int, b: int) -> bool:
        mx, mn = max(r, g, b), min(r, g, b)
        return (mx - mn) < 25 and mx < 225

    h_segs: List[Tuple[int, int, int]] = []  # (y, sx, ex)
    for y in range(y0 + 4, y1 - 4):
        if y in grid_rows:
            continue
        row = [is_frame_px(*px[x, y][:3]) for x in range(x0 + 4, x1 - 4)]
        ln, s, e = _longest_run(row, max_gap=14)
        if 45 <= ln <= int(pw * 0.58):
            density = sum(1 for v in row[s : e + 1] if v) / max(1, ln)
            if density >= 0.72:
                h_segs.append((y, x0 + 4 + s, x0 + 4 + e))

    auto_legends: List[Tuple[int, int, int, int]] = []
    used_y: set[int] = set()
    for i, (ty, sx, ex) in enumerate(h_segs):
        if ty in used_y:
            continue
        for by, sx2, ex2 in h_segs[i + 1 :]:
            h_span = by - ty
            if h_span < 18 or h_span > int(ph * 0.50):
                continue
            if abs(sx2 - sx) <= 6 and abs(ex2 - ex) <= 6:
                lx_c = min(sx, sx2)
                rx_c = max(ex, ex2)
                lv = sum(
                    1
                    for y in range(ty, by + 1)
                    if any(is_frame_px(*px[xx, y][:3]) for xx in range(max(x0 + 1, lx_c - 1), min(x1 - 1, lx_c + 2)))
                )
                rv = sum(
                    1
                    for y in range(ty, by + 1)
                    if any(is_frame_px(*px[xx, y][:3]) for xx in range(max(x0 + 1, rx_c - 1), min(x1 - 1, rx_c + 2)))
                )
                if lv >= h_span * 0.60 and rv >= h_span * 0.60:
                    rect = (lx_c - 2, ty - 2, rx_c + 2, by + 2)
                    auto_legends.append(rect)
                    for yy in range(ty, by + 1):
                        used_y.add(yy)
                    break

    return grid_rows, grid_cols, auto_legends


def _calibrate_series_colors(
    px: Any,
    box: Tuple[int, int, int, int],
    nominal_rgbs: List[Tuple[int, int, int]],
    excl_rects: List[Tuple[int, int, int, int]],
    grid_rows: set[int],
    grid_cols: set[int],
) -> List[Tuple[int, int, int]]:
    """Two-stage empirical color calibration: snap nominal meta colors to actual image curve pixels."""
    x0, y0, x1, y1 = box
    nom_hsvs = [colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0) for r, g, b in nominal_rgbs]
    buckets: List[List[Tuple[int, int, int]]] = [[] for _ in nominal_rgbs]

    def is_excl(x: int, y: int) -> bool:
        for ex0, ey0, ex1, ey1 in excl_rects:
            if ex0 <= x <= ex1 and ey0 <= y <= ey1:
                return True
        return False

    step_x = max(1, (x1 - x0) // 160)
    for x in range(x0 + 4, x1 - 3, step_x):
        if x in grid_cols:
            continue
        for y in range(y0 + 4, y1 - 3):
            if y in grid_rows or is_excl(x, y):
                continue
            r, g, b = px[x, y][:3]
            if r > 235 and g > 235 and b > 235:
                continue
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            best_i = -1
            best_score = 999.0
            for idx, (nr, ng, nb) in enumerate(nominal_rgbs):
                nh, ns, _ = nom_hsvs[idx]
                if ns >= 0.18:
                    if s < 0.22:
                        continue
                    hd = _hue_dist(h, nh)
                    if hd > 0.11:
                        continue
                    d_rgb = math.sqrt((r - nr) ** 2 + (g - ng) ** 2 + (b - nb) ** 2)
                    score = d_rgb + hd * 360.0
                    if d_rgb <= 155.0 and score < best_score:
                        best_score = score
                        best_i = idx
                else:
                    if s > 0.16 or v > 0.45:
                        continue
                    d_rgb = math.sqrt((r - nr) ** 2 + (g - ng) ** 2 + (b - nb) ** 2)
                    if d_rgb <= 75.0 and d_rgb < best_score:
                        best_score = d_rgb
                        best_i = idx
            if best_i >= 0:
                buckets[best_i].append((r, g, b))

    calibrated: List[Tuple[int, int, int]] = []
    for idx, nom in enumerate(nominal_rgbs):
        pts = buckets[idx]
        if len(pts) >= 12:
            # Take saturated/dark core pixels (top 60% closest to nominal or highest saturation) to avoid anti-aliasing edge wash
            nh, ns, _ = nom_hsvs[idx]
            if ns >= 0.18:
                pts.sort(key=lambda c: colorsys.rgb_to_hsv(c[0] / 255.0, c[1] / 255.0, c[2] / 255.0)[1], reverse=True)
            else:
                pts.sort(key=lambda c: c[0] + c[1] + c[2])
            core = pts[: max(8, len(pts) // 2)]
            mr = int(round(_median([c[0] for c in core])))
            mg = int(round(_median([c[1] for c in core])))
            mb = int(round(_median([c[2] for c in core])))
            calibrated.append((mr, mg, mb))
        else:
            calibrated.append(nom)
    return calibrated


def _series_dist(
    r: int,
    g: int,
    b: int,
    tr: int,
    tg: int,
    tb: int,
    th: float,
    is_chromatic: bool,
) -> float:
    if r > 236 and g > 236 and b > 236:
        return 999.0
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    if is_chromatic:
        if s < 0.15:
            return 999.0
        hd = _hue_dist(h, th)
        if hd > 0.12:
            return 999.0
        return math.sqrt((r - tr) ** 2 + (g - tg) ** 2 + (b - tb) ** 2) + hd * 220.0
    if s > 0.18 or v > 0.55:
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


def _despike_curve(raw_cols: List[Tuple[int, float]]) -> List[Tuple[int, float]]:
    """Remove isolated 1-column spikes caused by stray text/ticks without smoothing real peaks."""
    n = len(raw_cols)
    if n < 5:
        return raw_cols
    out: List[Tuple[int, float]] = [raw_cols[0]]
    for i in range(1, n - 1):
        y_prev = raw_cols[i - 1][1]
        y_cur = raw_cols[i][1]
        y_next = raw_cols[i + 1][1]
        # True spike: both neighbors agree closely while current point jumps wildly
        if abs(y_next - y_prev) < 6.0 and abs(y_cur - 0.5 * (y_prev + y_next)) > 18.0:
            continue
        out.append(raw_cols[i])
    out.append(raw_cols[-1])
    return out


def _extract_series(
    px: Any,
    box: Tuple[int, int, int, int],
    norm: Dict[str, Any],
    cal: Dict[str, Any],
    series_idx: int,
    all_rgbs: List[Tuple[int, int, int]],
    excl_rects: List[Tuple[int, int, int, int]],
    grid_rows: set[int],
    grid_cols: set[int],
    chart_type: str,
    n_samples: int = 100,
) -> List[Tuple[float, float]]:
    x0, y0, x1, y1 = box
    all_hsvs = [colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0) for r, g, b in all_rgbs]
    tr, tg, tb = all_rgbs[series_idx]
    th, ts, _ = all_hsvs[series_idx]
    is_chromatic = ts >= 0.18
    thresh = 95.0 if is_chromatic else 58.0

    def is_excluded(x: int, y: int) -> bool:
        for ex0, ey0, ex1, ey1 in excl_rects:
            if ex0 <= x <= ex1 and ey0 <= y <= ey1:
                return True
        if not is_chromatic and (x in grid_cols or y in grid_rows):
            return True
        return False

    def matches_this(r: int, g: int, b: int) -> bool:
        d_self = _series_dist(r, g, b, tr, tg, tb, th, is_chromatic)
        if d_self > thresh:
            return False
        for j, (or_, og_, ob_) in enumerate(all_rgbs):
            if j == series_idx:
                continue
            oh, osat, _ = all_hsvs[j]
            d_other = _series_dist(r, g, b, or_, og_, ob_, oh, osat >= 0.18)
            if d_other + 6.0 < d_self:
                return False
        return True

    is_bar = any(k in chart_type.lower() for k in ("bar", "stick", "stem", "hist", "柱", "棒"))
    if is_bar:
        # Detect contiguous x-clusters (gap <= 1 preserves dense thin sticks!)
        col_hits: List[Tuple[int, int, int]] = []  # (x, top_y, pixel_count)
        for x in range(x0 + 2, x1 - 1):
            ys = [y for y in range(y0 + 2, y1 - 1) if not is_excluded(x, y) and matches_this(*px[x, y][:3])]
            if len(ys) >= 3:
                span = max(ys) - min(ys) + 1
                # Require vertical bar/stick continuity (filters isolated dots/letters)
                if len(ys) / max(1, span) >= 0.45 or max(ys) >= y1 - 6:
                    col_hits.append((x, min(ys), len(ys)))
        clusters: List[List[Tuple[int, int, int]]] = []
        for item in col_hits:
            if not clusters or item[0] - clusters[-1][-1][0] > 1:
                clusters.append([item])
            else:
                clusters[-1].append(item)
        pts: List[Tuple[float, float]] = []
        for cl in clusters:
            cx = sum(it[0] for it in cl) / len(cl)
            top_y = sorted(it[1] for it in cl)[max(0, len(cl) // 5)]
            xv = _x_from_px(cx, box, norm, cal)
            yv = _y_from_py(top_y, box, norm, cal)
            pts.append((round(xv, 4), round(yv, 4)))
        return pts

    # Dense column scan + continuity tracking across curve crossings
    col_cands: List[Tuple[int, List[float]]] = []
    for x in range(x0 + 2, x1 - 1):
        ys = [y for y in range(y0 + 2, y1 - 1) if not is_excluded(x, y) and matches_this(*px[x, y][:3])]
        if ys:
            col_cands.append((x, _group_y_clusters(ys)))

    if not col_cands:
        return []

    raw_cols: List[Tuple[int, float]] = []
    prev_x: Optional[int] = None
    prev_y: Optional[float] = None
    prev_dy: float = 0.0
    for idx_c, (x, cands) in enumerate(col_cands):
        if prev_y is None:
            if len(cands) == 1:
                chosen = cands[0]
            else:
                # Look ahead up to 5 columns to pick the candidate that continues cleanly
                future = [cc[1][0] for cc in col_cands[idx_c + 1 : idx_c + 6] if len(cc[1]) == 1]
                if future:
                    ref = _median(future)
                    chosen = min(cands, key=lambda cy: abs(cy - ref))
                else:
                    chosen = cands[len(cands) // 2]
        elif len(cands) == 1:
            chosen = cands[0]
        else:
            gap = max(1, x - (prev_x or x))
            pred = prev_y + prev_dy * min(gap, 4) * (0.5 if gap > 3 else 1.0)
            chosen = min(cands, key=lambda cy: abs(cy - pred))
        if prev_y is not None and prev_x is not None:
            dx = max(1, x - prev_x)
            slope = (chosen - prev_y) / dx
            # Clamp extreme slope noise
            prev_dy = max(-6.0, min(6.0, 0.7 * prev_dy + 0.3 * slope))
        prev_x = x
        prev_y = chosen
        raw_cols.append((x, chosen))

    raw_cols = _despike_curve(raw_cols)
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
        xv = _x_from_px(px_x, box, norm, cal)
        yv = _y_from_py(py_y, box, norm, cal)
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

    x_left, x_right = norm["x_left"], norm["x_right"]
    y_bot, y_top = norm["y_bot"], norm["y_top"]
    x_scale, y_scale = norm["x_scale"], norm["y_scale"]
    y_explicit = norm["y_explicit"]

    def map_x(xv: float) -> float:
        if "log" in x_scale.lower() and x_left > 0 and x_right > 0 and xv > 0:
            lo, hi = math.log10(x_left), math.log10(x_right)
            frac = (math.log10(xv) - lo) / (hi - lo if abs(hi - lo) > 1e-12 else 1.0)
        else:
            span = x_right - x_left
            frac = (xv - x_left) / (span if abs(span) > 1e-12 else 1.0)
        return mx0 + max(-0.05, min(1.05, frac)) * pw

    def map_y(yv: float) -> float:
        sc = y_scale.lower()
        if any(k in sc for k in ("ratio", "proportion", "height", "比例")):
            span = y_top - y_bot
            frac = (yv - y_bot) / (span if abs(span) > 1e-12 else 1.0) if y_explicit else max(0.0, min(1.0, yv))
        elif "log" in sc and y_bot > 0 and y_top > 0 and yv > 0:
            lo, hi = math.log10(y_bot), math.log10(y_top)
            frac = (math.log10(yv) - lo) / (hi - lo if abs(hi - lo) > 1e-12 else 1.0)
        else:
            span = y_top - y_bot
            frac = (yv - y_bot) / (span if abs(span) > 1e-12 else 1.0)
        return my1 - max(0.0, min(1.0, frac)) * ph

    elems: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
    ]
    if norm["title"]:
        elems.append(
            f'  <text x="{(mx0 + mx1) / 2:.1f}" y="32" text-anchor="middle" font-family="Arial, sans-serif" '
            f'font-size="16" font-weight="bold" fill="#111111">{html.escape(norm["title"])}</text>'
        )

    x_ticks = norm["x_ticks"] if len(norm["x_ticks"]) >= 2 else [x_left + k / 5.0 * (x_right - x_left) for k in range(6)]
    if len(norm["y_ticks"]) >= 2:
        y_ticks = norm["y_ticks"]
    elif "log" in y_scale.lower() and y_bot > 0 and y_top > 0:
        lo, hi = math.log10(y_bot), math.log10(y_top)
        y_ticks = [10.0 ** (lo + k / 5.0 * (hi - lo)) for k in range(6)]
    else:
        y0_t, y1_t = (y_bot, y_top) if (y_explicit or "ratio" not in y_scale.lower()) else (0.0, 1.0)
        y_ticks = [y0_t + k / 5.0 * (y1_t - y0_t) for k in range(6)]

    for xv in x_ticks:
        tx = map_x(xv)
        elems.append(f'  <line x1="{tx:.1f}" y1="{my0}" x2="{tx:.1f}" y2="{my1}" stroke="#eeeeee" stroke-width="1"/>')
        elems.append(f'  <line x1="{tx:.1f}" y1="{my1}" x2="{tx:.1f}" y2="{my1 + 5}" stroke="#222222" stroke-width="1.2"/>')
        elems.append(
            f'  <text x="{tx:.1f}" y="{my1 + 22}" text-anchor="middle" font-family="Arial, sans-serif" '
            f'font-size="11" fill="#333333">{html.escape(_fmt_tick(xv))}</text>'
        )

    for yv in y_ticks:
        ty = map_y(yv)
        elems.append(f'  <line x1="{mx0}" y1="{ty:.1f}" x2="{mx1}" y2="{ty:.1f}" stroke="#eeeeee" stroke-width="1"/>')
        elems.append(f'  <line x1="{mx0 - 5}" y1="{ty:.1f}" x2="{mx0}" y2="{ty:.1f}" stroke="#222222" stroke-width="1.2"/>')
        elems.append(
            f'  <text x="{mx0 - 10}" y="{ty + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" '
            f'font-size="11" fill="#333333">{html.escape(_fmt_tick(yv))}</text>'
        )

    elems.append(f'  <rect x="{mx0}" y="{my0}" width="{pw}" height="{ph}" fill="none" stroke="#222222" stroke-width="1.5"/>')
    elems.append(
        f'  <text x="{(mx0 + mx1) / 2:.1f}" y="{H - 22}" text-anchor="middle" font-family="Arial, sans-serif" '
        f'font-size="13" fill="#111111">{html.escape(norm["x_label"])}</text>'
    )
    elems.append(
        f'  <text x="26" y="{(my0 + my1) / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" '
        f'font-size="13" fill="#111111" transform="rotate(-90 26 {(my0 + my1) / 2:.1f})">{html.escape(norm["y_label"])}</text>'
    )

    y_lo, y_hi = min(y_bot, y_top), max(y_bot, y_top)
    base_y_val = 0.0 if y_lo <= 0.0 <= y_hi else y_bot
    baseline_px = map_y(base_y_val)

    for s in series_data:
        col = s["color_hex"]
        pts = s["points"]
        sname_attr = html.escape(s["name"], quote=True)
        is_bar = any(k in s["chart_type"].lower() for k in ("bar", "stick", "stem", "hist", "柱", "棒"))
        if is_bar:
            bw = max(4.0, min(24.0, pw / max(12, len(pts) * max(1, len(series_data)) * 1.6)))
            for xv, yv in pts:
                sx = map_x(xv) - bw / 2.0
                sy = map_y(yv)
                bh = max(1.0, abs(baseline_px - sy))
                top_y = min(sy, baseline_px)
                elems.append(
                    f'  <rect data-series="{sname_attr}" x="{sx:.1f}" y="{top_y:.1f}" '
                    f'width="{bw:.1f}" height="{bh:.1f}" fill="{col}" fill-opacity="0.88"/>'
                )
        elif pts:
            p_str = " ".join(f"{map_x(xv):.1f},{map_y(yv):.1f}" for xv, yv in pts)
            elems.append(
                f'  <polyline data-series="{sname_attr}" fill="none" stroke="{col}" stroke-width="2.2" points="{p_str}"/>'
            )

    lx, ly = mx1 - 170, my0 + 18
    for idx, s in enumerate(series_data):
        yy = ly + idx * 20
        elems.append(f'  <line x1="{lx}" y1="{yy}" x2="{lx + 22}" y2="{yy}" stroke="{s["color_hex"]}" stroke-width="2.5"/>')
        elems.append(
            f'  <text x="{lx + 28}" y="{yy + 4}" font-family="Arial, sans-serif" font-size="12" fill="#111111">{html.escape(s["name"])}</text>'
        )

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


def _write_debug_overlay(
    img_path: Path,
    overlay_path: Path,
    box: Tuple[int, int, int, int],
    excl_rects: List[Tuple[int, int, int, int]],
    series_data: List[Dict[str, Any]],
    norm: Dict[str, Any],
    cal: Dict[str, Any],
) -> None:
    from PIL import Image, ImageDraw

    im = Image.open(img_path).convert("RGB")
    dr = ImageDraw.Draw(im)
    x0, y0, x1, y1 = box
    dr.rectangle([x0, y0, x1, y1], outline=(0, 200, 0), width=2)
    for rect in excl_rects:
        dr.rectangle(list(rect), outline=(220, 140, 0), width=1)
    for s in series_data:
        col = _parse_color(s["color_hex"])
        for xv, yv in s["points"]:
            is_xlog = "log" in norm["x_scale"].lower() and norm["x_left"] > 0 and norm["x_right"] > 0 and xv > 0
            if cal.get("x_mode") == "tick_fit":
                px_x = int(round(cal["x_slope"] * (math.log10(xv) if is_xlog else xv) + cal["x_intercept"]))
            else:
                fx = (xv - norm["x_left"]) / (norm["x_right"] - norm["x_left"] if abs(norm["x_right"] - norm["x_left"]) > 1e-12 else 1.0)
                px_x = int(round(x0 + fx * (x1 - x0)))
            sc = norm["y_scale"].lower()
            is_ylog = "log" in sc and norm["y_bot"] > 0 and norm["y_top"] > 0 and yv > 0
            if cal.get("y_mode") == "tick_fit":
                px_y = int(round(cal["y_slope"] * (math.log10(yv) if is_ylog else yv) + cal["y_intercept"]))
            else:
                if any(k in sc for k in ("ratio", "height", "proportion", "比例")) and not norm["y_explicit"]:
                    fy = yv
                elif is_ylog:
                    fy = (math.log10(yv) - math.log10(norm["y_bot"])) / max(1e-12, math.log10(norm["y_top"]) - math.log10(norm["y_bot"]))
                else:
                    fy = (yv - norm["y_bot"]) / (norm["y_top"] - norm["y_bot"] if abs(norm["y_top"] - norm["y_bot"]) > 1e-12 else 1.0)
                px_y = int(round(y1 - fy * (y1 - y0)))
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
    cli_exclude_rects: Optional[List[Tuple[int, int, int, int]]] = None,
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
    cal = _detect_axis_tick_calibration(px, im.width, im.height, box, norm)
    grid_rows, grid_cols, auto_legends = _detect_grid_and_legends(px, box)
    excl_rects = list(norm.get("exclude_rects") or []) + auto_legends + list(cli_exclude_rects or [])

    nominal_rgbs = [
        _parse_color(s.get("color") or s.get("line_color") or s.get("rgb"), fallback_text=str(s.get("name", "")))
        for s in norm["series"]
    ]
    calibrated_rgbs = _calibrate_series_colors(px, box, nominal_rgbs, excl_rects, grid_rows, grid_cols)

    series_data: List[Dict[str, Any]] = []
    csv_rows: List[Tuple[str, float, float]] = []
    per_series_diag: Dict[str, Any] = {}

    for idx, s in enumerate(norm["series"]):
        sname = str(s["name"])
        s_chart = str(s.get("chart_type") or s.get("type") or norm["chart_type"])
        pts = _extract_series(px, box, norm, cal, idx, calibrated_rgbs, excl_rects, grid_rows, grid_cols, s_chart)
        # Keep display color as meta color if hex was explicitly provided, else calibrated empirical hex
        raw_col = str(s.get("color") or "")
        disp_rgb = nominal_rgbs[idx] if raw_col.startswith("#") else calibrated_rgbs[idx]
        series_data.append(
            {"name": sname, "color_hex": _color_hex(disp_rgb), "chart_type": s_chart, "points": pts}
        )
        for xv, yv in pts:
            csv_rows.append((sname, xv, yv))
        per_series_diag[sname] = {
            "count": len(pts),
            "nominal_hex": _color_hex(nominal_rgbs[idx]),
            "calibrated_hex": _color_hex(calibrated_rgbs[idx]),
            "x_obs": [min(p[0] for p in pts), max(p[0] for p in pts)] if pts else None,
            "y_obs": [min(p[1] for p in pts), max(p[1] for p in pts)] if pts else None,
        }

    csv_path = out_dir / "data.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["series", "x", "y"])
        for row in csv_rows:
            w.writerow(row)

    svg_path = out_dir / "figure.svg"
    _render_svg(svg_path, series_data, norm)

    if debug_overlay_path is not None:
        _write_debug_overlay(img_path, debug_overlay_path, box, excl_rects, series_data, norm, cal)

    case_id = str(case_data.get("case_id") or norm["case_id"] or "")
    empty_series = [s["name"] for s in series_data if not s["points"]]
    res_payload: Dict[str, Any] = {
        "csv_file": "data.csv",
        "svg_file": "figure.svg",
        "data_csv": "data.csv",
        "figure_svg": "figure.svg",
        "plot_box_px": list(box),
        "calibration": cal,
        "auto_legend_boxes": [list(r) for r in auto_legends],
        "x_scale": norm["x_scale"],
        "y_scale": norm["y_scale"],
        "series_counts": {s["name"]: len(s["points"]) for s in series_data},
        "series_diagnostics": per_series_diag,
    }
    res = {
        "case_id": case_id,
        "result": res_payload,
        "evidence": [
            f"Calibrated plot box {list(box)} on {img_path.name} ({im.width}x{im.height}), x_cal={cal['x_mode']}, y_cal={cal['y_mode']}, y_scale={norm['y_scale']}.",
            f"Auto-masked {len(auto_legends)} interior legend frame(s) and {len(grid_rows)}/{len(grid_cols)} gray grid rows/cols.",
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
    parser.add_argument("--exclude-rect", nargs=4, type=int, action="append", default=None, metavar=("X0", "Y0", "X1", "Y1"))
    args = parser.parse_args()

    excl = [tuple(r) for r in args.exclude_rect] if args.exclude_rect else None
    res = digitize(
        Path(args.image_path),
        Path(args.meta_json),
        Path(args.output_dir),
        Path(args.case_json) if args.case_json else None,
        Path(args.debug_overlay) if args.debug_overlay else None,
        tuple(args.plot_box) if args.plot_box else None,  # type: ignore[arg-type]
        excl,  # type: ignore[arg-type]
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
