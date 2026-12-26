#!/usr/bin/env python3
"""
pub_viz_toolkit.py (v3) — Composable publication-grade scientific visualization toolkit.

Pure-stdlib compatible (auto-uses matplotlib/numpy/scipy when available).
Import from /app/output/reproduce_figure.py to craft bespoke, journal-ready figures:
  - setup_journal_style(): Okabe-Ito palette + distinct markers/linestyles + editable SVG text
  - t_ppf(), mean_ci95(), pearson_spearman(), ols_line_with_band()
  - plot_grouped_jitter_ci(), plot_scatter_with_ci(), plot_forest_ci(), add_sig_bracket()
  - save_dual_figure(fig, out_stem): >= 300 DPI PNG + pure editable vector SVG
  - write_fallback_svg(): pure-stdlib editable vector SVG when matplotlib is unavailable
  - FigureManifest: 1-to-1 numeric reconciliation registry (figure_data_manifest.json)
  - write_strict_json(): strictly finite JSON (`allow_nan=False`)
"""

from __future__ import annotations

import html
import json
import math
import random
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from scipy import stats as _scipy_stats  # type: ignore

    HAS_SCIPY = True
except Exception:
    _scipy_stats = None
    HAS_SCIPY = False

try:
    import matplotlib  # type: ignore

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore

    HAS_MPL = True
except Exception:
    plt = None
    HAS_MPL = False


OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X"]
LINESTYLES = ["-", "--", "-.", ":"]


def _finite(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_finite(x) for x in obj]
    return obj


def write_strict_json(path: Path | str, obj: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_finite(obj), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _betacf(a: float, b: float, x: float) -> float:
    eps, fpmin = 1e-12, 1e-30
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (fpmin if abs(d) < fpmin else d)
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 / (fpmin if abs(1.0 + aa * d) < fpmin else 1.0 + aa * d)
        c = fpmin if abs(1.0 + aa / c) < fpmin else 1.0 + aa / c
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 / (fpmin if abs(1.0 + aa * d) < fpmin else 1.0 + aa * d)
        c = fpmin if abs(1.0 + aa / c) < fpmin else 1.0 + aa / c
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    return bt * _betacf(a, b, x) / a if x < (a + 1.0) / (a + b + 2.0) else 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_cdf(t_val: float, df: float) -> float:
    if HAS_SCIPY:
        return float(_scipy_stats.t.cdf(t_val, df))
    ib = _betainc(0.5 * df, 0.5, df / (df + t_val * t_val))
    return 1.0 - 0.5 * ib if t_val >= 0 else 0.5 * ib


def t_ppf(prob: float, df: float) -> float:
    if HAS_SCIPY:
        return float(_scipy_stats.t.ppf(prob, df))
    if df <= 0:
        return 1.95996398454
    target = prob if prob >= 0.5 else 1.0 - prob
    lo, hi = 0.0, 100.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if t_cdf(mid, df) < target:
            lo = mid
        else:
            hi = mid
    v = 0.5 * (lo + hi)
    return v if prob >= 0.5 else -v


def t_sf_two_sided(t_val: float, df: float) -> float:
    if df <= 0:
        return 1.0
    if HAS_SCIPY:
        return float(2.0 * _scipy_stats.t.sf(abs(t_val), df))
    return max(0.0, min(1.0, _betainc(0.5 * df, 0.5, df / (df + t_val * t_val))))


def mean_ci95(vals: Sequence[float], alpha: float = 0.05) -> Dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "ci95_low": None, "ci95_high": None}
    mu = sum(vals) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in vals) / (n - 1)) if n > 1 else 0.0
    hw = t_ppf(1.0 - alpha / 2.0, max(1, n - 1)) * sd / math.sqrt(n) if n > 1 else 0.0
    return {"n": n, "mean": mu, "sd": sd, "ci95_low": mu - hw, "ci95_high": mu + hw}


def pearson_spearman(x: Sequence[float], y: Sequence[float]) -> Dict[str, Any]:
    n = min(len(x), len(y))
    if n < 3:
        return {"n": n, "r": None, "p": None, "rho": None, "rho_p": None}
    xm, ym = sum(x) / n, sum(y) / n
    num = sum((x[i] - xm) * (y[i] - ym) for i in range(n))
    den = math.sqrt(sum((x[i] - xm) ** 2 for i in range(n)) * sum((y[i] - ym) ** 2 for i in range(n)))
    r = max(-1.0, min(1.0, num / den)) if den > 0 else 0.0
    p = t_sf_two_sided(r * math.sqrt((n - 2) / max(1e-12, 1.0 - r * r)), n - 2)
    rho, rho_p = None, None
    if HAS_SCIPY:
        rs, ps = _scipy_stats.spearmanr(x, y)
        rho, rho_p = float(rs), float(ps)
    return {"n": n, "r": r, "p": p, "rho": rho, "rho_p": rho_p}


