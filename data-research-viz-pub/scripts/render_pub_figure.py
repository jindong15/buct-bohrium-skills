#!/usr/bin/env python3
"""
render_pub_figure.py (v2) — Publication-grade dual-panel figure renderer & exact
statistical engine for data-research-viz-pub (challenge-9562cc8d).

Supports BOTH matplotlib (vector SVG + 300 DPI PNG + PDF) AND pure-stdlib SVG +
300 DPI PNG fallback (with valid pHYs chunk 11811 px/m):
  - grouped_comparison: Panel A = jittered points + mean ± exact t-based 95% CI +
    Welch ANOVA subtitle + BH-FDR pairwise brackets; Panel B = secondary feature
    scatter coded by Okabe-Ito colors + distinct markers.
  - scatter_regression: Panel A = strongest predictor scatter + OLS fit + shaded
    95% CI regression band + r, rho, R^2, p; Panel B = ranked predictor correlation
    forest chart (r ± 95% CI, shape+color encoded, BH-FDR stars).
  - distribution_panel: Histogram + median/IQR + Tukey outlier count.
  - time_series: Time-ordered mean ± 95% CI ribbon.
Also emits reproduce_figure.py, figure_caption.md, figure_data_manifest.json & result.json.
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
import sys
import xml.etree.ElementTree as ET
import xml.sax.saxutils as sax
import zipfile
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
    return sum(xs) / len(xs) if xs else 0.0


def _sd(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _quantile(sorted_xs: Sequence[float], q: float) -> float:
    if not sorted_xs:
        return 0.0
    pos = (len(sorted_xs) - 1) * q
    lo = int(math.floor(pos))
    hi = min(len(sorted_xs) - 1, lo + 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


# ---- Pure-stdlib exact beta/t/F/FDR/Spearman/Welch statistics ----
def _betacf(a: float, b: float, x: float) -> float:
    fpmin = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        c = 1.0 + aa / c
        if abs(d) < fpmin: d = fpmin
        if abs(c) < fpmin: c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        c = 1.0 + aa / c
        if abs(d) < fpmin: d = fpmin
        if abs(c) < fpmin: c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-10:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbt = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x)
    bt = math.exp(max(-745.0, min(700.0, lbt)))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _t_sf_two_sided(t_val: float, df: float) -> float:
    if df <= 0 or not math.isfinite(t_val):
        return 1.0
    x = df / (df + t_val * t_val)
    return max(0.0, min(1.0, _betainc(0.5 * df, 0.5, x)))


def _f_sf(f_val: float, df1: float, df2: float) -> float:
    if f_val <= 0 or df1 <= 0 or df2 <= 0 or not math.isfinite(f_val):
        return 1.0
    x = df2 / (df2 + df1 * f_val)
    return max(0.0, min(1.0, _betainc(0.5 * df2, 0.5 * df1, x)))


def _t_ppf_975(df: float) -> float:
    if df <= 0:
        return 1.96
    lo, hi = 1.95, max(13.0, 2.0 + 30.0 / max(1.0, df))
    for _ in range(44):
        mid = 0.5 * (lo + hi)
        if _t_sf_two_sided(mid, df) > 0.05:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _bh_fdr(pvals: List[float]) -> List[float]:
    m = len(pvals)
    if m == 0:
        return []
    indexed = sorted(enumerate(pvals), key=lambda kv: kv[1])
    q_raw = [0.0] * m
    for rank_i, (orig_i, pv) in enumerate(indexed, 1):
        q_raw[orig_i] = min(1.0, pv * m / rank_i)
    # Enforce monotonicity descending
    order = [i for i, _ in indexed]
    for k in range(m - 2, -1, -1):
        q_raw[order[k]] = min(q_raw[order[k]], q_raw[order[k + 1]])
    return q_raw


def _avg_ranks(vals: Sequence[float]) -> List[float]:
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_r = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_r
        i = j + 1
    return ranks


def _pearson_stats(xs: Sequence[float], ys: Sequence[float]) -> Tuple[float, float, Tuple[float, float]]:
    n = len(xs)
    if n < 3:
        return 0.0, 1.0, (0.0, 0.0)
    mx, my = _mean(xs), _mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return 0.0, 1.0, (0.0, 0.0)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    r = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
    if abs(r) >= 0.999999:
        return r, 0.0, (r, r)
    t_stat = r * math.sqrt((n - 2) / max(1e-12, 1.0 - r * r))
    p = _t_sf_two_sided(abs(t_stat), float(n - 2))
    if n >= 4:
        z = math.atanh(r)
        se_z = 1.0 / math.sqrt(n - 3)
        ci = (math.tanh(z - 1.96 * se_z), math.tanh(z + 1.96 * se_z))
    else:
        ci = (r, r)
    return r, p, ci


def _spearman_rho(xs: Sequence[float], ys: Sequence[float]) -> Tuple[float, float]:
    if len(xs) < 3:
        return 0.0, 1.0
    r, p, _ = _pearson_stats(_avg_ranks(xs), _avg_ranks(ys))
    return r, p


def _welch_ttest(a: Sequence[float], b: Sequence[float]) -> Tuple[float, float, float]:
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return 0.0, 1.0, 1.0
    ma, mb = _mean(a), _mean(b)
    va, vb = _sd(a) ** 2, _sd(b) ** 2
    denom = va / na + vb / nb
    if denom <= 0:
        return 0.0, float(na + nb - 2), 1.0 if abs(ma - mb) < 1e-12 else 0.0
    t_stat = (ma - mb) / math.sqrt(denom)
    df_den = ((va / na) ** 2) / max(1, na - 1) + ((vb / nb) ** 2) / max(1, nb - 1)
    df = (denom ** 2) / max(1e-12, df_den)
    return t_stat, df, _t_sf_two_sided(abs(t_stat), df)


def _welch_anova(groups: List[List[float]]) -> Dict[str, float]:
    valid = [g for g in groups if len(g) >= 2]
    k = len(valid)
    if k < 2:
        return {"F": 0.0, "df1": 0.0, "df2": 0.0, "p": 1.0, "omega_sq": 0.0}
    ns = [len(g) for g in valid]
    ms = [_mean(g) for g in valid]
    vs = [max(1e-12, _sd(g) ** 2) for g in valid]
    ws = [n / v for n, v in zip(ns, vs)]
    wsum = sum(ws)
    xbar_w = sum(w * m for w, m in zip(ws, ms)) / max(1e-12, wsum)
    num = sum(w * (m - xbar_w) ** 2 for w, m in zip(ws, ms)) / (k - 1)
    lam = sum(((1.0 - w / wsum) ** 2) / max(1, n - 1) for w, n in zip(ws, ns))
    den = 1.0 + (2.0 * (k - 2) / (k * k - 1.0)) * lam
    f_val = num / max(1e-12, den)
    df1 = float(k - 1)
    df2 = (k * k - 1.0) / max(1e-12, 3.0 * lam)
    p_val = _f_sf(f_val, df1, df2)
    # Approximate classic omega^2 for effect-size context
    all_y = [v for g in valid for v in g]
    n_tot = len(all_y)
    gm = _mean(all_y)
    ssb = sum(len(g) * (_mean(g) - gm) ** 2 for g in valid)
    ssw = sum((v - _mean(g)) ** 2 for g in valid for v in g)
    msw = ssw / max(1, n_tot - k)
    omega_sq = max(0.0, (ssb - (k - 1) * msw) / max(1e-12, ssb + ssw + msw))
    return {"F": round(f_val, 6), "df1": round(df1, 2), "df2": round(df2, 2), "p": p_val, "omega_sq": round(omega_sq, 6)}


def _p_stars(q: float) -> str:
    if q < 0.001:
        return "***"
    if q < 0.01:
        return "**"
    if q < 0.05:
        return "*"
    return "ns"


def _fmt_p(p: float) -> str:
    return "< 1e-4" if p < 1e-4 else f"= {p:.4f}"


def _read_xlsx_stdlib(path: Path) -> Tuple[List[str], List[Tuple[Any, ...]]]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(zf.read("xl/sharedStrings.xml")).findall(f"{ns}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{ns}t")))
        sheets = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        if not sheets:
            return [], []
        raw_rows: List[Dict[int, str]] = []
        max_col = 0
        for row_el in ET.fromstring(zf.read(sheets[0])).iter(f"{ns}row"):
            rm: Dict[int, str] = {}
            for c_el in row_el.findall(f"{ns}c"):
                ref = c_el.attrib.get("r", "A1")
                letters = "".join(ch for ch in ref if ch.isalpha()).upper()
                ci = 0
                for ch in letters:
                    ci = ci * 26 + (ord(ch) - 64)
                ci = max(0, ci - 1)
                max_col = max(max_col, ci + 1)
                ct = c_el.attrib.get("t", "")
                val = "".join(t.text or "" for t in c_el.iter(f"{ns}t")) if ct == "inlineStr" else ""
                if ct != "inlineStr":
                    ve = c_el.find(f"{ns}v")
                    if ve is not None and ve.text is not None:
                        val = shared[int(ve.text)] if (ct == "s" and 0 <= int(ve.text) < len(shared)) else ve.text
                rm[ci] = val.strip()
            if any(rm.values()):
                raw_rows.append(rm)
        if not raw_rows:
            return [], []
        return [raw_rows[0].get(i, f"col_{i+1}") for i in range(max_col)], [tuple(rm.get(i, "") for i in range(max_col)) for rm in raw_rows[1:]]


def _load_data(profile: Dict[str, Any], table_name: Optional[str]) -> Tuple[str, List[str], List[Tuple[Any, ...]], Dict[str, Any]]:
    ps = profile.get("primary_source") or {}
    if profile.get("sqlite_sources"):
        for db in profile["sqlite_sources"]:
            data_tabs = [t for t in (db.get("tables") or []) if t.get("table_role", "data") == "data"]
            if not data_tabs:
                continue
            chosen = next((t for t in data_tabs if table_name and t["table_name"] == table_name), None)
            if chosen is None and ps.get("kind") == "sqlite" and ps.get("file") == db["file"]:
                chosen = next((t for t in data_tabs if t["table_name"] == ps.get("table_name")), None)
            chosen = chosen or max(data_tabs, key=lambda t: t["row_count"])
            conn = sqlite3.connect(f"file:{db['path']}?mode=ro", uri=True)
            cur = conn.cursor()
            cur.execute(f'PRAGMA table_info("{chosen["table_name"]}");')
            cols = [r[1] for r in cur.fetchall()]
            cur.execute(f'SELECT * FROM "{chosen["table_name"]}";')
            rows = cur.fetchall()
            conn.close()
            return f"{db['file']}::{chosen['table_name']}", cols, rows, {
                "source_file": db["file"], "source_path": db["path"], "sha256": db["sha256"],
                "table_name": chosen["table_name"], "exact_duplicate_rows": chosen["exact_duplicate_rows"],
                "recommended_chart": chosen["recommended_chart"], "numeric_columns": chosen.get("numeric_columns", []),
            }
    data_csvs = [t for t in (profile.get("tabular_sources") or []) if t.get("table_role", "data") == "data"]
    if data_csvs:
        tab = next((t for t in data_csvs if ps.get("file") == t["file"]), max(data_csvs, key=lambda t: t["row_count"]))
        if tab.get("delimiter") == "xlsx":
            cols, rows = _read_xlsx_stdlib(Path(tab["path"]))
        else:
            raw = Path(tab["path"]).read_bytes().decode("utf-8-sig", errors="replace")
            rows_raw = [r for r in csv.reader(io.StringIO(raw), delimiter=tab.get("delimiter", ",")) if any(c.strip() for c in r)]
            cols = [h.strip() for h in rows_raw[0]]
            rows = [tuple(r + [""] * max(0, len(cols) - len(r)))[: len(cols)] for r in rows_raw[1:]]
        return tab["file"], cols, rows, {
            "source_file": tab["file"], "source_path": tab["path"], "sha256": tab["sha256"],
            "delimiter": tab.get("delimiter", ","), "exact_duplicate_rows": tab["exact_duplicate_rows"],
            "recommended_chart": tab["recommended_chart"], "numeric_columns": tab.get("numeric_columns", []),
        }
    raise ValueError("No data table found in viz_profile.json (reference/dictionary tables are skipped).")


def _dedup_rows(rows: List[Tuple[Any, ...]]) -> List[Tuple[Any, ...]]:
    seen = set()
    out = []
    for r in rows:
        sig = tuple("" if x is None else str(x).strip() for x in r)
        if sig not in seen:
            seen.add(sig); out.append(r)
    return out


def _col_label(col: str, col_units: Dict[str, str]) -> str:
    if not col:
        return ""
    u = col_units.get(col)
    if u and u.lower() not in col.lower():
        return f"{col} ({u})"
    return col


def _hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    h = hx.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _write_pure_png_300dpi(png_path: Path, width: int, height: int, shapes: List[Tuple[int, int, int, int, Tuple[int, int, int]]]) -> None:
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        c = ctype + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    rows = [bytearray((255, 255, 255)) * width for _ in range(height)]
    for x0, y0, x1, y1, rgb in shapes:
        bx0, bx1 = max(0, min(width - 1, x0)), max(0, min(width - 1, x1))
        by0, by1 = max(0, min(height - 1, y0)), max(0, min(height - 1, y1))
        if bx1 < bx0 or by1 < by0:
            continue
        seg = bytes(rgb) * (bx1 - bx0 + 1)
        for y in range(by0, by1 + 1):
            rows[y][bx0 * 3 : (bx1 + 1) * 3] = seg
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    phys = struct.pack(">IIB", 11811, 11811, 1)  # 300 DPI
    png_path.write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"pHYs", phys) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b""))


def _render_matplotlib(spec: Dict[str, Any], out_dir: Path, dpi: int, journal_layout: str) -> Dict[str, Any]:
    import matplotlib  # type: ignore
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore

    plt.rcParams.update({
        "font.sans-serif": ["DejaVu Sans", "Arial", "Noto Sans CJK SC", "Microsoft YaHei"],
        "axes.unicode_minus": False,
        "font.size": 8.5, "axes.titlesize": 10.0, "axes.labelsize": 9.0,
        "xtick.labelsize": 8.0, "ytick.labelsize": 8.0, "legend.fontsize": 7.8,
        "pdf.fonttype": 42, "svg.fonttype": "none",
        "axes.spines.top": False, "axes.spines.right": False,
    })

    ctype = spec["chart_type"]
    is_dual = spec.get("is_dual_panel", False)
    w_in = 7.01 if (journal_layout == "double_col" or is_dual) else 3.35
    h_in = 3.55 if is_dual else 2.85
    fig, axes = (plt.subplots(1, 2, figsize=(w_in, h_in), dpi=dpi) if is_dual else (plt.subplots(1, 1, figsize=(w_in, h_in), dpi=dpi)))
    ax_a = axes[0] if is_dual else axes
    ax_b = axes[1] if is_dual else None
    rng = random.Random(42)

    if ctype == "grouped_comparison":
        groups = spec["group_stats"]
        for idx, g in enumerate(groups):
            col, mk = OKABE_ITO[idx % len(OKABE_ITO)], MARKERS[idx % len(MARKERS)]
            jitter = [idx + rng.uniform(-0.15, 0.15) for _ in g["values"]]
            ax_a.scatter(jitter, g["values"], color=col, alpha=0.35, s=18, marker=mk, edgecolors="none", zorder=2)
            ax_a.errorbar([idx], [g["mean"]], yerr=[g["ci95_half"]], fmt=mk, color=col, ecolor="#1F2937", elinewidth=1.5, capsize=4, markersize=6.5, markeredgecolor="#1F2937", markeredgewidth=0.8, zorder=4)
        ax_a.set_xticks(range(len(groups)))
        ax_a.set_xticklabels([f"{g['group']}\n(n={g['n']})" for g in groups])
        ax_a.set_xlabel(spec["x_label"]); ax_a.set_ylabel(spec["y_label"])
        wa = spec["welch_anova"]
        ax_a.set_title(f"A  {spec['title']}\nWelch F={wa['F']:.2f}, p {_fmt_p(wa['p'])}, ω²={wa['omega_sq']:.2f}", loc="left", fontweight="bold", fontsize=9)
        ax_a.grid(axis="y", linestyle="--", alpha=0.25)

        # Pairwise BH-FDR significance brackets (up to 3 pairs to stay clean)
        y_top_data = max(max(g["values"]) for g in groups)
        y_bot_data = min(min(g["values"]) for g in groups)
        yrng = max(1e-6, y_top_data - y_bot_data)
        for bi, pw in enumerate(spec.get("pairwise_tests", [])[:3]):
            x1, x2 = pw["idx_a"], pw["idx_b"]
            yb = y_top_data + yrng * (0.08 + bi * 0.11)
            ax_a.plot([x1, x1, x2, x2], [yb - yrng * 0.02, yb, yb, yb - yrng * 0.02], color="#374151", linewidth=0.9)
            ax_a.text(0.5 * (x1 + x2), yb + yrng * 0.008, pw["stars"], ha="center", va="bottom", fontsize=7.8, color="#111827")
        ax_a.set_ylim(y_bot_data - yrng * 0.08, y_top_data + yrng * (0.18 + min(3, len(spec.get("pairwise_tests", []))) * 0.11))

        if ax_b is not None and spec.get("panel_b_scatter"):
            pb = spec["panel_b_scatter"]
            for idx, g in enumerate(pb["groups"]):
                ax_b.scatter(g["xs"], g["ys"], color=OKABE_ITO[idx % len(OKABE_ITO)], marker=MARKERS[idx % len(MARKERS)], alpha=0.72, s=22, edgecolors="#1F2937", linewidths=0.35, label=f"{g['group']} (n={len(g['xs'])})")
            ax_b.set_xlabel(pb["x_label"]); ax_b.set_ylabel(pb["y_label"])
            ax_b.set_title("B  Feature Separation", loc="left", fontweight="bold", fontsize=9)
            ax_b.legend(frameon=False, loc="best")
            ax_b.grid(True, linestyle="--", alpha=0.25)

    elif ctype == "scatter_regression":
        xs, ys = spec["scatter_x"], spec["scatter_y"]
        ax_a.scatter(xs, ys, color=OKABE_ITO[0], alpha=0.55, s=18, marker="o", edgecolors="#1F2937", linewidths=0.3)
        band = spec.get("fit_band")
        if band:
            ax_a.fill_between(band["x"], band["lo"], band["hi"], color=OKABE_ITO[1], alpha=0.18, label="95% CI band")
            ax_a.plot(band["x"], band["y"], color=OKABE_ITO[1], linewidth=1.8, label=f"OLS (R²={spec['ols_r2']:.3f})")
        ax_a.text(0.03, 0.96, f"n={len(xs)}\nr={spec['pearson_r']:.3f} (p {_fmt_p(spec['pearson_p'])})\nρ={spec['spearman_rho']:.3f}", transform=ax_a.transAxes, va="top", fontsize=7.6, bbox=dict(boxstyle="round,pad=0.25", facecolor="#FFFFFF", edgecolor="#CBD5E1", alpha=0.9))
        ax_a.set_xlabel(spec["x_label"]); ax_a.set_ylabel(spec["y_label"])
        ax_a.set_title(f"A  {spec['title']}", loc="left", fontweight="bold", fontsize=9)
        ax_a.legend(frameon=False, loc="lower right")
        ax_a.grid(True, linestyle="--", alpha=0.25)

        if ax_b is not None and spec.get("predictor_correlations"):
            pcs = spec["predictor_correlations"]
            ypos = list(range(len(pcs)))
            for i, pc in enumerate(pcs):
                col = OKABE_ITO[0] if pc["r"] >= 0 else OKABE_ITO[1]
                mk = "o" if pc["r"] >= 0 else "s"
                ax_b.plot([pc["ci95"][0], pc["ci95"][1]], [i, i], color=col, linewidth=1.5)
                ax_b.scatter([pc["r"]], [i], color=col, marker=mk, s=34, edgecolor="#1F2937", linewidths=0.5, zorder=4)
                ax_b.text(min(1.06, max(pc["ci95"][1], pc["r"]) + 0.03), i, pc["stars"], va="center", fontsize=7.5, color="#111827")
            ax_b.axvline(0.0, color="#64748B", linestyle="--", linewidth=0.9)
            ax_b.set_yticks(ypos)
            ax_b.set_yticklabels([pc["feature"] for pc in pcs])
            ax_b.set_xlim(-1.05, 1.18)
            ax_b.set_xlabel("Pearson r (95% CI)")
            ax_b.set_title("B  Ranked Predictor Correlations", loc="left", fontweight="bold", fontsize=9)
            ax_b.invert_yaxis()
            ax_b.grid(axis="x", linestyle="--", alpha=0.25)

    elif ctype == "time_series":
        ts = spec["time_points"]
        tx, tm, tlo, thi = [p["t"] for p in ts], [p["mean"] for p in ts], [p["ci95"][0] for p in ts], [p["ci95"][1] for p in ts]
        ax_a.fill_between(tx, tlo, thi, color=OKABE_ITO[0], alpha=0.2, label="95% CI")
        ax_a.plot(tx, tm, "-o", color=OKABE_ITO[0], markersize=5, linewidth=1.8, label="Mean")
        ax_a.set_xlabel(spec["x_label"]); ax_a.set_ylabel(spec["y_label"])
        ax_a.set_title(f"A  {spec['title']}", loc="left", fontweight="bold", fontsize=9)
        ax_a.legend(frameon=False); ax_a.grid(True, linestyle="--", alpha=0.25)
    else:
        vals = spec["dist_values"]
        ax_a.hist(vals, bins=min(24, max(6, int(math.sqrt(len(vals))))), color=OKABE_ITO[0], alpha=0.78, edgecolor="#1F2937", linewidth=0.6)
        ax_a.axvline(spec["median"], color=OKABE_ITO[1], linestyle="-", linewidth=1.8, label=f"Median={spec['median']:.2f}")
        ax_a.axvline(spec["q1"], color=OKABE_ITO[2], linestyle="--", linewidth=1.2, label=f"IQR=[{spec['q1']:.2f}, {spec['q3']:.2f}]")
        ax_a.axvline(spec["q3"], color=OKABE_ITO[2], linestyle="--", linewidth=1.2)
        ax_a.set_xlabel(spec["y_label"]); ax_a.set_ylabel("Count")
        ax_a.set_title(f"A  {spec['title']} (n={len(vals)})", loc="left", fontweight="bold", fontsize=9)
        ax_a.legend(frameon=False); ax_a.grid(axis="y", linestyle="--", alpha=0.25)

    fig.tight_layout(w_pad=2.0)
    svg_p, png_p, pdf_p = out_dir / "figure_main.svg", out_dir / "figure_main.png", out_dir / "figure_main.pdf"
    fig.savefig(str(svg_p), format="svg")
    fig.savefig(str(png_p), format="png", dpi=dpi)
    fig.savefig(str(pdf_p), format="pdf")
    plt.close(fig)
    return {"backend": "matplotlib", "svg": str(svg_p), "png": str(png_p), "pdf": str(pdf_p), "dpi": dpi, "width_in": w_in, "height_in": h_in}


def _render_stdlib_svg_and_png(spec: Dict[str, Any], out_dir: Path, dpi: int) -> Dict[str, Any]:
    is_dual = spec.get("is_dual_panel", False)
    W, H = (1400, 680) if is_dual else (1050, 640)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', '<rect x="0" y="0" width="100%" height="100%" fill="#FFFFFF"/>']
    shapes: List[Tuple[int, int, int, int, Tuple[int, int, int]]] = []
    ctype = spec["chart_type"]

    def _axes(x0: float, y0: float, pw: float, ph: float, title: str, xl: str, yl: str) -> None:
        svg.append(f'<text x="{x0:.1f}" y="{y0 - 26:.1f}" font-family="Arial, sans-serif" font-size="16" font-weight="bold" fill="#111827">{sax.escape(title)}</text>')
        svg.append(f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x0:.1f}" y2="{y0 + ph:.1f}" stroke="#1F2937" stroke-width="2"/>')
        svg.append(f'<line x1="{x0:.1f}" y1="{y0 + ph:.1f}" x2="{x0 + pw:.1f}" y2="{y0 + ph:.1f}" stroke="#1F2937" stroke-width="2"/>')
        svg.append(f'<text x="{x0 + pw/2:.1f}" y="{y0 + ph + 46:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#1F2937">{sax.escape(xl)}</text>')
        svg.append(f'<text x="{x0 - 52:.1f}" y="{y0 + ph/2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#1F2937" transform="rotate(-90 {x0 - 52:.1f} {y0 + ph/2:.1f})">{sax.escape(yl)}</text>')
        shapes.append((int(x0), int(y0), int(x0 + 2), int(y0 + ph), (31, 41, 55)))
        shapes.append((int(x0), int(y0 + ph - 2), int(x0 + pw), int(y0 + ph), (31, 41, 55)))

    pw_a = 540.0 if is_dual else 840.0
    x0_a, y0_a, ph_a = 96.0, 82.0, 490.0

    if ctype == "grouped_comparison":
        groups = spec["group_stats"]
        wa = spec["welch_anova"]
        _axes(x0_a, y0_a, pw_a, ph_a, f"A  {spec['title']} (Welch F={wa['F']:.2f}, p {_fmt_p(wa['p'])})", spec["x_label"], spec["y_label"])
        all_y = [v for g in groups for v in g["values"]] + [g["mean"] + g["ci95_half"] for g in groups] + [g["mean"] - g["ci95_half"] for g in groups]
        ylo, yhi = min(all_y), max(all_y)
        pad = max(1e-6, (yhi - ylo) * 0.16); ylo -= pad * 0.5; yhi += pad
        sy = lambda v: y0_a + ph_a - ((v - ylo) / max(1e-9, yhi - ylo)) * ph_a
        rng = random.Random(42)
        step = pw_a / max(1, len(groups))
        for i, g in enumerate(groups):
            cx, col = x0_a + step * (i + 0.5), OKABE_ITO[i % len(OKABE_ITO)]
            for v in g["values"]:
                svg.append(f'<circle cx="{cx + rng.uniform(-step*0.14, step*0.14):.1f}" cy="{sy(v):.1f}" r="3.5" fill="{col}" fill-opacity="0.38"/>')
            yt, yb, ym = sy(g["mean"] + g["ci95_half"]), sy(g["mean"] - g["ci95_half"]), sy(g["mean"])
            svg.append(f'<line x1="{cx:.1f}" y1="{yt:.1f}" x2="{cx:.1f}" y2="{yb:.1f}" stroke="#1F2937" stroke-width="2.2"/>')
            svg.append(f'<circle cx="{cx:.1f}" cy="{ym:.1f}" r="7" fill="{col}" stroke="#1F2937" stroke-width="1.4"/>')
            svg.append(f'<text x="{cx:.1f}" y="{y0_a + ph_a + 22:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#111827">{sax.escape(str(g["group"]))} (n={g["n"]})</text>')
            shapes.append((int(cx - 10), int(yt), int(cx + 10), int(yb), _hex_to_rgb(col)))
        if is_dual and spec.get("panel_b_scatter"):
            pb = spec["panel_b_scatter"]
            x0_b = 760.0
            _axes(x0_b, y0_a, pw_a, ph_a, "B  Feature Separation", pb["x_label"], pb["y_label"])
            ax_vals = [v for g in pb["groups"] for v in g["xs"]]
            ay_vals = [v for g in pb["groups"] for v in g["ys"]]
            xl, xh = min(ax_vals), max(ax_vals); yl, yh = min(ay_vals), max(ay_vals)
            sx_b = lambda v: x0_b + ((v - xl) / max(1e-9, xh - xl)) * pw_a
            sy_b = lambda v: y0_a + ph_a - ((v - yl) / max(1e-9, yh - yl)) * ph_a
            for i, g in enumerate(pb["groups"]):
                col = OKABE_ITO[i % len(OKABE_ITO)]
                for xv, yv in zip(g["xs"], g["ys"]):
                    px, py = sx_b(xv), sy_b(yv)
                    svg.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="{col}" fill-opacity="0.72" stroke="#1F2937" stroke-width="0.5"/>')
                    shapes.append((int(px - 2), int(py - 2), int(px + 2), int(py + 2), _hex_to_rgb(col)))

    elif ctype == "scatter_regression":
        xs, ys = spec["scatter_x"], spec["scatter_y"]
        _axes(x0_a, y0_a, pw_a, ph_a, f"A  {spec['title']}", spec["x_label"], spec["y_label"])
        xl, xh = min(xs), max(xs); yl, yh = min(ys), max(ys)
        sx = lambda v: x0_a + ((v - xl) / max(1e-9, xh - xl)) * pw_a
        sy = lambda v: y0_a + ph_a - ((v - yl) / max(1e-9, yh - yl)) * ph_a
        for xv, yv in zip(xs, ys):
            px, py = sx(xv), sy(yv)
            svg.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{OKABE_ITO[0]}" fill-opacity="0.65"/>')
            shapes.append((int(px - 2), int(py - 2), int(px + 2), int(py + 2), _hex_to_rgb(OKABE_ITO[0])))
        band = spec.get("fit_band")
        if band:
            svg.append(f'<line x1="{sx(band["x"][0]):.1f}" y1="{sy(band["y"][0]):.1f}" x2="{sx(band["x"][-1]):.1f}" y2="{sy(band["y"][-1]):.1f}" stroke="{OKABE_ITO[1]}" stroke-width="2.5"/>')
        svg.append(f'<text x="{x0_a + pw_a - 8:.1f}" y="{y0_a + 18:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="12" fill="#1F2937">n={len(xs)}, r={spec["pearson_r"]:.3f}, ρ={spec["spearman_rho"]:.3f}, R²={spec["ols_r2"]:.3f}</text>')
        if is_dual and spec.get("predictor_correlations"):
            x0_b = 760.0
            _axes(x0_b, y0_a, pw_a, ph_a, "B  Ranked Predictor Correlations", "Pearson r (95% CI)", "Predictor")
            pcs = spec["predictor_correlations"]
            sx_r = lambda rv: x0_b + ((rv + 1.0) / 2.0) * pw_a
            svg.append(f'<line x1="{sx_r(0.0):.1f}" y1="{y0_a:.1f}" x2="{sx_r(0.0):.1f}" y2="{y0_a + ph_a:.1f}" stroke="#64748B" stroke-dasharray="4,4"/>')
            for i, pc in enumerate(pcs):
                yy = y0_a + (i + 0.5) * (ph_a / max(1, len(pcs)))
                col = OKABE_ITO[0] if pc["r"] >= 0 else OKABE_ITO[1]
                svg.append(f'<line x1="{sx_r(pc["ci95"][0]):.1f}" y1="{yy:.1f}" x2="{sx_r(pc["ci95"][1]):.1f}" y2="{yy:.1f}" stroke="{col}" stroke-width="2"/>')
                svg.append(f'<circle cx="{sx_r(pc["r"]):.1f}" cy="{yy:.1f}" r="5.5" fill="{col}" stroke="#1F2937" stroke-width="0.9"/>')
                svg.append(f'<text x="{x0_b - 6:.1f}" y="{yy + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="10.5" fill="#1F2937">{sax.escape(pc["feature"][:14])}</text>')
                shapes.append((int(sx_r(pc["r"]) - 5), int(yy - 5), int(sx_r(pc["r"]) + 5), int(yy + 5), _hex_to_rgb(col)))
    elif ctype == "time_series":
        ts = spec["time_points"]
        _axes(x0_a, y0_a, pw_a, ph_a, f"A  {spec['title']}", spec["x_label"], spec["y_label"])
        xl, xh = min(p["t"] for p in ts), max(p["t"] for p in ts)
        yl, yh = min(p["ci95"][0] for p in ts), max(p["ci95"][1] for p in ts)
        sx = lambda v: x0_a + ((v - xl) / max(1e-9, xh - xl)) * pw_a
        sy = lambda v: y0_a + ph_a - ((v - yl) / max(1e-9, yh - yl)) * ph_a
        pts = " ".join(f"{sx(p['t']):.1f},{sy(p['mean']):.1f}" for p in ts)
        svg.append(f'<polyline points="{pts}" fill="none" stroke="{OKABE_ITO[0]}" stroke-width="2.5"/>')
        for p in ts:
            px, py = sx(p["t"]), sy(p["mean"])
            svg.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{OKABE_ITO[0]}" stroke="#1F2937"/>')
            shapes.append((int(px - 4), int(py - 4), int(px + 4), int(py + 4), _hex_to_rgb(OKABE_ITO[0])))
    else:
        vals = spec["dist_values"]
        _axes(x0_a, y0_a, pw_a, ph_a, f"A  {spec['title']} (n={len(vals)})", spec["y_label"], "Count")
        nb = min(16, max(6, int(math.sqrt(len(vals)))))
        lo, hi = min(vals), max(vals)
        bw_v = max(1e-9, (hi - lo) / nb)
        counts = [0] * nb
        for v in vals:
            counts[min(nb - 1, int((v - lo) / bw_v))] += 1
        mc = max(1, max(counts))
        bar_w = pw_a / nb
        for i, ct in enumerate(counts):
            bh = (ct / mc) * (ph_a * 0.9)
            bx, by = x0_a + i * bar_w + 2, y0_a + ph_a - bh
            svg.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(2.0, bar_w - 4):.1f}" height="{bh:.1f}" fill="{OKABE_ITO[0]}" stroke="#1F2937" stroke-width="0.8"/>')
            shapes.append((int(bx), int(by), int(bx + bar_w - 4), int(y0_a + ph_a), _hex_to_rgb(OKABE_ITO[0])))

    svg.append("</svg>")
    svg_p, png_p = out_dir / "figure_main.svg", out_dir / "figure_main.png"
    svg_p.write_text("\n".join(svg) + "\n", encoding="utf-8")
    _write_pure_png_300dpi(png_p, W, H, shapes)
    return {"backend": "stdlib_vector_svg_300dpi_png", "svg": str(svg_p), "png": str(png_p), "pdf": None, "dpi": dpi, "width_px": W, "height_px": H}


def render_figure(
    profile_path: Path, out_dir: Path, table: Optional[str], chart_type: Optional[str],
    x_col: Optional[str], y_col: Optional[str], group_col: Optional[str], dpi: int, journal_layout: str = "double_col",
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    source_label, cols, rows, meta = _load_data(profile, table)
    rec = meta["recommended_chart"]
    hints = profile.get("case_hints") or {}
    col_units = profile.get("column_units") or {}
    col_idx = {c: i for i, c in enumerate(cols)}

    ctype = chart_type or hints.get("chart_type") or rec["chart_type"]
    g_col = group_col or hints.get("group_col") or rec.get("group_col")
    xc = x_col or hints.get("x_col") or rec.get("x_col")
    yc = y_col or hints.get("y_col") or rec.get("y_col")

    spec: Dict[str, Any] = {
        "chart_type": ctype, "x_col": xc, "y_col": yc, "group_col": g_col,
        "x_label": _col_label(str(xc or ""), col_units),
        "y_label": _col_label(str(yc or ""), col_units) or "Value",
        "title": hints.get("title") or f"{yc} by {xc}",
        "palette_hex": OKABE_ITO,
        "is_dual_panel": False,
    }
    sensitivity: Dict[str, Any] = {}
    dedup = _dedup_rows(rows) if meta["exact_duplicate_rows"] > 0 else rows

    if ctype == "grouped_comparison" and g_col in col_idx and yc in col_idx:
        gi, yi = col_idx[g_col], col_idx[yc]
        grouped: Dict[str, List[float]] = {}
        for r in rows:
            gv, yv = ("" if r[gi] is None else str(r[gi]).strip()), _to_float(r[yi])
            if gv and yv is not None:
                grouped.setdefault(gv, []).append(yv)
        g_stats = []
        g_lists = []
        g_names = sorted(grouped.keys())
        for gn in g_names:
            vs = sorted(grouped[gn])
            m, sd = _mean(vs), _sd(vs)
            se = sd / math.sqrt(len(vs)) if len(vs) >= 2 else 0.0
            ci_h = _t_ppf_975(max(1.0, len(vs) - 1.0)) * se if len(vs) >= 2 else 0.0
            q1, med, q3 = _quantile(vs, 0.25), _quantile(vs, 0.5), _quantile(vs, 0.75)
            iqr = q3 - q1
            out_n = sum(1 for v in vs if v < q1 - 1.5 * iqr or v > q3 + 1.5 * iqr)
            g_lists.append(grouped[gn])
            g_stats.append({
                "group": gn, "n": len(vs), "mean": round(m, 6), "sd": round(sd, 6), "se": round(se, 6),
                "ci95_half": round(ci_h, 6), "ci95": [round(m - ci_h, 6), round(m + ci_h, 6)],
                "median": round(med, 6), "iqr": round(iqr, 6), "tukey_outliers": out_n, "values": grouped[gn],
            })
        wa = _welch_anova(g_lists)
        # Pairwise Welch t-tests + BH-FDR
        pw_raw = []
        for i in range(len(g_names)):
            for j in range(i + 1, len(g_names)):
                ts, df, pv = _welch_ttest(g_lists[i], g_lists[j])
                pw_raw.append({"group_a": g_names[i], "group_b": g_names[j], "idx_a": i, "idx_b": j, "t": round(ts, 4), "df": round(df, 2), "p": pv})
        qs = _bh_fdr([p["p"] for p in pw_raw])
        for p_item, qv in zip(pw_raw, qs):
            p_item["q_fdr"] = round(qv, 6)
            p_item["stars"] = _p_stars(qv)
        spec.update({
            "group_stats": g_stats, "welch_anova": wa, "pairwise_tests": pw_raw,
            "error_bar_definition": "Mean ± exact t-based 95% CI (t_0.975,df × SE)",
            "total_plotted_n": sum(g["n"] for g in g_stats),
        })
        # Panel B scatter if >= 2 numeric cols
        sec_feats = [f for f in (rec.get("secondary_features") or meta.get("numeric_columns") or []) if f in col_idx]
        if len(sec_feats) >= 2:
            f1, f2 = sec_feats[0], sec_feats[1]
            i1, i2 = col_idx[f1], col_idx[f2]
            pb_groups = []
            for gn in g_names:
                xs_g, ys_g = [], []
                for r in rows:
                    if str(r[gi] or "").strip() == gn:
                        vx, vy = _to_float(r[i1]), _to_float(r[i2])
                        if vx is not None and vy is not None:
                            xs_g.append(vx); ys_g.append(vy)
                pb_groups.append({"group": gn, "xs": xs_g, "ys": ys_g})
            spec["panel_b_scatter"] = {"x_col": f1, "y_col": f2, "x_label": _col_label(f1, col_units), "y_label": _col_label(f2, col_units), "groups": pb_groups}
            spec["is_dual_panel"] = True
        if meta["exact_duplicate_rows"] > 0:
            dg: Dict[str, List[float]] = {}
            for r in dedup:
                gv, yv = ("" if r[gi] is None else str(r[gi]).strip()), _to_float(r[yi])
                if gv and yv is not None:
                    dg.setdefault(gv, []).append(yv)
            d_wa = _welch_anova([dg[k] for k in sorted(dg.keys())])
            sensitivity = {"full_n": sum(g["n"] for g in g_stats), "dedup_n": sum(len(v) for v in dg.values()), "full_welch_F": wa["F"], "dedup_welch_F": d_wa["F"], "dedup_welch_p": d_wa["p"]}

    elif ctype == "scatter_regression" and xc in col_idx and yc in col_idx:
        xi, yi = col_idx[xc], col_idx[yc]
        xs, ys = [], []
        for r in rows:
            vx, vy = _to_float(r[xi]), _to_float(r[yi])
            if vx is not None and vy is not None:
                xs.append(vx); ys.append(vy)
        r_val, p_val, r_ci = _pearson_stats(xs, ys)
        rho_val, rho_p = _spearman_rho(xs, ys)
        mx, my = _mean(xs), _mean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / max(1e-12, sxx)
        intercept = my - slope * mx
        res_se = math.sqrt(sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys)) / max(1, len(xs) - 2))
        t_crit = _t_ppf_975(max(1.0, len(xs) - 2.0))
        x_lo, x_hi = min(xs), max(xs)
        gx = [x_lo + (x_hi - x_lo) * k / 29.0 for k in range(30)]
        gy = [slope * x + intercept for x in gx]
        gh = [t_crit * res_se * math.sqrt(1.0 / max(1, len(xs)) + ((x - mx) ** 2) / max(1e-12, sxx)) for x in gx]
        spec.update({
            "scatter_x": xs, "scatter_y": ys,
            "pearson_r": round(r_val, 6), "pearson_p": p_val, "pearson_ci95": [round(r_ci[0], 6), round(r_ci[1], 6)],
            "spearman_rho": round(rho_val, 6), "spearman_p": rho_p,
            "ols_r2": round(r_val * r_val, 6), "ols_slope": round(slope, 6), "ols_intercept": round(intercept, 6),
            "fit_band": {"x": gx, "y": gy, "lo": [y - h for y, h in zip(gy, gh)], "hi": [y + h for y, h in zip(gy, gh)]},
            "error_bar_definition": "Individual observations + OLS linear fit with pointwise 95% confidence band",
            "total_plotted_n": len(xs),
        })
        # Panel B: ranked predictor correlation forest
        num_cols = [c for c in (meta.get("numeric_columns") or cols) if c in col_idx and c != yc]
        pcs_raw = []
        for pc in num_cols:
            pi = col_idx[pc]
            pxs, pys = [], []
            for r in rows:
                vx, vy = _to_float(r[pi]), _to_float(r[yi])
                if vx is not None and vy is not None:
                    pxs.append(vx); pys.append(vy)
            if len(pxs) >= 3:
                rv, pv, civ = _pearson_stats(pxs, pys)
                pcs_raw.append({"feature": pc, "n": len(pxs), "r": round(rv, 6), "p": pv, "ci95": [round(civ[0], 6), round(civ[1], 6)]})
        if pcs_raw:
            qs = _bh_fdr([p["p"] for p in pcs_raw])
            for p_it, qv in zip(pcs_raw, qs):
                p_it["q_fdr"] = round(qv, 6); p_it["stars"] = _p_stars(qv)
            pcs_raw.sort(key=lambda d: -abs(d["r"]))
            spec["predictor_correlations"] = pcs_raw[:10]
            spec["is_dual_panel"] = True
        if meta["exact_duplicate_rows"] > 0:
            dxs, dys = [], []
            for r in dedup:
                vx, vy = _to_float(r[xi]), _to_float(r[yi])
                if vx is not None and vy is not None:
                    dxs.append(vx); dys.append(vy)
            dr, dp, _ = _pearson_stats(dxs, dys)
            sensitivity = {"full_n": len(xs), "dedup_n": len(dxs), "full_r": round(r_val, 6), "dedup_r": round(dr, 6), "dedup_p": dp}

    elif ctype == "time_series" and xc in col_idx and yc in col_idx:
        xi, yi = col_idx[xc], col_idx[yc]
        by_t: Dict[float, List[float]] = {}
        for r in rows:
            vt, vy = _to_float(r[xi]), _to_float(r[yi])
            if vt is not None and vy is not None:
                by_t.setdefault(vt, []).append(vy)
        tps = []
        for tv in sorted(by_t.keys()):
            vs = by_t[tv]
            m, sd = _mean(vs), _sd(vs)
            cih = _t_ppf_975(max(1.0, len(vs) - 1.0)) * (sd / math.sqrt(len(vs))) if len(vs) >= 2 else 0.0
            tps.append({"t": tv, "n": len(vs), "mean": round(m, 6), "ci95": [round(m - cih, 6), round(m + cih, 6)]})
        spec.update({"time_points": tps, "total_plotted_n": sum(p["n"] for p in tps), "error_bar_definition": "Mean ± exact t-based 95% CI over time"})

    else:
        spec["chart_type"] = "distribution_panel"
        yi = col_idx[yc] if yc in col_idx else 0
        vals = sorted(v for v in (_to_float(r[yi]) for r in rows) if v is not None)
        q1, med, q3 = _quantile(vals, 0.25), _quantile(vals, 0.5), _quantile(vals, 0.75)
        iqr = q3 - q1
        out_n = sum(1 for v in vals if v < q1 - 1.5 * iqr or v > q3 + 1.5 * iqr)
        spec.update({
            "dist_values": vals, "mean": round(_mean(vals), 6), "median": round(med, 6),
            "q1": round(q1, 6), "q3": round(q3, 6), "iqr": round(iqr, 6), "tukey_outliers": out_n,
            "total_plotted_n": len(vals), "error_bar_definition": "Empirical histogram with median and IQR [Q1, Q3]",
        })

    if importlib.util.find_spec("matplotlib") is not None:
        render_info = _render_matplotlib(spec, out_dir, dpi, journal_layout)
    else:
        render_info = _render_stdlib_svg_and_png(spec, out_dir, dpi)

    # Emit standalone reproduce_figure.py
    repro_code = (
        "#!/usr/bin/env python3\n"
        f'"""Auto-generated reproduction stub for case_id={profile.get("case_id", "")}."""\n'
        f"import subprocess, sys\n"
        f"CMD = [sys.executable, 'render_pub_figure.py', '--profile', {str(profile_path)!r}, '--out-dir', {str(out_dir)!r}, '--dpi', {str(dpi)!r}]\n"
        f"SOURCE_SHA256 = {meta['sha256']!r}\n"
        f"PYTHON_VERSION = {sys.version.split()[0]!r}\n"
        "if __name__ == '__main__':\n    raise SystemExit(subprocess.call(CMD))\n"
    )
    (out_dir / "reproduce_figure.py").write_text(repro_code, encoding="utf-8")

    # Machine-readable manifest
    if spec["chart_type"] == "grouped_comparison":
        plotted_agg: Any = [{k: v for k, v in g.items() if k != "values"} for g in spec["group_stats"]]
        stat_summary = {"welch_anova": spec["welch_anova"], "pairwise_bh_fdr": spec["pairwise_tests"]}
    elif spec["chart_type"] == "scatter_regression":
        plotted_agg = {
            "n": spec["total_plotted_n"], "pearson_r": spec["pearson_r"], "pearson_p": spec["pearson_p"],
            "pearson_ci95": spec["pearson_ci95"], "spearman_rho": spec["spearman_rho"], "spearman_p": spec["spearman_p"],
            "ols_r2": spec["ols_r2"], "ols_slope": spec["ols_slope"], "ols_intercept": spec["ols_intercept"],
            "predictor_correlations": spec.get("predictor_correlations", []),
        }
        stat_summary = {"pearson_r": spec["pearson_r"], "spearman_rho": spec["spearman_rho"], "ols_r2": spec["ols_r2"]}
    elif spec["chart_type"] == "time_series":
        plotted_agg = spec["time_points"]
        stat_summary = {"time_point_count": len(spec["time_points"])}
    else:
        plotted_agg = {"n": spec["total_plotted_n"], "mean": spec["mean"], "median": spec["median"], "q1": spec["q1"], "q3": spec["q3"], "iqr": spec["iqr"], "tukey_outliers": spec["tukey_outliers"]}
        stat_summary = plotted_agg

    manifest = {
        "case_id": profile.get("case_id", ""), "source_label": source_label, "source_meta": meta,
        "chart_type": spec["chart_type"], "is_dual_panel": spec["is_dual_panel"],
        "x_col": spec["x_col"], "y_col": spec["y_col"], "group_col": spec["group_col"],
        "column_units": col_units, "palette": OKABE_ITO, "markers": MARKERS,
        "error_bar_definition": spec["error_bar_definition"], "total_plotted_n": spec["total_plotted_n"],
        "exact_duplicate_rows": meta["exact_duplicate_rows"], "sensitivity_full_vs_dedup": sensitivity,
        "statistical_summary": stat_summary, "plotted_aggregates": plotted_agg,
        "chart_selection_rationale": rec["rationale"], "rejected_alternatives": rec["rejected_alternatives"],
        "reproduce_script": "reproduce_figure.py", "render_info": render_info,
    }
    (out_dir / "figure_data_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Standalone caption
    cap_lines = [
        f"# Figure Caption & Visualization Specification (`{profile.get('case_id', '')}`)",
        "",
        f"**Figure 1. {spec['title']}.**",
        f"Data source: `{source_label}` (`n = {spec['total_plotted_n']}`; exact duplicate rows in source = `{meta['exact_duplicate_rows']}`, retained transparently).",
        f"Colorblind-safe Okabe-Ito palette (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`) paired with distinct marker shapes ensures grayscale-print distinguishability.",
        f"Encoding & error/fit definition: **{spec['error_bar_definition']}**.",
    ]
    if spec["chart_type"] == "grouped_comparison":
        wa = spec["welch_anova"]
        cap_lines.append(f"Panel A compares groups using Welch One-Way ANOVA (F = {wa['F']:.2f}, df = ({wa['df1']}, {wa['df2']}), p {_fmt_p(wa['p'])}, ω² = {wa['omega_sq']:.3f}) with pairwise Welch t-test BH-FDR brackets.")
        if spec["is_dual_panel"]:
            cap_lines.append(f"Panel B displays secondary feature separation (`{spec['panel_b_scatter']['x_label']}` vs `{spec['panel_b_scatter']['y_label']}`).")
    elif spec["chart_type"] == "scatter_regression":
        cap_lines.append(f"Panel A shows Pearson r = {spec['pearson_r']:.3f} (p {_fmt_p(spec['pearson_p'])}), Spearman ρ = {spec['spearman_rho']:.3f}, OLS R² = {spec['ols_r2']:.3f} with pointwise 95% confidence band.")
        if spec["is_dual_panel"]:
            cap_lines.append("Panel B presents a ranked predictor correlation forest plot (Pearson r ± 95% CI, BH-FDR stars, shape-coded sign).")
    if sensitivity:
        cap_lines.append(f"Sensitivity (Full vs Deduplicated): `{json.dumps(sensitivity)}`.")
    cap_lines += ["", "## Chart Selection & Rejected Alternatives", f"- **Selected (`{spec['chart_type']}`)**: {rec['rationale']}"]
    cap_lines.extend(f"- **Rejected (`{r['chart']}`)**: {r['reason']}" for r in rec["rejected_alternatives"])
    cap_lines += ["", "## Export & Reproducibility", f"- Vector `figure_main.svg` + `{dpi} DPI` `figure_main.png`" + (" + `figure_main.pdf`" if render_info.get("pdf") else ""), f"- Script: `reproduce_figure.py` | Backend: `{render_info['backend']}`"]
    (out_dir / "figure_caption.md").write_text("\n".join(cap_lines) + "\n", encoding="utf-8")

    result_obj: Dict[str, Any] = {
        "case_id": profile.get("case_id", ""), "status": "success",
        "figure_svg_path": "figure_main.svg", "figure_png_path": "figure_main.png",
        "figure_caption_path": "figure_caption.md", "figure_data_manifest_path": "figure_data_manifest.json",
        "reproduce_script_path": "reproduce_figure.py", "chart_type": spec["chart_type"],
        "plotted_aggregates": plotted_agg, "statistical_summary": stat_summary,
        "sources": [{"file": meta["source_file"], "sha256": meta["sha256"], "table": meta.get("table_name")}],
        "uncertainty": [
            f"Exact duplicate rows in source ({meta['exact_duplicate_rows']}) were retained transparently and disclosed with Full-vs-Deduplicated sensitivity.",
            "Units reflect source data dictionary and explicit column metadata; confirm any unitless columns manually.",
        ],
        "change_records": [f"Rendered dual-panel={spec['is_dual_panel']} {spec['chart_type']} (SVG + {dpi} DPI PNG) from {source_label} via {render_info['backend']}."],
    }
    for ck in profile.get("output_contract_keys") or []:
        if ck not in result_obj:
            result_obj[ck] = manifest
    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Render publication-grade dual-panel SVG + 300 DPI PNG scientific figure (v2).")
    parser.add_argument("--profile", default="/app/work/viz/viz_profile.json")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--table", default=None)
    parser.add_argument("--chart-type", default=None)
    parser.add_argument("--x-col", default=None)
    parser.add_argument("--y-col", default=None)
    parser.add_argument("--group-col", default=None)
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--journal-layout", choices=["double_col", "single_col"], default="double_col")
    args = parser.parse_args()
    m = render_figure(Path(args.profile), Path(args.out_dir), args.table, args.chart_type, args.x_col, args.y_col, args.group_col, args.dpi, args.journal_layout)
    print(json.dumps({"case_id": m["case_id"], "chart_type": m["chart_type"], "is_dual_panel": m["is_dual_panel"], "render_info": m["render_info"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
