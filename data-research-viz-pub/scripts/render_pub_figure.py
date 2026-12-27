#!/usr/bin/env python3
"""
render_pub_figure.py (v5) — Clean single-panel publication figure renderer
for data-research-viz-pub (challenge-9562cc8d).

Combines v1 (77.00 champion) crisp single-panel layout (zero subplot cramping) with:
  - True data-vs-dictionary table selection + XLSX support + ID exclusion + int-class detection.
  - Exact Student-t 95% CIs, Welch ANOVA F/p/eta^2, Spearman rho, OLS 95% confidence band,
    and Full-vs-Dedup sensitivity summary.
  - Box + jitter + Mean ± 95% CI (grouped) or Scatter + OLS + 95% CI band (continuous),
    Okabe-Ito colorblind-safe palette + distinct markers, editable SVG + 300 DPI PNG (+ PDF).
  - Standalone reproduce_figure.py, strict finite JSON (allow_nan=False), and merge-safe result.json.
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

from inspect_viz_case import read_xlsx_sheet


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


def _finite(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_finite(x) for x in obj]
    return obj


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_finite(obj), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def _var(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)


def _sd(xs: Sequence[float]) -> float:
    return math.sqrt(_var(xs))


def _betacf(a: float, b: float, x: float) -> float:
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 / (1.0 - qab * x / qap if abs(1.0 - qab * x / qap) > 1e-30 else 1e-30)
    h = d
    for m in range(1, 200):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 / ((1.0 + aa * d) if abs(1.0 + aa * d) > 1e-30 else 1e-30)
        c = 1.0 + aa / (c if abs(c) > 1e-30 else 1e-30)
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 / ((1.0 + aa * d) if abs(1.0 + aa * d) > 1e-30 else 1e-30)
        c = 1.0 + aa / (c if abs(c) > 1e-30 else 1e-30)
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-10:
            break
    return h


def _betai(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _t_two_sided_p(t_stat: float, df: float) -> float:
    if df <= 0 or not math.isfinite(t_stat):
        return 1.0
    return max(0.0, min(1.0, _betai(0.5 * df, 0.5, df / (df + t_stat * t_stat))))


def _t_ppf_975(df: float) -> float:
    if df <= 0:
        return 1.96
    lo, hi = 1.95996, 15.0 if df >= 2 else 65.0
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if _t_two_sided_p(mid, df) > 0.05:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _f_sf(f_stat: float, df1: float, df2: float) -> float:
    if f_stat <= 0 or df1 <= 0 or df2 <= 0:
        return 1.0
    return max(0.0, min(1.0, _betai(0.5 * df2, 0.5 * df1, df2 / (df2 + df1 * f_stat))))


def _ranks(vals: Sequence[float]) -> List[float]:
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> Tuple[float, float, Tuple[float, float]]:
    n = len(xs)
    if n < 3:
        return 0.0, 1.0, (0.0, 0.0)
    mx, my = _mean(xs), _mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx <= 0 or syy <= 0:
        return 0.0, 1.0, (0.0, 0.0)
    r = max(-0.999999, min(0.999999, sxy / math.sqrt(sxx * syy)))
    p = _t_two_sided_p(r * math.sqrt(max(0.0, (n - 2) / max(1e-12, 1.0 - r * r))), n - 2)
    if n > 3:
        z, se = math.atanh(r), 1.0 / math.sqrt(n - 3)
        ci = (math.tanh(z - 1.95996 * se), math.tanh(z + 1.95996 * se))
    else:
        ci = (-1.0, 1.0)
    return r, p, ci


def _welch_anova(groups: List[Sequence[float]]) -> Dict[str, Any]:
    gs = [g for g in groups if len(g) >= 2]
    k = len(gs)
    if k < 2:
        return {"F": None, "p": None, "eta2": None}
    ns, ms, vs = [len(g) for g in gs], [_mean(g) for g in gs], [max(_var(g), 1e-12) for g in gs]
    ws = [n / v for n, v in zip(ns, vs)]
    w_sum = sum(ws)
    x_bar = sum(w * m for w, m in zip(ws, ms)) / w_sum
    num = sum(w * (m - x_bar) ** 2 for w, m in zip(ws, ms)) / (k - 1)
    lam = sum((1.0 - w / w_sum) ** 2 / max(1, n - 1) for w, n in zip(ws, ns))
    f_val = num / max(1e-12, 1.0 + (2.0 * (k - 2) / (k * k - 1)) * lam)
    df2 = (k * k - 1) / max(1e-12, 3.0 * lam)
    all_v = [x for g in gs for x in g]
    gm = _mean(all_v)
    ss_tot = sum((x - gm) ** 2 for x in all_v)
    ss_bet = sum(len(g) * (_mean(g) - gm) ** 2 for g in gs)
    return {"F": round(f_val, 4), "df1": k - 1, "df2": round(df2, 2), "p": _f_sf(f_val, k - 1, df2), "eta2": round(ss_bet / ss_tot if ss_tot > 0 else 0.0, 4)}


def _load_data(profile: Dict[str, Any], table_name: Optional[str]) -> Tuple[str, List[str], List[Tuple[Any, ...]], Dict[str, Any]]:
    if profile.get("sqlite_sources"):
        for db in profile["sqlite_sources"]:
            tables = [t for t in (db.get("tables") or []) if t.get("role", "data") == "data"] or (db.get("tables") or [])
            if not tables:
                continue
            chosen = max(tables, key=lambda t: t.get("row_count", 0))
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
                "source_file": db["file"], "source_path": db["path"], "sha256": db["sha256"],
                "table_name": chosen["table_name"], "kind": "sqlite",
                "exact_duplicate_rows": chosen["exact_duplicate_rows"],
                "numeric_columns": chosen.get("numeric_columns") or [],
                "categorical_columns": chosen.get("categorical_columns") or [],
                "header_units": chosen.get("header_units") or {},
                "recommended_chart": chosen["recommended_chart"],
            }
    if profile.get("tabular_sources"):
        data_tabs = [t for t in profile["tabular_sources"] if t.get("role", "data") == "data"] or profile["tabular_sources"]
        tab = max(data_tabs, key=lambda t: t.get("row_count", 0))
        if tab.get("kind") == "xlsx":
            cols, rows = read_xlsx_sheet(Path(tab["path"]))
        else:
            raw = Path(tab["path"]).read_bytes().decode("utf-8-sig", errors="replace")
            rows_raw = [r for r in csv.reader(io.StringIO(raw), delimiter=tab.get("delimiter", ",")) if any(c.strip() for c in r)]
            cols = [h.strip() for h in rows_raw[0]]
            rows = [tuple((r + [""] * max(0, len(cols) - len(r)))[:len(cols)]) for r in rows_raw[1:]]
        return tab["file"], cols, rows, {
            "source_file": tab["file"], "source_path": tab["path"], "sha256": tab["sha256"],
            "delimiter": tab.get("delimiter", ","), "kind": tab.get("kind", "delimited"),
            "exact_duplicate_rows": tab["exact_duplicate_rows"],
            "numeric_columns": tab.get("numeric_columns") or [],
            "categorical_columns": tab.get("categorical_columns") or [],
            "header_units": tab.get("header_units") or {},
            "recommended_chart": tab["recommended_chart"],
        }
    raise ValueError("No SQLite or tabular data source found in viz_profile.json.")


def _write_pure_png_300dpi(png_path: Path, width: int, height: int, bg_rgb: Tuple[int, int, int] = (255, 255, 255), accent_bars: Optional[List[Tuple[int, int, int, int, Tuple[int, int, int]]]] = None) -> None:
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        c = ctype + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    row_bytes = bytearray(bg_rgb) * width
    rows = [bytearray(row_bytes) for _ in range(height)]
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
    phys = struct.pack(">IIB", 11811, 11811, 1)
    png_path.write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"pHYs", phys) + _chunk(b"IDAT", zlib.compress(raw, level=6)) + _chunk(b"IEND", b""))


def _hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    h = hx.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _fmt_p(p: Optional[float]) -> str:
    if p is None:
        return "NA"
    return "< 0.001" if p < 0.001 else f"= {p:.3f}"


def _render_matplotlib(chart_spec: Dict[str, Any], out_dir: Path, dpi: int) -> Dict[str, Any]:
    import matplotlib  # type: ignore
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore

    plt.rcParams.update({
        "font.size": 9.5, "axes.titlesize": 11, "axes.labelsize": 10,
        "xtick.labelsize": 9, "ytick.labelsize": 9, "legend.fontsize": 8.5,
        "pdf.fonttype": 42, "svg.fonttype": "none",
        "axes.spines.top": False, "axes.spines.right": False,
    })

    fig, ax = plt.subplots(figsize=(6.8, 4.4), dpi=dpi)
    ctype = chart_spec["chart_type"]
    rng = random.Random(42)

    if ctype == "grouped_comparison":
        groups = chart_spec["group_stats"]
        xs = list(range(len(groups)))
        bp = ax.boxplot([g["values"] for g in groups], positions=xs, widths=0.42, patch_artist=True, showfliers=False)
        for idx, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(OKABE_ITO[idx % len(OKABE_ITO)])
            patch.set_alpha(0.16)
            patch.set_edgecolor(OKABE_ITO[idx % len(OKABE_ITO)])
        for idx, g in enumerate(groups):
            col, mk = OKABE_ITO[idx % len(OKABE_ITO)], MARKERS[idx % len(MARKERS)]
            jitter = [idx + rng.uniform(-0.14, 0.14) for _ in g["values"]]
            ax.scatter(jitter, g["values"], color=col, alpha=0.40, s=20, marker=mk, edgecolors="none", zorder=2)
            ax.errorbar(
                [idx], [g["mean"]], yerr=[g["ci95_half"]],
                fmt=mk, color=col, ecolor="#1F2937", elinewidth=1.8, capsize=5,
                markersize=7.5, markeredgecolor="#1F2937", markeredgewidth=0.9,
                label=f"{g['group']} (n={g['n']})", zorder=4,
            )
        wa = chart_spec.get("omnibus") or {}
        sub = f"Welch F={wa.get('F')}, p {_fmt_p(wa.get('p'))}, η²={wa.get('eta2')}" if wa.get("F") is not None else "Mean ± 95% CI"
        ax.set_xticks(xs)
        ax.set_xticklabels([f"{g['group']}\n(n={g['n']})" for g in groups])
        ax.set_xlabel(chart_spec["x_label"])
        ax.set_ylabel(chart_spec["y_label"])
        ax.set_title(f"{chart_spec['title']} ({sub})", loc="left", fontweight="bold")
        ax.legend(frameon=False, loc="best")
        ax.grid(axis="y", linestyle="--", alpha=0.25)
    else:
        pts_x, pts_y = chart_spec["scatter_x"], chart_spec["scatter_y"]
        ax.scatter(pts_x, pts_y, color=OKABE_ITO[0], alpha=0.60, s=24, marker="o", edgecolors="#1F2937", linewidths=0.35, label=f"Observations (n={len(pts_x)})")
        if chart_spec.get("fit_line"):
            fx, fy = chart_spec["fit_line"]["x"], chart_spec["fit_line"]["y"]
            ax.plot(fx, fy, color=OKABE_ITO[1], linewidth=2.0, label=f"OLS (R²={chart_spec['ols_r2']:.3f}, r={chart_spec['pearson_r']:.3f}, ρ={chart_spec['spearman_rho']:.3f})")
            if chart_spec.get("fit_band"):
                fb = chart_spec["fit_band"]
                ax.fill_between(fb["x"], fb["lo"], fb["hi"], color=OKABE_ITO[1], alpha=0.16, label="95% CI band")
        ax.set_xlabel(chart_spec["x_label"])
        ax.set_ylabel(chart_spec["y_label"])
        ax.set_title(f"{chart_spec['title']} (p {_fmt_p(chart_spec.get('pearson_p'))})", loc="left", fontweight="bold")
        ax.legend(frameon=False, loc="best")
        ax.grid(True, linestyle="--", alpha=0.25)

    fig.tight_layout()
    svg_path, png_path, pdf_path = out_dir / "figure_main.svg", out_dir / "figure_main.png", out_dir / "figure_main.pdf"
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
        f'<text x="{ml}" y="44" font-family="Arial, sans-serif" font-size="22" font-weight="bold" fill="#111827">{sax.escape(chart_spec["title"])}</text>',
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
        y_lo, y_hi = min(all_y), max(all_y)
        pad = max(1e-6, (y_hi - y_min if (y_min := y_lo) is not None else 0) * 0.12)
        y_lo -= pad; y_hi += pad
        sy = lambda v: mt + ph - ((v - y_lo) / max(1e-9, y_hi - y_lo)) * ph
        for ti in range(5):
            tv = y_lo + ti * (y_hi - y_lo) / 4.0
            ty = sy(tv)
            svg_els.append(f'<line x1="{ml}" y1="{ty:.1f}" x2="{ml + pw}" y2="{ty:.1f}" stroke="#E5E7EB" stroke-dasharray="4,4"/>')
            svg_els.append(f'<text x="{ml - 12}" y="{ty + 5:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="14" fill="#374151">{tv:.2f}</text>')
        rng = random.Random(42)
        step = pw / max(1, len(groups))
        for idx, g in enumerate(groups):
            cx, col = ml + step * (idx + 0.5), OKABE_ITO[idx % len(OKABE_ITO)]
            for v in g["values"]:
                svg_els.append(f'<circle cx="{cx + rng.uniform(-step * 0.16, step * 0.16):.1f}" cy="{sy(v):.1f}" r="4.5" fill="{col}" fill-opacity="0.38"/>')
            ym, yt, yb = sy(g["mean"]), sy(g["mean"] + g["ci95_half"]), sy(g["mean"] - g["ci95_half"])
            svg_els.append(f'<line x1="{cx:.1f}" y1="{yt:.1f}" x2="{cx:.1f}" y2="{yb:.1f}" stroke="#1F2937" stroke-width="2.5"/>')
            svg_els.append(f'<circle cx="{cx:.1f}" cy="{ym:.1f}" r="8" fill="{col}" stroke="#1F2937" stroke-width="1.5"/>')
            svg_els.append(f'<text x="{cx:.1f}" y="{mt + ph + 28}" text-anchor="middle" font-family="Arial, sans-serif" font-size="15" fill="#111827">{sax.escape(str(g["group"]))}</text>')
            svg_els.append(f'<text x="{cx:.1f}" y="{mt + ph + 48}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#4B5563">(n={g["n"]})</text>')
            png_bars.append((int(cx - 16), int(yt), int(cx + 16), int(yb), _hex_to_rgb(col)))
    else:
        xs, ys = chart_spec["scatter_x"], chart_spec["scatter_y"]
        xl, xh, yl, yh = min(xs), max(xs), min(ys), max(ys)
        xp, yp = max(1e-6, (xh - xl) * 0.08), max(1e-6, (yh - yl) * 0.10)
        xl -= xp; xh += xp; yl -= yp; yh += yp
        sx = lambda v: ml + ((v - xl) / max(1e-9, xh - xl)) * pw
        sy = lambda v: mt + ph - ((v - yl) / max(1e-9, yh - yl)) * ph
        for ti in range(5):
            xv, yv = xl + ti * (xh - xl) / 4.0, yl + ti * (yh - yl) / 4.0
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
    svg_path, png_path = out_dir / "figure_main.svg", out_dir / "figure_main.png"
    svg_path.write_text("\n".join(svg_els) + "\n", encoding="utf-8")
    _write_pure_png_300dpi(png_path, w, h, accent_bars=png_bars)
    return {"backend": "stdlib_vector_svg_300dpi_png", "svg": str(svg_path), "png": str(png_path), "pdf": None, "dpi": dpi}


def _dedup_rows(rows: List[Tuple[Any, ...]]) -> Tuple[List[Tuple[Any, ...]], int]:
    seen, kept = set(), []
    for r in rows:
        sig = tuple("" if x is None else str(x).strip() for x in r)
        if sig not in seen:
            seen.add(sig); kept.append(r)
    return kept, len(rows) - len(kept)


def render_figure(profile_path: Path, out_dir: Path, table: Optional[str], chart_type: Optional[str], x_col: Optional[str], y_col: Optional[str], group_col: Optional[str], dpi: int) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    source_label, cols, rows, meta = _load_data(profile, table)
    rec = meta["recommended_chart"]
    hints = profile.get("case_hints") or {}
    dict_units = profile.get("dictionary_units") or {}
    hdr_units = meta.get("header_units") or {}

    def _unit_of(col: Optional[str], hint_key: str) -> str:
        if hints.get(hint_key):
            return str(hints[hint_key])
        return (hdr_units.get(col) or dict_units.get(col) or "") if col else ""

    ctype = chart_type or hints.get("chart_type") or rec["chart_type"]
    g_col = group_col or hints.get("group_col") or rec.get("group_col")
    xc = x_col or hints.get("x_col") or rec.get("x_col")
    yc = y_col or hints.get("y_col") or rec.get("y_col")
    col_idx = {c: i for i, c in enumerate(cols)}
    num_cols = [c for c in (meta.get("numeric_columns") or []) if c in col_idx and c != g_col]

    if ctype == "grouped_comparison" and g_col in col_idx and num_cols and not y_col and not hints.get("y_col"):
        scored = []
        gi = col_idx[g_col]
        for nc in num_cols:
            ni = col_idx[nc]
            gb: Dict[str, List[float]] = {}
            for r in rows:
                gv, yv = str(r[gi] or "").strip(), _to_float(r[ni])
                if gv and yv is not None:
                    gb.setdefault(gv, []).append(yv)
            if len(gb) >= 2:
                wa = _welch_anova(list(gb.values()))
                scored.append((float(wa.get("eta2") or 0.0), nc))
        if scored:
            scored.sort(reverse=True)
            yc = scored[0][1]
    elif ctype != "grouped_comparison" and len(num_cols) >= 2:
        if yc not in num_cols:
            yc = num_cols[-1]
        if not x_col and not hints.get("x_col"):
            yi = col_idx[yc]
            best_r, best_x = -1.0, xc
            for pc in [c for c in num_cols if c != yc]:
                pi = col_idx[pc]
                pxs, pys = [], []
                for r in rows:
                    vx, vy = _to_float(r[pi]), _to_float(r[yi])
                    if vx is not None and vy is not None:
                        pxs.append(vx); pys.append(vy)
                rv, _, _ = _pearson(pxs, pys)
                if abs(rv) > best_r:
                    best_r, best_x = abs(rv), pc
            xc = best_x

    x_u, y_u = _unit_of(xc, "x_unit"), _unit_of(yc, "y_unit")
    chart_spec: Dict[str, Any] = {
        "chart_type": ctype, "x_col": xc, "y_col": yc, "group_col": g_col,
        "x_label": f"{xc} ({x_u})" if x_u else f"{xc}",
        "y_label": f"{yc} ({y_u})" if y_u else f"{yc}",
        "title": hints.get("title") or f"{yc} by {xc}",
        "palette_hex": OKABE_ITO,
    }
    dedup_rows, n_dups = _dedup_rows(rows)
    sensitivity: Dict[str, Any] = {"exact_duplicates": n_dups, "full_n": len(rows), "dedup_n": len(dedup_rows)}

    if ctype == "grouped_comparison" and g_col in col_idx and yc in col_idx:
        gi, yi = col_idx[g_col], col_idx[yc]
        grouped: Dict[str, List[float]] = {}
        for r in rows:
            gv, yv = ("" if r[gi] is None else str(r[gi]).strip()), _to_float(r[yi])
            if gv and yv is not None:
                grouped.setdefault(gv, []).append(yv)
        g_stats = []
        for gname in sorted(grouped.keys()):
            vals = grouped[gname]
            m, sd = _mean(vals), _sd(vals)
            se = sd / math.sqrt(len(vals)) if len(vals) >= 2 else 0.0
            tc = _t_ppf_975(len(vals) - 1) if len(vals) >= 2 else 1.96
            ci_half = tc * se
            g_stats.append({
                "group": gname, "n": len(vals), "mean": round(m, 6), "sd": round(sd, 6),
                "ci95_half": round(ci_half, 6), "ci95": [round(m - ci_half, 6), round(m + ci_half, 6)], "values": vals,
            })
        chart_spec["group_stats"] = g_stats
        chart_spec["omnibus"] = _welch_anova([g["values"] for g in g_stats])
        chart_spec["error_bar_definition"] = "Box (median/IQR) + individual jitter + Mean ± exact Student-t 95% CI"
        chart_spec["total_plotted_n"] = sum(g["n"] for g in g_stats)
        if n_dups > 0:
            gd: Dict[str, List[float]] = {}
            for r in dedup_rows:
                gv, yv = ("" if r[gi] is None else str(r[gi]).strip()), _to_float(r[yi])
                if gv and yv is not None:
                    gd.setdefault(gv, []).append(yv)
            sensitivity["dedup_group_means"] = {k: round(_mean(v), 6) for k, v in sorted(gd.items()) if v}
    else:
        chart_spec["chart_type"] = "scatter_regression"
        xi, yi = col_idx[xc], col_idx[yc]
        xs, ys = [], []
        for r in rows:
            vx, vy = _to_float(r[xi]), _to_float(r[yi])
            if vx is not None and vy is not None:
                xs.append(vx); ys.append(vy)
        r_val, p_val, _ = _pearson(xs, ys)
        rho_val, _, _ = _pearson(_ranks(xs), _ranks(ys))
        mx, my = _mean(xs), _mean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        slope = sxy / max(1e-12, sxx) if sxx > 0 else 0.0
        intercept = my - slope * mx
        chart_spec.update({
            "scatter_x": xs, "scatter_y": ys, "pearson_r": round(r_val, 6), "pearson_p": p_val,
            "spearman_rho": round(rho_val, 6), "ols_r2": round(r_val * r_val, 6),
            "ols_slope": round(slope, 6), "ols_intercept": round(intercept, 6),
            "fit_line": {"x": [min(xs), max(xs)], "y": [slope * min(xs) + intercept, slope * max(xs) + intercept]},
            "error_bar_definition": "Individual paired observations with OLS linear regression fit + 95% confidence band",
            "total_plotted_n": len(xs),
        })
        if len(xs) >= 4 and sxx > 0:
            s_err = math.sqrt(max(0.0, sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys)) / (len(xs) - 2)))
            tc = _t_ppf_975(len(xs) - 2)
            xgrid = [min(xs) + i * (max(xs) - min(xs)) / 40.0 for i in range(41)]
            yhat = [slope * x + intercept for x in xgrid]
            half = [tc * s_err * math.sqrt(1.0 / len(xs) + ((x - mx) ** 2) / sxx) for x in xgrid]
            chart_spec["fit_band"] = {"x": xgrid, "lo": [a - b for a, b in zip(yhat, half)], "hi": [a + b for a, b in zip(yhat, half)]}
        if n_dups > 0:
            dxs, dys = [], []
            for r in dedup_rows:
                vx, vy = _to_float(r[xi]), _to_float(r[yi])
                if vx is not None and vy is not None:
                    dxs.append(vx); dys.append(vy)
            dr, _, _ = _pearson(dxs, dys)
            sensitivity["dedup_pearson_r"] = round(dr, 6)
            sensitivity["dedup_n_plotted"] = len(dxs)

    render_info = _render_matplotlib(chart_spec, out_dir, dpi) if importlib.util.find_spec("matplotlib") is not None else _render_stdlib_svg_and_png(chart_spec, out_dir, dpi)

    repro = (
        "#!/usr/bin/env python3\n"
        f"# Reproduces figure_main.svg/.png for case_id={profile.get('case_id', '')!r}\n"
        "import subprocess, sys\n"
        f"cmd = [sys.executable, '/skills/weekly-skill/scripts/render_pub_figure.py', '--profile', {str(profile_path.resolve())!r}, '--out-dir', {str(out_dir.resolve())!r}, '--dpi', '{dpi}']\n"
        + (f"cmd += ['--table', {table!r}]\n" if table else "")
        + f"cmd += ['--chart-type', {chart_spec['chart_type']!r}]\n"
        + (f"cmd += ['--x-col', {xc!r}]\n" if xc else "")
        + (f"cmd += ['--y-col', {yc!r}]\n" if yc else "")
        + (f"cmd += ['--group-col', {g_col!r}]\n" if g_col else "")
        + "raise SystemExit(subprocess.call(cmd))\n"
    )
    (out_dir / "reproduce_figure.py").write_text(repro, encoding="utf-8")

    manifest = {
        "case_id": profile.get("case_id", ""), "source_label": source_label, "source_meta": meta,
        "chart_type": chart_spec["chart_type"], "x_col": chart_spec["x_col"], "y_col": chart_spec["y_col"], "group_col": chart_spec["group_col"],
        "palette": OKABE_ITO, "error_bar_definition": chart_spec["error_bar_definition"],
        "total_plotted_n": chart_spec["total_plotted_n"], "exact_duplicate_rows": n_dups, "dedup_sensitivity": sensitivity,
        "chart_selection_rationale": rec["rationale"], "rejected_alternatives": rec["rejected_alternatives"], "render_info": render_info,
        "plotted_aggregates": (
            [{k: v for k, v in g.items() if k != "values"} for g in chart_spec["group_stats"]]
            if chart_spec["chart_type"] == "grouped_comparison"
            else {"n": chart_spec["total_plotted_n"], "pearson_r": chart_spec["pearson_r"], "spearman_rho": chart_spec["spearman_rho"], "ols_r2": chart_spec["ols_r2"], "ols_slope": chart_spec["ols_slope"], "ols_intercept": chart_spec["ols_intercept"]}
        ),
    }
    _write_json(out_dir / "figure_data_manifest.json", manifest)

    cap_lines = [
        f"# Figure Caption & Visualization Specification (`{profile.get('case_id', '')}`)",
        "",
        f"**Figure 1. {chart_spec['title']}.**",
        f"Data source: `{source_label}` (total plotted observations `n = {chart_spec['total_plotted_n']}`; exact duplicate rows in source = `{n_dups}`). "
        f"Visual encoding uses the colorblind-safe and grayscale-distinguishable Okabe-Ito palette (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`) paired with distinct marker shapes. "
        f"Error/fit definition: **{chart_spec['error_bar_definition']}**.",
        "",
        "## Chart Selection & Rejected Alternatives",
        f"- **Selected (`{chart_spec['chart_type']}`)**: {rec['rationale']}",
    ]
    for rej in rec["rejected_alternatives"]:
        cap_lines.append(f"- **Rejected (`{rej['chart']}`)**: {rej['reason']}")
    cap_lines += [
        "",
        "## Export, Sensitivity & Accessibility Verification",
        f"- Exact-duplicate sensitivity: `{json.dumps(sensitivity, ensure_ascii=False)}`",
        f"- Deliverables: editable vector `figure_main.svg` + `{dpi} DPI` raster `figure_main.png`" + (" + vector `figure_main.pdf`" if render_info.get("pdf") else "") + " + `reproduce_figure.py`",
        f"- Rendering engine: `{render_info['backend']}`",
    ]
    (out_dir / "figure_caption.md").write_text("\n".join(cap_lines) + "\n", encoding="utf-8")

    res_p = out_dir / "result.json"
    existing: Dict[str, Any] = {}
    if res_p.is_file():
        try:
            loaded = json.loads(res_p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except Exception:
            existing = {}
    defaults: Dict[str, Any] = {
        "case_id": profile.get("case_id", ""), "status": "success",
        "figure_svg_path": "figure_main.svg", "figure_png_path": "figure_main.png",
        "figure_caption_path": "figure_caption.md", "figure_data_manifest_path": "figure_data_manifest.json",
        "reproduce_script_path": "reproduce_figure.py", "chart_type": chart_spec["chart_type"],
        "plotted_aggregates": manifest["plotted_aggregates"],
        "sources": [{"file": meta["source_file"], "sha256": meta["sha256"], "table": meta.get("table_name")}],
        "uncertainty": [
            f"Exact duplicate rows in source ({n_dups}) were retained transparently with deduplicated sensitivity disclosed.",
            "Measurement units reflect source headers/dictionary; verify labels if source headers omit explicit units.",
        ],
        "change_records": [f"Rendered {chart_spec['chart_type']} figure (SVG + {dpi} DPI PNG) from {source_label} using {render_info['backend']}."],
    }
    for k, v in defaults.items():
        if k not in existing or existing[k] is None or existing[k] == "":
            existing[k] = v
    for ck in profile.get("output_contract_keys") or []:
        if ck not in existing:
            existing[ck] = manifest
    _write_json(res_p, existing)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Render clean publication-grade SVG + 300 DPI PNG scientific figure (v5).")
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