def ols_line_with_band(x: Sequence[float], y: Sequence[float], n_grid: int = 80, alpha: float = 0.05) -> Dict[str, Any]:
    n = len(x)
    xm, ym = sum(x) / n, sum(y) / n
    sxx = sum((xi - xm) ** 2 for xi in x)
    slope = sum((x[i] - xm) * (y[i] - ym) for i in range(n)) / max(1e-12, sxx)
    intercept = ym - slope * xm
    ss_res = sum((y[i] - (intercept + slope * x[i])) ** 2 for i in range(n))
    s2 = ss_res / max(1, n - 2)
    tc = t_ppf(1.0 - alpha / 2.0, max(1, n - 2))
    lo_x, hi_x = min(x), max(x)
    xs = [lo_x + (hi_x - lo_x) * i / max(1, n_grid - 1) for i in range(n_grid)]
    ys = [intercept + slope * xv for xv in xs]
    hws = [tc * math.sqrt(s2 * (1.0 / n + ((xv - xm) ** 2) / max(1e-12, sxx))) for xv in xs]
    return {"slope": slope, "intercept": intercept, "x_grid": xs, "y_hat": ys, "y_lo": [ys[i] - hws[i] for i in range(n_grid)], "y_hi": [ys[i] + hws[i] for i in range(n_grid)]}


def setup_journal_style(font_pt: float = 9.0) -> None:
    if not HAS_MPL:
        return
    plt.rcParams.update({
        "font.size": font_pt,
        "axes.titlesize": font_pt + 1.5,
        "axes.titleweight": "bold",
        "axes.labelsize": font_pt,
        "xtick.labelsize": max(8.0, font_pt - 0.5),
        "ytick.labelsize": max(8.0, font_pt - 0.5),
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "svg.fonttype": "none",  # keep text editable in SVG
    })


def add_sig_bracket(ax: Any, x1: float, x2: float, y: float, h: float, label: str) -> None:
    ax.plot([x1, x1, x2, x2], [y, y + h, y + h, y], lw=1.0, c="#1e293b")
    ax.text(0.5 * (x1 + x2), y + h * 1.15, label, ha="center", va="bottom", fontsize=8, color="#0f172a")


def plot_grouped_jitter_ci(ax: Any, groups: Dict[str, Sequence[float]], ylabel: str, title: str, seed: int = 42) -> Dict[str, Any]:
    rng = random.Random(seed)
    names = list(groups.keys())
    summaries = {}
    for i, nm in enumerate(names):
        vals = list(groups[nm])
        col = OKABE_ITO[i % len(OKABE_ITO)]
        mk = MARKERS[i % len(MARKERS)]
        jx = [i + rng.uniform(-0.18, 0.18) for _ in vals]
        ax.scatter(jx, vals, color=col, marker=mk, alpha=0.55, s=26, edgecolors="white", linewidths=0.4)
        st = mean_ci95(vals)
        summaries[nm] = st
        if st["mean"] is not None:
            ax.errorbar(i, st["mean"], yerr=[[st["mean"] - st["ci95_low"]], [st["ci95_high"] - st["mean"]]], fmt=mk, color="#0f172a", markersize=7, capsize=4, lw=1.5, zorder=5)
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels([f"{nm}\n(n={len(groups[nm])})" for nm in names])
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left")
    return summaries


def plot_scatter_with_ci(ax: Any, x: Sequence[float], y: Sequence[float], xlabel: str, ylabel: str, title: str) -> Dict[str, Any]:
    ax.scatter(x, y, color=OKABE_ITO[0], marker="o", alpha=0.6, s=22, edgecolors="white", linewidths=0.35)
    fit = ols_line_with_band(x, y)
    cs = pearson_spearman(x, y)
    ax.plot(fit["x_grid"], fit["y_hat"], color=OKABE_ITO[1], lw=1.8, linestyle="-", label="OLS fit")
    ax.fill_between(fit["x_grid"], fit["y_lo"], fit["y_hi"], color=OKABE_ITO[1], alpha=0.18, label="95% CI band")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left")
    ax.legend(frameon=False, fontsize=8)
    lbl = f"r={cs['r']:.3f}, p={cs['p']:.2g}, n={cs['n']}"
    ax.text(0.03, 0.96, lbl, transform=ax.transAxes, va="top", ha="left", fontsize=8, bbox={"boxstyle": "round,pad=0.25", "facecolor": "white", "alpha": 0.85, "edgecolor": "#cbd5e1"})
    return {"slope": fit["slope"], "intercept": fit["intercept"], **cs}


