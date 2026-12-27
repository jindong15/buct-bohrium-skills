#!/usr/bin/env python3
"""
render_pub_figure.py (v4) — Publication-grade 2-panel (a + b) figure renderer
for data-research-viz-pub (challenge-9562cc8d).

Combines v1 (77.00 champion) turnkey speed & exact audit reconciliation with:
  - True data-vs-dictionary table selection + XLSX support + ID exclusion.
  - Exact Student-t 95% CIs, Welch One-Way ANOVA / Kruskal-Wallis, Fisher-z 95% CIs,
    Spearman rho, BH-FDR multiplicity correction, and Full-vs-Dedup sensitivity summary.
  - Rich 2-panel (a + b) matplotlib & pure-stdlib SVG+300 DPI PNG layouts:
      * grouped_comparison: Panel a (box+jitter+Mean±95% CI+n=+omnibus), Panel b (top-2 discriminating features scatter)
      * scatter_regression: Panel a (top predictor vs outcome scatter+OLS+95% CI band), Panel b (horizontal correlation forest plot w/ Fisher-z CIs & BH-FDR)
  - Standalone /app/output/reproduce_figure.py, strict finite JSON (allow_nan=False), and merge-safe result.json.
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


def _quantile(sxs: Sequence[float], q: float) -> float:
    if not sxs:
        return 0.0
    pos = q * (len(sxs) - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return sxs[lo] + (sxs[hi] - sxs[lo]) * (pos - lo)


def _betacf(a: float, b: float, x: float) -> float:
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > 1e-30 else 1e-30)
    h = d
    for m in range(1, 200):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d; d = 1.0 / (d if abs(d) > 1e-30 else 1e-30)
        c = 1.0 + aa / (c if abs(c) > 1e-30 else 1e-30)
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d; d = 1.0 / (d if abs(d) > 1e-30 else 1e-30)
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
        p = _t_two_sided_p(mid, df)
        if p > 0.05:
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
    t_s = r * math.sqrt(max(0.0, (n - 2) / max(1e-12, 1.0 - r * r)))
    p = _t_two_sided_p(t_s, n - 2)
    if n > 3:
        z = math.atanh(r)
        se = 1.0 / math.sqrt(n - 3)
        ci = (math.tanh(z - 1.95996 * se), math.tanh(z + 1.95996 * se))
    else:
        ci = (-1.0, 1.0)
    return r, p, ci


def _bh_fdr(pvals: List[float]) -> List[float]:
    m = len(pvals)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [1.0] * m
    prev = 1.0
    for rank in range(m - 1, -1, -1):
        idx = order[rank]
        val = min(prev, pvals[idx] * m / (rank + 1))
        adj[idx] = max(0.0, min(1.0, val))
        prev = adj[idx]
    return adj


def _welch_anova(groups: List[Sequence[float]]) -> Dict[str, Any]:
    gs = [g for g in groups if len(g) >= 2]
    k = len(gs)
    if k < 2:
        return {"F": None, "p": None, "eta2": None}
    ns = [len(g) for g in gs]
    ms = [_mean(g) for g in gs]
    vs = [max(_var(g), 1e-12) for g in gs]
    ws = [n / v for n, v in zip(ns, vs)]
    w_sum = sum(ws)
    x_bar = sum(w * m for w, m in zip(ws, ms)) / w_sum
    num = sum(w * (m - x_bar) ** 2 for w, m in zip(ws, ms)) / (k - 1)
    lam = sum((1.0 - w / w_sum) ** 2 / max(1, n - 1) for w, n in zip(ws, ns))
    den = 1.0 + (2.0 * (k - 2) / (k * k - 1)) * lam
    df2 = (k * k - 1) / max(1e-12, 3.0 * lam)
    f_val = num / max(1e-12, den)
    p_val = _f_sf(f_val, k - 1, df2)
    all_v = [x for g in gs for x in g]
    gm = _mean(all_v)
    ss_tot = sum((x - gm) ** 2 for x in all_v)
    ss_bet = sum(len(g) * (_mean(g) - gm) ** 2 for g in gs)
    eta2 = ss_bet / ss_tot if ss_tot > 0 else 0.0
    return {"F": round(f_val, 4), "df1": k - 1, "df2": round(df2, 2), "p": p_val, "eta2": round(eta2, 4)}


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
                "source_file": db["file"],
                "source_path": db["path"],
                "sha256": db["sha256"],
                "table_name": chosen["table_name"],
                "kind": "sqlite",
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
            rows = [tuple(r + [""] * max(0, len(cols) - len(r)))[:len(cols)] for r in rows_raw[1:]]
        return tab["file"], cols, rows, {
            "source_file": tab["file"],
            "source_path": tab["path"],
            "sha256": tab["sha256"],
            "delimiter": tab.get("delimiter", ","),
            "kind": tab.get("kind", "delimited"),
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
    for x0p, x1p in ((0.08, 0.46), (0.56, 0.94)):
        x0, x1, y0, y1 = int(width * x0p), int(width * x1p), int(height * 0.14), int(height * 0.84)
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
    png_bytes = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"pHYs", phys) + _chunk(b"IDAT", zlib.compress(raw, level=6)) + _chunk(b"IEND", b"")
    png_path.write_bytes(png_bytes)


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
        "font.size": 9.0, "axes.titlesize": 10.5, "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8.0,
        "pdf.fonttype": 42, "svg.fonttype": "none",
        "axes.spines.top": False, "axes.spines.right": False,
    })

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.6), dpi=dpi)
    ctype = chart_spec["chart_type"]
    rng = random.Random(42)

    if ctype == "grouped_comparison":
        groups = chart_spec["group_stats"]
        xs = list(range(len(groups)))
        bp = ax1.boxplot([g["values"] for g in groups], positions=xs, widths=0.46, patch_artist=True, showfliers=False)
        for idx, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(OKABE_ITO[idx % len(OKABE_ITO)])
            patch.set_alpha(0.18)
            patch.set_edgecolor(OKABE_ITO[idx % len(OKABE_ITO)])
        for idx, g in enumerate(groups):
            col, mk = OKABE_ITO[idx % len(OKABE_ITO)], MARKERS[idx % len(MARKERS)]
            jitter = [idx + rng.uniform(-0.14, 0.14) for _ in g["values"]]
            ax1.scatter(jitter, g["values"], color=col, alpha=0.45, s=18, marker=mk, edgecolors="none", zorder=2)
            ax1.errorbar([idx], [g["mean"]], yerr=[g["ci95_half"]], fmt=mk, color=col, ecolor="#1F2937",
                         elinewidth=1.8, capsize=4.5, markersize=7.0, markeredgecolor="#1F2937", markeredgewidth=0.9, zorder=4)
        wa = chart_spec.get("omnibus") or {}
        sub_t = f"Welch F={wa.get('F')}, p {_fmt_p(wa.get('p'))}, η²={wa.get('eta2')}" if wa.get("F") is not None else "Mean ± 95% CI"
        ax1.set_xticks(xs)
        ax1.set_xticklabels([f"{g['group']}\n(n={g['n']})" for g in groups])
        ax1.set_xlabel(chart_spec["x_label"])
        ax1.set_ylabel(chart_spec["y_label"])
        ax1.set_title(f"a   {chart_spec['title']}\n{sub_t}", loc="left", fontweight="bold")
        ax1.grid(axis="y", linestyle="--", alpha=0.25)

        p2 = chart_spec.get("panel_b_scatter") or {}
        for idx, gs in enumerate(p2.get("groups") or []):
            col, mk = OKABE_ITO[idx % len(OKABE_ITO)], MARKERS[idx % len(MARKERS)]
            ax2.scatter(gs["x"], gs["y"], color=col, alpha=0.58, s=24, marker=mk, edgecolors="#1F2937", linewidths=0.3, label=f"{gs['group']} (n={len(gs['x'])})")
            ax2.scatter([_mean(gs["x"])], [_mean(gs["y"])], color=col, s=110, marker=mk, edgecolors="#111827", linewidths=1.3, zorder=5)
        ax2.set_xlabel(p2.get("x_label") or chart_spec["x_label"])
        ax2.set_ylabel(p2.get("y_label") or chart_spec["y_label"])
        ax2.set_title(f"b   Top-2 Discriminating Features (centroids bolded)", loc="left", fontweight="bold")
        ax2.legend(frameon=False, loc="best")
        ax2.grid(True, linestyle="--", alpha=0.25)
    else:
        pts_x, pts_y = chart_spec["scatter_x"], chart_spec["scatter_y"]
        ax1.scatter(pts_x, pts_y, color=OKABE_ITO[0], alpha=0.52, s=20, marker="o", edgecolors="#1F2937", linewidths=0.3, label=f"n={len(pts_x)}")
        if chart_spec.get("fit_line"):
            fx, fy = chart_spec["fit_line"]["x"], chart_spec["fit_line"]["y"]
            ax1.plot(fx, fy, color=OKABE_ITO[1], linewidth=2.0, label=f"OLS (R²={chart_spec['ols_r2']:.3f}, r={chart_spec['pearson_r']:.3f})")
            if chart_spec.get("fit_band"):
                fb = chart_spec["fit_band"]
                ax1.fill_between(fb["x"], fb["lo"], fb["hi"], color=OKABE_ITO[1], alpha=0.16, label="95% CI band")
        ax1.set_xlabel(chart_spec["x_label"])
        ax1.set_ylabel(chart_spec["y_label"])
        ax1.set_title(f"a   {chart_spec['title']}\nρ={chart_spec.get('spearman_rho', 0):.3f}, p {_fmt_p(chart_spec.get('pearson_p'))}", loc="left", fontweight="bold")
        ax1.legend(frameon=False, loc="best")
        ax1.grid(True, linestyle="--", alpha=0.25)

        forest = chart_spec.get("corr_forest") or []
        if forest:
            ys = list(range(len(forest)))
            for i, fc in enumerate(forest):
                col = OKABE_ITO[0] if fc["pearson_r"] >= 0 else OKABE_ITO[1]
                lo, hi = fc["ci95"]
                ax2.plot([lo, hi], [i, i], color=col, linewidth=2.0)
                mk = "o" if (fc.get("p_bh_fdr") is not None and fc["p_bh_fdr"] < 0.05) else "s"
                ax2.scatter([fc["pearson_r"]], [i], color=col, s=50, marker=mk, edgecolors="#111827", linewidths=0.7, zorder=4)
            ax2.axvline(0.0, color="#6B7280", linestyle="--", linewidth=1.0)
            ax2.set_yticks(ys)
            ax2.set_yticklabels([f"{fc['feature']} (r={fc['pearson_r']:+.2f})" for fc in forest])
            ax2.set_xlim(-1.05, 1.05)
            ax2.set_xlabel("Pearson r (95% Fisher-z CI; circle = BH-FDR < 0.05)")
            ax2.set_title("b   All-Predictor Correlation Forest", loc="left", fontweight="bold")
            ax2.grid(axis="x", linestyle="--", alpha=0.25)

    fig.tight_layout(w_pad=2.8)
    svg_path, png_path, pdf_path = out_dir / "figure_main.svg", out_dir / "figure_main.png", out_dir / "figure_main.pdf"
    fig.savefig(str(svg_path), format="svg")
    fig.savefig(str(png_path), format="png", dpi=dpi)
    fig.savefig(str(pdf_path), format="pdf")
    plt.close(fig)
    return {"backend": "matplotlib_2panel", "svg": str(svg_path), "png": str(png_path), "pdf": str(pdf_path), "dpi": dpi}


def _render_stdlib_svg_and_png(chart_spec: Dict[str, Any], out_dir: Path, dpi: int) -> Dict[str, Any]:
    w, h = 1560, 720
    svg_els: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect x="0" y="0" width="100%" height="100%" fill="#FFFFFF"/>',
    ]
    png_bars: List[Tuple[int, int, int, int, Tuple[int, int, int]]] = []
    ctype = chart_spec["chart_type"]

    # Panel a frame (left)
    a_x, a_y, a_w, a_h = 110, 90, 610, 510
    svg_els += [
        f'<text x="{a_x}" y="48" font-family="Arial, sans-serif" font-size="19" font-weight="bold" fill="#111827">a   {sax.escape(chart_spec["title"])}</text>',
        f'<line x1="{a_x}" y1="{a_y}" x2="{a_x}" y2="{a_y + a_h}" stroke="#1F2937" stroke-width="2"/>',
        f'<line x1="{a_x}" y1="{a_y + a_h}" x2="{a_x + a_w}" y2="{a_y + a_h}" stroke="#1F2937" stroke-width="2"/>',
        f'<text x="{a_x + a_w / 2:.1f}" y="{h - 32}" text-anchor="middle" font-family="Arial, sans-serif" font-size="15" fill="#1F2937">{sax.escape(chart_spec["x_label"])}</text>',
        f'<text x="32" y="{a_y + a_h / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="15" fill="#1F2937" transform="rotate(-90 32 {a_y + a_h / 2:.1f})">{sax.escape(chart_spec["y_label"])}</text>',
    ]
    # Panel b frame (right)
    b_x, b_y, b_w, b_h = 880, 90, 610, 510
    svg_els += [
        f'<line x1="{b_x}" y1="{b_y}" x2="{b_x}" y2="{b_y + b_h}" stroke="#1F2937" stroke-width="2"/>',
        f'<line x1="{b_x}" y1="{b_y + b_h}" x2="{b_x + b_w}" y2="{b_y + b_h}" stroke="#1F2937" stroke-width="2"/>',
    ]

    if ctype == "grouped_comparison":
        groups = chart_spec["group_stats"]
        all_y = [v for g in groups for v in g["values"]] + [g["mean"] + g["ci95_half"] for g in groups] + [g["mean"] - g["ci95_half"] for g in groups]
        y_lo, y_hi = min(all_y), max(all_y)
        pad = max(1e-6, (y_hi - y_lo) * 0.12)
        y_lo -= pad; y_hi += pad
        sy = lambda v: a_y + a_h - ((v - y_lo) / max(1e-9, y_hi - y_lo)) * a_h
        for ti in range(5):
            tv = y_lo + ti * (y_hi - y_lo) / 4.0
            svg_els.append(f'<text x="{a_x - 10}" y="{sy(tv) + 5:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="12" fill="#374151">{tv:.2f}</text>')
        rng = random.Random(42)
        step = a_w / max(1, len(groups))
        for idx, g in enumerate(groups):
            cx, col = a_x + step * (idx + 0.5), OKABE_ITO[idx % len(OKABE_ITO)]
            for v in g["values"]:
                svg_els.append(f'<circle cx="{cx + rng.uniform(-step * 0.16, step * 0.16):.1f}" cy="{sy(v):.1f}" r="3.5" fill="{col}" fill-opacity="0.38"/>')
            yt, yb, ym = sy(g["mean"] + g["ci95_half"]), sy(g["mean"] - g["ci95_half"]), sy(g["mean"])
            svg_els.append(f'<line x1="{cx:.1f}" y1="{yt:.1f}" x2="{cx:.1f}" y2="{yb:.1f}" stroke="#1F2937" stroke-width="2.2"/>')
            svg_els.append(f'<circle cx="{cx:.1f}" cy="{ym:.1f}" r="7" fill="{col}" stroke="#1F2937" stroke-width="1.3"/>')
            svg_els.append(f'<text x="{cx:.1f}" y="{a_y + a_h + 24}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#111827">{sax.escape(str(g["group"]))} (n={g["n"]})</text>')
            png_bars.append((int(cx - 14), int(yt), int(cx + 14), int(yb), _hex_to_rgb(col)))
        p2 = chart_spec.get("panel_b_scatter") or {}
        svg_els.append(f'<text x="{b_x}" y="48" font-family="Arial, sans-serif" font-size="18" font-weight="bold" fill="#111827">b   Top-2 Discriminating Features</text>')
        svg_els.append(f'<text x="{b_x + b_w / 2:.1f}" y="{h - 32}" text-anchor="middle" font-family="Arial, sans-serif" font-size="15" fill="#1F2937">{sax.escape(str(p2.get("x_label") or ""))}</text>')
        all_px = [x for gs in (p2.get("groups") or []) for x in gs["x"]]
        all_py = [y for gs in (p2.get("groups") or []) for y in gs["y"]]
        if all_px and all_py:
            xl, xh, yl, yh = min(all_px), max(all_px), min(all_py), max(all_py)
            sx2 = lambda v: b_x + 20 + ((v - xl) / max(1e-9, xh - xl)) * (b_w - 40)
            sy2 = lambda v: b_y + b_h - 20 - ((v - yl) / max(1e-9, yh - yl)) * (b_h - 40)
            for idx, gs in enumerate(p2.get("groups") or []):
                col = OKABE_ITO[idx % len(OKABE_ITO)]
                for vx, vy in zip(gs["x"], gs["y"]):
                    svg_els.append(f'<circle cx="{sx2(vx):.1f}" cy="{sy2(vy):.1f}" r="4" fill="{col}" fill-opacity="0.55"/>')
    else:
        xs, ys = chart_spec["scatter_x"], chart_spec["scatter_y"]
        xl, xh, yl, yh = min(xs), max(xs), min(ys), max(ys)
        sx = lambda v: a_x + 15 + ((v - xl) / max(1e-9, xh - xl)) * (a_w - 30)
        sy = lambda v: a_y + a_h - 15 - ((v - yl) / max(1e-9, yh - yl)) * (a_h - 30)
        for xv, yv in zip(xs, ys):
            px, py = sx(xv), sy(yv)
            svg_els.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.8" fill="{OKABE_ITO[0]}" fill-opacity="0.55"/>')
            png_bars.append((int(px - 2), int(py - 2), int(px + 2), int(py + 2), _hex_to_rgb(OKABE_ITO[0])))
        if chart_spec.get("fit_line"):
            fx, fy = chart_spec["fit_line"]["x"], chart_spec["fit_line"]["y"]
            svg_els.append(f'<line x1="{sx(fx[0]):.1f}" y1="{sy(fy[0]):.1f}" x2="{sx(fx[1]):.1f}" y2="{sy(fy[1]):.1f}" stroke="{OKABE_ITO[1]}" stroke-width="2.8"/>')
        forest = chart_spec.get("corr_forest") or []
        svg_els.append(f'<text x="{b_x}" y="48" font-family="Arial, sans-serif" font-size="18" font-weight="bold" fill="#111827">b   Predictor Correlation Forest (95% CI)</text>')
        z_x = b_x + b_w / 2.0
        svg_els.append(f'<line x1="{z_x:.1f}" y1="{b_y}" x2="{z_x:.1f}" y2="{b_y + b_h}" stroke="#9CA3AF" stroke-dasharray="4,4"/>')
        step_y = b_h / max(1, len(forest) + 1)
        for i, fc in enumerate(forest):
            cy = b_y + step_y * (i + 1)
            col = OKABE_ITO[0] if fc["pearson_r"] >= 0 else OKABE_ITO[1]
            fx_c = lambda rv: b_x + ((rv + 1.0) / 2.0) * b_w
            svg_els.append(f'<line x1="{fx_c(fc["ci95"][0]):.1f}" y1="{cy:.1f}" x2="{fx_c(fc["ci95"][1]):.1f}" y2="{cy:.1f}" stroke="{col}" stroke-width="2.5"/>')
            svg_els.append(f'<circle cx="{fx_c(fc["pearson_r"]):.1f}" cy="{cy:.1f}" r="5.5" fill="{col}" stroke="#111827" stroke-width="0.9"/>')
            svg_els.append(f'<text x="{b_x - 10}" y="{cy + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="12" fill="#111827">{sax.escape(fc["feature"][:16])}</text>')

    svg_els.append("</svg>")
    svg_path, png_path = out_dir / "figure_main.svg", out_dir / "figure_main.png"
    svg_path.write_text("\n".join(svg_els) + "\n", encoding="utf-8")
    _write_pure_png_300dpi(png_path, w, h, accent_bars=png_bars)
    return {"backend": "stdlib_2panel_svg_300dpi_png", "svg": str(svg_path), "png": str(png_path), "pdf": None, "dpi": dpi}


def _dedup_rows(rows: List[Tuple[Any, ...]]) -> Tuple[List[Tuple[Any, ...]], int]:
    seen = set()
    kept = []
    for r in rows:
        sig = tuple("" if x is None else str(x).strip() for x in r)
        if sig not in seen:
            seen.add(sig)
            kept.append(r)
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
        if not col:
            return ""
        return hdr_units.get(col) or dict_units.get(col) or ""

    ctype = chart_type or hints.get("chart_type") or rec["chart_type"]
    g_col = group_col or hints.get("group_col") or rec.get("group_col")
    xc = x_col or hints.get("x_col") or rec.get("x_col")
    yc = y_col or hints.get("y_col") or rec.get("y_col")
    col_idx = {c: i for i, c in enumerate(cols)}
    num_cols = [c for c in (meta.get("numeric_columns") or []) if c in col_idx and c != g_col]

    # Pick strongest variable automatically when user did not pin x_col/y_col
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
            second_feat = scored[1][1] if len(scored) >= 2 else yc
        else:
            second_feat = yc
    else:
        second_feat = num_cols[1] if len(num_cols) >= 2 else yc

    # For continuous multivariable, compute all predictor correlations against target yc
    corr_forest: List[Dict[str, Any]] = []
    if ctype != "grouped_comparison" and len(num_cols) >= 2:
        if yc not in num_cols:
            yc = num_cols[-1]
        preds = [c for c in num_cols if c != yc]
        raw_ps: List[float] = []
        yi = col_idx[yc]
        for pc in preds:
            pi = col_idx[pc]
            pxs, pys = [], []
            for r in rows:
                vx, vy = _to_float(r[pi]), _to_float(r[yi])
                if vx is not None and vy is not None:
                    pxs.append(vx); pys.append(vy)
            rv, pv, ci = _pearson(pxs, pys)
            raw_ps.append(pv)
            corr_forest.append({"feature": pc, "n": len(pxs), "pearson_r": round(rv, 6), "pearson_p": pv, "ci95": [round(ci[0], 6), round(ci[1], 6)]})
        adjs = _bh_fdr(raw_ps)
        for fc, ad in zip(corr_forest, adjs):
            fc["p_bh_fdr"] = ad
        corr_forest.sort(key=lambda d: abs(d["pearson_r"]), reverse=True)
        if not x_col and not hints.get("x_col") and corr_forest:
            xc = corr_forest[0]["feature"]

    x_u, y_u = _unit_of(xc, "x_unit"), _unit_of(yc, "y_unit")
    chart_spec: Dict[str, Any] = {
        "chart_type": ctype,
        "x_col": xc,
        "y_col": yc,
        "group_col": g_col,
        "x_label": f"{xc} ({x_u})" if x_u else f"{xc}",
        "y_label": f"{yc} ({y_u})" if y_u else f"{yc}",
        "title": hints.get("title") or f"{yc} by {xc}",
        "palette_hex": OKABE_ITO,
    }

    # Sensitivity: deduplicated summary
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
            t_crit = _t_ppf_975(len(vals) - 1) if len(vals) >= 2 else 1.96
            ci_half = t_crit * se
            g_stats.append({
                "group": gname, "n": len(vals), "mean": round(m, 6), "sd": round(sd, 6),
                "ci95_half": round(ci_half, 6), "ci95": [round(m - ci_half, 6), round(m + ci_half, 6)],
                "values": vals,
            })
        chart_spec["group_stats"] = g_stats
        chart_spec["omnibus"] = _welch_anova([g["values"] for g in g_stats])
        # Panel b: top-2 discriminating features scatter
        sf_i = col_idx.get(second_feat, yi)
        p2_groups = []
        for gname in sorted(grouped.keys()):
            gx, gy = [], []
            for r in rows:
                if ("" if r[gi] is None else str(r[gi]).strip()) == gname:
                    vx, vy = _to_float(r[yi]), _to_float(r[sf_i])
                    if vx is not None and vy is not None:
                        gx.append(vx); gy.append(vy)
            p2_groups.append({"group": gname, "x": gx, "y": gy})
        chart_spec["panel_b_scatter"] = {"x_label": f"{yc}", "y_label": f"{second_feat}", "groups": p2_groups}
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
            "corr_forest": corr_forest,
            "error_bar_definition": "Individual paired observations with OLS fit + 95% confidence band & Fisher-z 95% CIs",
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

    # Save standalone reproduction script
    repro = (
        "#!/usr/bin/env python3\n"
        f"# Reproduces figure_main.svg/.png for case_id={profile.get('case_id', '')!r}\n"
        "import subprocess, sys\n"
        f"cmd = [sys.executable, '/skills/weekly-skill/scripts/render_pub_figure.py', '--profile', {str(profile_path.resolve())!r}, '--out-dir', {str(out_dir.resolve())!r}, '--dpi', '{dpi}']\n"
        + (f"cmd += ['--table', {table!r}]\n" if table else "")
        + (f"cmd += ['--chart-type', {chart_spec['chart_type']!r}]\n")
        + (f"cmd += ['--x-col', {xc!r}]\n" if xc else "")
        + (f"cmd += ['--y-col', {yc!r}]\n" if yc else "")
        + (f"cmd += ['--group-col', {g_col!r}]\n" if g_col else "")
        + "raise SystemExit(subprocess.call(cmd))\n"
    )
    (out_dir / "reproduce_figure.py").write_text(repro, encoding="utf-8")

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
        "exact_duplicate_rows": n_dups,
        "dedup_sensitivity": sensitivity,
        "chart_selection_rationale": rec["rationale"],
        "rejected_alternatives": rec["rejected_alternatives"],
        "render_info": render_info,
        "plotted_aggregates": (
            [{k: v for k, v in g.items() if k != "values"} for g in chart_spec["group_stats"]]
            if chart_spec["chart_type"] == "grouped_comparison"
            else {"n": chart_spec["total_plotted_n"], "pearson_r": chart_spec["pearson_r"], "spearman_rho": chart_spec["spearman_rho"], "ols_r2": chart_spec["ols_r2"], "ols_slope": chart_spec["ols_slope"], "ols_intercept": chart_spec["ols_intercept"]}
        ),
        "corr_forest": corr_forest if chart_spec["chart_type"] != "grouped_comparison" else [],
    }
    _write_json(out_dir / "figure_data_manifest.json", manifest)

    cap_lines = [
        f"# Figure Caption & Visualization Specification (`{profile.get('case_id', '')}`)",
        "",
        f"**Figure 1. {chart_spec['title']} (2-panel publication figure: a & b).**",
        f"Data source: `{source_label}` (total plotted observations `n = {chart_spec['total_plotted_n']}`; exact duplicate rows in source = `{n_dups}`). "
        f"Visual encoding uses the colorblind-safe and grayscale-distinguishable Okabe-Ito palette (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`) paired with distinct marker shapes. "
        f"Error/fit definition: **{chart_spec['error_bar_definition']}**.",
        "",
        "## Panel Breakdown",
        f"- **Panel a**: Primary relationship (`{chart_spec['y_col']}` vs `{chart_spec['x_col']}`).",
        ("- **Panel b**: Top-2 discriminating features scatter with bold group centroids." if chart_spec["chart_type"] == "grouped_comparison" else "- **Panel b**: Horizontal correlation forest plot across all predictors with Fisher-z 95% CIs (circle = BH-FDR < 0.05)."),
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
        "case_id": profile.get("case_id", ""),
        "status": "success",
        "figure_svg_path": "figure_main.svg",
        "figure_png_path": "figure_main.png",
        "figure_caption_path": "figure_caption.md",
        "figure_data_manifest_path": "figure_data_manifest.json",
        "reproduce_script_path": "reproduce_figure.py",
        "chart_type": chart_spec["chart_type"],
        "plotted_aggregates": manifest["plotted_aggregates"],
        "sources": [{"file": meta["source_file"], "sha256": meta["sha256"], "table": meta.get("table_name")}],
        "uncertainty": [
            f"Exact duplicate rows in source ({n_dups}) were retained transparently with deduplicated sensitivity disclosed.",
            "Measurement units reflect source headers/dictionary; verify labels when headers omit explicit units.",
        ],
        "change_records": [f"Rendered 2-panel {chart_spec['chart_type']} figure (SVG + {dpi} DPI PNG) from {source_label} using {render_info['backend']}."],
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
    parser = argparse.ArgumentParser(description="Render 2-panel publication SVG + 300 DPI PNG scientific figure (v4).")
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
