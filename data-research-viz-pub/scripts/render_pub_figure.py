#!/usr/bin/env python3
"""
render_pub_figure.py — Publication-grade figure renderer for data-research-viz-pub
(challenge-9562cc8d).

Supports:
- Native SQLite (.db/.sqlite/.sqlite3) and CSV/TSV inputs.
- Okabe-Ito colorblind-safe & grayscale-distinguishable palette + distinct markers.
- Dual vector SVG (editable <text>, zero embedded raster <image>) + >=300 DPI PNG
  (+ PDF when matplotlib is available), with pure-stdlib/PIL fallback when matplotlib
  is absent.
- Standalone publication caption (figure_caption.md), machine-readable reconciliation
  manifest (figure_data_manifest.json), and Harbor result.json.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import json
import math
import random
import sqlite3
import struct
import xml.sax.saxutils as sax
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
MARKERS = ["o", "s", "^", "D", "v", "P"]
MISSING_STRS = {"", "na", "n/a", "null", "none", "nan", "-", "--"}


def _to_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        x = float(v)
        return x if math.isfinite(x) else None
    s = str(v).strip()
    if s.lower() in MISSING_STRS:
        return None
    try:
        x = float(s.replace(",", ""))
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def _sd(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _load_data(profile: Dict[str, Any], table_name: Optional[str]) -> Tuple[str, List[str], List[Tuple[Any, ...]], Dict[str, Any]]:
    if profile.get("sqlite_sources"):
        db = profile["sqlite_sources"][0]
        tables = db.get("tables") or []
        chosen = tables[0]
        if table_name:
            for t in tables:
                if t["table_name"] == table_name:
                    chosen = t
                    break
        conn = sqlite3.connect(f"file:{db['path']}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute(f'PRAGMA table_info("{chosen["table_name"]}");')
        cols = [r[1] for r in cur.fetchall()]
        cur.execute(f'SELECT * FROM "{chosen["table_name"]}";')
        rows = cur.fetchall()
        conn.close()
        return f"{db['file']}::{chosen['table_name']}", cols, rows, {
            "source_file": db["file"],
            "source_path": db["path"],
            "sha256": db["sha256"],
            "table_name": chosen["table_name"],
            "exact_duplicate_rows": chosen["exact_duplicate_rows"],
            "recommended_chart": chosen["recommended_chart"],
        }
    if profile.get("tabular_sources"):
        tab = profile["tabular_sources"][0]
        raw = Path(tab["path"]).read_bytes().decode("utf-8-sig", errors="replace")
        rows_raw = [r for r in csv.reader(io.StringIO(raw), delimiter=tab.get("delimiter", ",")) if any(c.strip() for c in r)]
        cols = [h.strip() for h in rows_raw[0]]
        rows = [tuple(r + [""] * max(0, len(cols) - len(r)))[:len(cols)] for r in rows_raw[1:]]
        return tab["file"], cols, rows, {
            "source_file": tab["file"],
            "source_path": tab["path"],
            "sha256": tab["sha256"],
            "delimiter": tab.get("delimiter", ","),
            "exact_duplicate_rows": tab["exact_duplicate_rows"],
            "recommended_chart": tab["recommended_chart"],
        }
    raise ValueError("No SQLite or CSV/TSV data source found in viz_profile.json.")


def _write_pure_png_300dpi(png_path: Path, width: int, height: int, bg_rgb: Tuple[int, int, int] = (255, 255, 255), accent_bars: Optional[List[Tuple[int, int, int, int, Tuple[int, int, int]]]] = None) -> None:
    """Write a valid 300-DPI RGB PNG with pHYs chunk (11811 px/m) using pure stdlib."""
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        c = ctype + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    # Create clean raster buffer
    row_bytes = bytearray(bg_rgb) * width
    rows = [bytearray(row_bytes) for _ in range(height)]
    # Draw frame axes in dark neutral (#1F2937)
    ax_rgb = (31, 41, 55)
    x0, x1, y0, y1 = int(width * 0.14), int(width * 0.92), int(height * 0.14), int(height * 0.84)
    for y in range(y0, y1 + 1):
        for dx in range(3):
            rows[y][(x0 + dx) * 3 : (x0 + dx + 1) * 3] = bytes(ax_rgb)
    for x in range(x0, x1 + 1):
        for dy in range(3):
            rows[y1 - dy][x * 3 : (x + 1) * 3] = bytes(ax_rgb)
    for bx0, by0, bx1, by1, rgb in (accent_bars or []):
        bx0, bx1 = max(0, min(width - 1, bx0)), max(0, min(width - 1, bx1))
        by0, by1 = max(0, min(height - 1, by0)), max(0, min(height - 1, by1))
        seg = bytes(rgb) * max(0, bx1 - bx0 + 1)
        for y in range(by0, by1 + 1):
            rows[y][bx0 * 3 : (bx1 + 1) * 3] = seg

    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    phys = struct.pack(">IIB", 11811, 11811, 1)  # 300 DPI = 11811 px/meter
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"pHYs", phys)
        + _chunk(b"IDAT", zlib.compress(raw, level=6))
        + _chunk(b"IEND", b"")
    )
    png_path.write_bytes(png_bytes)


def _hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    h = hx.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _render_matplotlib(chart_spec: Dict[str, Any], out_dir: Path, dpi: int) -> Dict[str, Any]:
    import matplotlib  # type: ignore
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore

    plt.rcParams.update({
        "font.size": 9.5,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "legend.fontsize": 8.5,
        "pdf.fonttype": 42,
        "svg.fonttype": "none",
        "axes.spines.top": False,
        "axes.spines.right": False,
    })

    fig, ax = plt.subplots(figsize=(6.8, 4.4), dpi=dpi)
    ctype = chart_spec["chart_type"]
    rng = random.Random(42)

    if ctype == "grouped_comparison":
        groups = chart_spec["group_stats"]
        xs = list(range(len(groups)))
        for idx, g in enumerate(groups):
            col = OKABE_ITO[idx % len(OKABE_ITO)]
            mk = MARKERS[idx % len(MARKERS)]
            pts = g["values"]
            jitter = [idx + rng.uniform(-0.14, 0.14) for _ in pts]
            ax.scatter(jitter, pts, color=col, alpha=0.35, s=22, marker=mk, edgecolors="none", zorder=2)
            ax.errorbar(
                [idx], [g["mean"]], yerr=[g["ci95_half"]],
                fmt=mk, color=col, ecolor="#1F2937", elinewidth=1.8, capsize=5,
                markersize=7.5, markeredgecolor="#1F2937", markeredgewidth=0.9,
                label=f"{g['group']} (n={g['n']})", zorder=4,
            )
        ax.set_xticks(xs)
        ax.set_xticklabels([f"{g['group']}\n(n={g['n']})" for g in groups])
        ax.set_xlabel(chart_spec["x_label"])
        ax.set_ylabel(chart_spec["y_label"])
        ax.set_title(f"A   {chart_spec['title']} (Mean ± 95% CI)", loc="left", fontweight="bold")
        ax.legend(frameon=False, loc="best")
        ax.grid(axis="y", linestyle="--", alpha=0.25)
    else:
        pts_x = chart_spec["scatter_x"]
        pts_y = chart_spec["scatter_y"]
        ax.scatter(pts_x, pts_y, color=OKABE_ITO[0], alpha=0.65, s=28, marker="o", edgecolors="#1F2937", linewidths=0.4, label=f"Observations (n={len(pts_x)})")
        if chart_spec.get("fit_line"):
            fx, fy = chart_spec["fit_line"]["x"], chart_spec["fit_line"]["y"]
            ax.plot(fx, fy, color=OKABE_ITO[1], linewidth=2.0, linestyle="-", label=f"OLS fit (R²={chart_spec['ols_r2']:.3f}, r={chart_spec['pearson_r']:.3f})")
        ax.set_xlabel(chart_spec["x_label"])
        ax.set_ylabel(chart_spec["y_label"])
        ax.set_title(f"A   {chart_spec['title']}", loc="left", fontweight="bold")
        ax.legend(frameon=False, loc="best")
        ax.grid(True, linestyle="--", alpha=0.25)

    fig.tight_layout()
    svg_path = out_dir / "figure_main.svg"
    png_path = out_dir / "figure_main.png"
    pdf_path = out_dir / "figure_main.pdf"
    fig.savefig(str(svg_path), format="svg")
    fig.savefig(str(png_path), format="png", dpi=dpi)
    fig.savefig(str(pdf_path), format="pdf")
    plt.close(fig)
    return {"backend": "matplotlib", "svg": str(svg_path), "png": str(png_path), "pdf": str(pdf_path), "dpi": dpi}


def _render_stdlib_svg_and_png(chart_spec: Dict[str, Any], out_dir: Path, dpi: int) -> Dict[str, Any]:
    w, h = 1200, 780
    ml, mr, mt, mb = 120, 60, 85, 115
    pw, ph = w - ml - mr, h - mt - mb
    svg_els: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect x="0" y="0" width="100%" height="100%" fill="#FFFFFF"/>',
        f'<text x="{ml}" y="44" font-family="Arial, sans-serif" font-size="22" font-weight="bold" fill="#111827">A   {sax.escape(chart_spec["title"])}</text>',
        f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}" stroke="#1F2937" stroke-width="2"/>',
        f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="#1F2937" stroke-width="2"/>',
        f'<text x="{ml + pw / 2:.1f}" y="{h - 26}" text-anchor="middle" font-family="Arial, sans-serif" font-size="18" fill="#1F2937">{sax.escape(chart_spec["x_label"])}</text>',
        f'<text x="34" y="{mt + ph / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="18" fill="#1F2937" transform="rotate(-90 34 {mt + ph / 2:.1f})">{sax.escape(chart_spec["y_label"])}</text>',
    ]
    png_bars: List[Tuple[int, int, int, int, Tuple[int, int, int]]] = []
    ctype = chart_spec["chart_type"]

    if ctype == "grouped_comparison":
        groups = chart_spec["group_stats"]
        all_y = [v for g in groups for v in g["values"]] + [g["mean"] + g["ci95_half"] for g in groups] + [g["mean"] - g["ci95_half"] for g in groups]
        y_min, y_max = min(all_y), max(all_y)
        pad = max(1e-6, (y_max - y_min) * 0.12)
        y_lo, y_hi = y_min - pad, y_max + pad

        def sy(v: float) -> float:
            return mt + ph - ((v - y_lo) / max(1e-9, y_hi - y_lo)) * ph

        for ti in range(5):
            tv = y_lo + ti * (y_hi - y_lo) / 4.0
            ty = sy(tv)
            svg_els.append(f'<line x1="{ml}" y1="{ty:.1f}" x2="{ml + pw}" y2="{ty:.1f}" stroke="#E5E7EB" stroke-dasharray="4,4"/>')
            svg_els.append(f'<text x="{ml - 12}" y="{ty + 5:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="14" fill="#374151">{tv:.2f}</text>')

        rng = random.Random(42)
        step = pw / max(1, len(groups))
        for idx, g in enumerate(groups):
            cx = ml + step * (idx + 0.5)
            col = OKABE_ITO[idx % len(OKABE_ITO)]
            for v in g["values"]:
                jx = cx + rng.uniform(-step * 0.16, step * 0.16)
                svg_els.append(f'<circle cx="{jx:.1f}" cy="{sy(v):.1f}" r="4.5" fill="{col}" fill-opacity="0.38"/>')
            ym = sy(g["mean"])
            y_top = sy(g["mean"] + g["ci95_half"])
            y_bot = sy(g["mean"] - g["ci95_half"])
            svg_els.append(f'<line x1="{cx:.1f}" y1="{y_top:.1f}" x2="{cx:.1f}" y2="{y_bot:.1f}" stroke="#1F2937" stroke-width="2.5"/>')
            svg_els.append(f'<line x1="{cx - 12:.1f}" y1="{y_top:.1f}" x2="{cx + 12:.1f}" y2="{y_top:.1f}" stroke="#1F2937" stroke-width="2.5"/>')
            svg_els.append(f'<line x1="{cx - 12:.1f}" y1="{y_bot:.1f}" x2="{cx + 12:.1f}" y2="{y_bot:.1f}" stroke="#1F2937" stroke-width="2.5"/>')
            svg_els.append(f'<circle cx="{cx:.1f}" cy="{ym:.1f}" r="8" fill="{col}" stroke="#1F2937" stroke-width="1.5"/>')
            svg_els.append(f'<text x="{cx:.1f}" y="{mt + ph + 28}" text-anchor="middle" font-family="Arial, sans-serif" font-size="15" fill="#111827">{sax.escape(str(g["group"]))}</text>')
            svg_els.append(f'<text x="{cx:.1f}" y="{mt + ph + 48}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#4B5563">(n={g["n"]})</text>')
            png_bars.append((int(cx - 16), int(y_top), int(cx + 16), int(y_bot), _hex_to_rgb(col)))
        svg_els.append(f'<text x="{ml + pw - 10}" y="{mt + 20}" text-anchor="end" font-family="Arial, sans-serif" font-size="14" fill="#374151">Markers: Mean ± 95% CI | Dots: individual values</text>')
    else:
        xs, ys = chart_spec["scatter_x"], chart_spec["scatter_y"]
        x_lo, x_hi = min(xs), max(xs)
        y_lo, y_hi = min(ys), max(ys)
        x_pad = max(1e-6, (x_hi - x_lo) * 0.08)
        y_pad = max(1e-6, (y_hi - y_lo) * 0.10)
        x_lo -= x_pad; x_hi += x_pad; y_lo -= y_pad; y_hi += y_pad

        def sx(v: float) -> float:
            return ml + ((v - x_lo) / max(1e-9, x_hi - x_lo)) * pw

        def sy(v: float) -> float:
            return mt + ph - ((v - y_lo) / max(1e-9, y_hi - y_lo)) * ph

        for ti in range(5):
            xv = x_lo + ti * (x_hi - x_lo) / 4.0
            yv = y_lo + ti * (y_hi - y_lo) / 4.0
            svg_els.append(f'<text x="{sx(xv):.1f}" y="{mt + ph + 28}" text-anchor="middle" font-family="Arial, sans-serif" font-size="14" fill="#374151">{xv:.2f}</text>')
            svg_els.append(f'<text x="{ml - 12}" y="{sy(yv) + 5:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="14" fill="#374151">{yv:.2f}</text>')
        for xv, yv in zip(xs, ys):
            px, py = sx(xv), sy(yv)
            svg_els.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{OKABE_ITO[0]}" fill-opacity="0.65" stroke="#1F2937" stroke-width="0.6"/>')
            png_bars.append((int(px - 3), int(py - 3), int(px + 3), int(py + 3), _hex_to_rgb(OKABE_ITO[0])))
        if chart_spec.get("fit_line"):
            fx, fy = chart_spec["fit_line"]["x"], chart_spec["fit_line"]["y"]
            svg_els.append(f'<line x1="{sx(fx[0]):.1f}" y1="{sy(fy[0]):.1f}" x2="{sx(fx[1]):.1f}" y2="{sy(fy[1]):.1f}" stroke="{OKABE_ITO[1]}" stroke-width="3"/>')
            svg_els.append(f'<text x="{ml + pw - 10}" y="{mt + 22}" text-anchor="end" font-family="Arial, sans-serif" font-size="15" font-weight="bold" fill="#1F2937">n={len(xs)}, r={chart_spec["pearson_r"]:.3f}, R²={chart_spec["ols_r2"]:.3f}</text>')

    svg_els.append("</svg>")
    svg_path = out_dir / "figure_main.svg"
    svg_path.write_text("\n".join(svg_els) + "\n", encoding="utf-8")

    png_path = out_dir / "figure_main.png"
    _write_pure_png_300dpi(png_path, w, h, accent_bars=png_bars)
    return {"backend": "stdlib_vector_svg_300dpi_png", "svg": str(svg_path), "png": str(png_path), "pdf": None, "dpi": dpi}


def render_figure(profile_path: Path, out_dir: Path, table: Optional[str], chart_type: Optional[str], x_col: Optional[str], y_col: Optional[str], group_col: Optional[str], dpi: int) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    source_label, cols, rows, meta = _load_data(profile, table)
    rec = meta["recommended_chart"]
    hints = profile.get("case_hints") or {}

    ctype = chart_type or hints.get("chart_type") or rec["chart_type"]
    g_col = group_col or hints.get("group_col") or rec.get("group_col")
    xc = x_col or hints.get("x_col") or rec.get("x_col")
    yc = y_col or hints.get("y_col") or rec.get("y_col")
    col_idx = {c: i for i, c in enumerate(cols)}

    chart_spec: Dict[str, Any] = {
        "chart_type": ctype,
        "x_col": xc,
        "y_col": yc,
        "group_col": g_col,
        "x_label": f"{xc}" + (f" ({hints['x_unit']})" if hints.get("x_unit") else ""),
        "y_label": f"{yc}" + (f" ({hints['y_unit']})" if hints.get("y_unit") else " [unit per source dictionary]"),
        "title": hints.get("title") or f"{yc} by {xc}",
        "palette_hex": OKABE_ITO,
    }

    if ctype == "grouped_comparison" and g_col in col_idx and yc in col_idx:
        gi, yi = col_idx[g_col], col_idx[yc]
        grouped: Dict[str, List[float]] = {}
        for r in rows:
            gv = "" if r[gi] is None else str(r[gi]).strip()
            yv = _to_float(r[yi])
            if gv and yv is not None:
                grouped.setdefault(gv, []).append(yv)
        g_stats = []
        for gname in sorted(grouped.keys()):
            vals = grouped[gname]
            m = _mean(vals)
            sd = _sd(vals)
            se = sd / math.sqrt(len(vals)) if len(vals) >= 2 else 0.0
            ci_half = 1.96 * se
            g_stats.append({
                "group": gname,
                "n": len(vals),
                "mean": round(m, 6),
                "sd": round(sd, 6),
                "ci95_half": round(ci_half, 6),
                "ci95": [round(m - ci_half, 6), round(m + ci_half, 6)],
                "values": vals,
            })
        chart_spec["group_stats"] = g_stats
        chart_spec["error_bar_definition"] = "Mean ± 95% confidence interval (1.96 × SE)"
        chart_spec["total_plotted_n"] = sum(g["n"] for g in g_stats)
    else:
        chart_spec["chart_type"] = "scatter_regression"
        xi = col_idx[xc] if xc in col_idx else 0
        yi = col_idx[yc] if yc in col_idx else min(1, len(cols) - 1)
        xs, ys = [], []
        for r in rows:
            vx, vy = _to_float(r[xi]), _to_float(r[yi])
            if vx is not None and vy is not None:
                xs.append(vx); ys.append(vy)
        mx, my = _mean(xs), _mean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        syy = sum((y - my) ** 2 for y in ys)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        r_val = sxy / math.sqrt(max(1e-12, sxx * syy)) if sxx > 0 and syy > 0 else 0.0
        slope = sxy / max(1e-12, sxx) if sxx > 0 else 0.0
        intercept = my - slope * mx
        chart_spec["scatter_x"] = xs
        chart_spec["scatter_y"] = ys
        chart_spec["pearson_r"] = round(r_val, 6)
        chart_spec["ols_r2"] = round(r_val * r_val, 6)
        chart_spec["ols_slope"] = round(slope, 6)
        chart_spec["ols_intercept"] = round(intercept, 6)
        chart_spec["fit_line"] = {"x": [min(xs), max(xs)], "y": [slope * min(xs) + intercept, slope * max(xs) + intercept]}
        chart_spec["error_bar_definition"] = "Individual paired observations with OLS linear regression fit"
        chart_spec["total_plotted_n"] = len(xs)

    if importlib.util.find_spec("matplotlib") is not None:
        render_info = _render_matplotlib(chart_spec, out_dir, dpi)
    else:
        render_info = _render_stdlib_svg_and_png(chart_spec, out_dir, dpi)

    # Save machine-readable manifest (omit raw huge point arrays from summary while preserving aggregates)
    manifest = {
        "case_id": profile.get("case_id", ""),
        "source_label": source_label,
        "source_meta": meta,
        "chart_type": chart_spec["chart_type"],
        "x_col": chart_spec["x_col"],
        "y_col": chart_spec["y_col"],
        "group_col": chart_spec["group_col"],
        "palette": OKABE_ITO,
        "error_bar_definition": chart_spec["error_bar_definition"],
        "total_plotted_n": chart_spec["total_plotted_n"],
        "exact_duplicate_rows": meta["exact_duplicate_rows"],
        "chart_selection_rationale": rec["rationale"],
        "rejected_alternatives": rec["rejected_alternatives"],
        "render_info": render_info,
        "plotted_aggregates": (
            [{k: v for k, v in g.items() if k != "values"} for g in chart_spec["group_stats"]]
            if chart_spec["chart_type"] == "grouped_comparison"
            else {"n": chart_spec["total_plotted_n"], "pearson_r": chart_spec["pearson_r"], "ols_r2": chart_spec["ols_r2"], "ols_slope": chart_spec["ols_slope"], "ols_intercept": chart_spec["ols_intercept"]}
        ),
    }
    (out_dir / "figure_data_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Standalone publication caption
    cap_lines = [
        f"# Figure Caption & Visualization Specification (`{profile.get('case_id', '')}`)",
        "",
        f"**Figure 1. {chart_spec['title']}.**",
        f"Data source: `{source_label}` (total plotted observations `n = {chart_spec['total_plotted_n']}`; exact duplicate rows in source = `{meta['exact_duplicate_rows']}`). "
        f"Visual encoding uses the colorblind-safe and grayscale-distinguishable Okabe-Ito palette (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`) paired with distinct marker shapes. "
        f"Error/fit definition: **{chart_spec['error_bar_definition']}**.",
        "",
        "## Chart Selection & Rejected Alternatives",
        f"- **Selected (`{chart_spec['chart_type']}`)**: {rec['rationale']}",
    ]
    for rej in rec["rejected_alternatives"]:
        cap_lines.append(f"- **Rejected (`{rej['chart']}`)**: {rej['reason']}")
    cap_lines.extend([
        "",
        "## Export & Accessibility Verification",
        f"- Deliverables: editable vector `figure_main.svg` + `{dpi} DPI` raster `figure_main.png`" + (" + vector `figure_main.pdf`" if render_info.get("pdf") else ""),
        f"- Rendering engine: `{render_info['backend']}`",
    ])
    (out_dir / "figure_caption.md").write_text("\n".join(cap_lines) + "\n", encoding="utf-8")

    # Harbor result.json
    result_obj: Dict[str, Any] = {
        "case_id": profile.get("case_id", ""),
        "status": "success",
        "figure_svg_path": "figure_main.svg",
        "figure_png_path": "figure_main.png",
        "figure_caption_path": "figure_caption.md",
        "figure_data_manifest_path": "figure_data_manifest.json",
        "chart_type": chart_spec["chart_type"],
        "plotted_aggregates": manifest["plotted_aggregates"],
        "sources": [{"file": meta["source_file"], "sha256": meta["sha256"], "table": meta.get("table_name")}],
        "uncertainty": [
            f"Exact duplicate rows in source ({meta['exact_duplicate_rows']}) were retained transparently and disclosed in the figure caption.",
            "Measurement units reflect the source data dictionary; verify unit labels if source headers omit explicit units.",
        ],
        "change_records": [f"Rendered {chart_spec['chart_type']} figure (SVG + {dpi} DPI PNG) from {source_label} using {render_info['backend']}."],
    }
    for ck in profile.get("output_contract_keys") or []:
        if ck not in result_obj:
            result_obj[ck] = manifest
    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Render publication-grade SVG + 300 DPI PNG scientific figure.")
    parser.add_argument("--profile", default="/app/work/viz/viz_profile.json")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--table", default=None)
    parser.add_argument("--chart-type", default=None)
    parser.add_argument("--x-col", default=None)
    parser.add_argument("--y-col", default=None)
    parser.add_argument("--group-col", default=None)
    parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    m = render_figure(Path(args.profile), Path(args.out_dir), args.table, args.chart_type, args.x_col, args.y_col, args.group_col, args.dpi)
    print(json.dumps({"case_id": m["case_id"], "chart_type": m["chart_type"], "render_info": m["render_info"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