def plot_forest_ci(ax: Any, labels: Sequence[str], estimates: Sequence[float], ci_lo: Sequence[float], ci_hi: Sequence[float], xlabel: str, title: str) -> None:
    ys = list(range(len(labels)))
    for i, (est, lo, hi) in enumerate(zip(estimates, ci_lo, ci_hi)):
        col = OKABE_ITO[0] if est >= 0 else OKABE_ITO[1]
        mk = MARKERS[0] if est >= 0 else MARKERS[1]
        ax.errorbar(est, i, xerr=[[est - lo], [hi - est]], fmt=mk, color=col, capsize=3.5, lw=1.4, markersize=6)
    ax.axvline(0.0, color="#475569", linestyle="--", lw=1.0)
    ax.set_yticks(ys)
    ax.set_yticklabels(list(labels))
    ax.set_xlabel(xlabel)
    ax.set_title(title, loc="left")


def save_dual_figure(fig: Any, out_stem: Path | str, dpi: int = 300) -> Dict[str, str]:
    stem = Path(out_stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    png_p = stem.with_suffix(".png")
    svg_p = stem.with_suffix(".svg")
    fig.savefig(png_p, dpi=dpi, bbox_inches="tight", facecolor="white")
    fig.savefig(svg_p, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return {"png": str(png_p), "svg": str(svg_p)}


def write_fallback_svg(out_svg: Path | str, title: str, labels: Sequence[str], means: Sequence[float], ci_half: Sequence[float], ylabel: str) -> str:
    """Pure-stdlib editable vector SVG (mean ± 95% CI, Okabe-Ito palette, zero embedded raster)."""
    p = Path(out_svg)
    p.parent.mkdir(parents=True, exist_ok=True)
    w, h, pl, pr, pt, pb = 680, 400, 74, 30, 50, 72
    pw, ph = w - pl - pr, h - pt - pb
    ymax = max([means[i] + ci_half[i] for i in range(len(means))] + [1.0]) * 1.18
    step = pw / max(1, len(labels))
    bw = step * 0.56
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2:.1f}" y="28" text-anchor="middle" font-family="Arial,sans-serif" font-size="14" font-weight="bold" fill="#0f172a">{html.escape(title)}</text>',
        f'<line x1="{pl}" y1="{pt}" x2="{pl}" y2="{pt+ph}" stroke="#334155" stroke-width="1.2"/>',
        f'<line x1="{pl}" y1="{pt+ph}" x2="{pl+pw}" y2="{pt+ph}" stroke="#334155" stroke-width="1.2"/>',
        f'<text x="20" y="{pt+ph/2:.1f}" text-anchor="middle" transform="rotate(-90 20 {pt+ph/2:.1f})" font-family="Arial,sans-serif" font-size="11" fill="#334155">{html.escape(ylabel)}</text>',
    ]
    for i, (lb, mu, hw) in enumerate(zip(labels, means, ci_half)):
        cx = pl + i * step + step / 2
        bh = max(1.0, (max(0.0, mu) / ymax) * ph)
        y_top = pt + ph - bh
        eh = (hw / ymax) * ph
        col = OKABE_ITO[i % len(OKABE_ITO)]
        parts.append(f'<rect x="{cx-bw/2:.1f}" y="{y_top:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{col}" rx="2"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{y_top-eh:.1f}" x2="{cx:.1f}" y2="{min(pt+ph, y_top+eh):.1f}" stroke="#0f172a" stroke-width="1.4"/>')
        parts.append(f'<line x1="{cx-6:.1f}" y1="{y_top-eh:.1f}" x2="{cx+6:.1f}" y2="{y_top-eh:.1f}" stroke="#0f172a" stroke-width="1.4"/>')
        parts.append(f'<text x="{cx:.1f}" y="{y_top-eh-6:.1f}" text-anchor="middle" font-family="Arial,sans-serif" font-size="10" fill="#0f172a">{mu:.4g}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pt+ph+18:.1f}" text-anchor="middle" font-family="Arial,sans-serif" font-size="10" fill="#334155">{html.escape(str(lb))}</text>')
    parts.append("</svg>\n")
    p.write_text("\n".join(parts), encoding="utf-8")
    return str(p)


class FigureManifest:
    """1-to-1 numeric reconciliation manifest linking plotted metrics to figure_caption.md."""

    def __init__(self, case_id: str) -> None:
        self.case_id = case_id
        self.metrics: List[Dict[str, Any]] = []

    def add(self, panel: str, label: str, value: float, tol: float = 1e-4) -> None:
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            self.metrics.append({"panel": panel, "label": label, "value": float(value), "tol": float(tol)})

    def save(self, path: Path | str = "/app/output/figure_data_manifest.json") -> None:
        write_strict_json(path, {"case_id": self.case_id, "schema": "figure_data_manifest_v3", "metrics": self.metrics})
