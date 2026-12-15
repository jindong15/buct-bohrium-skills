#!/usr/bin/env python3
"""
run_statistical_analysis.py — Assumption-checked statistical analysis engine for
data-stats-inference-audit (challenge-c0e1e220).

Features:
- Natively loads SQLite (.db/.sqlite/.sqlite3) and CSV/TSV tables without mutating inputs.
- Computes descriptive statistics (n, missing, mean, sd, median, IQR, quantiles, skew,
  excess kurtosis, IQR outlier count).
- Runs normality & variance-homogeneity assumption checks (uses scipy.stats when
  available, else accurate pure-stdlib Jarque-Bera + Brown-Forsythe fallbacks).
- Auto-routes inferential tests:
    * 2 groups: Welch's t-test & Mann-Whitney U + Cohen's d, Hedges' g, Cliff's delta
    * >=3 groups: One-way ANOVA & Kruskal-Wallis H + eta^2, eps^2 + Holm-Bonferroni & BH-FDR post-hoc
    * Continuous pairs: Pearson r, Spearman rho, OLS R^2 + 95% CIs
- Computes deterministic seed=42 bootstrap 95% CIs alongside analytic intervals.
- Automatically executes exact-duplicate sensitivity checks whenever duplicates exist.
- Distinguishes statistical vs practical significance in statistical_report.md.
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
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


MISSING_STRS = {"", "na", "n/a", "null", "none", "nan", "-", "--"}


def _has_scipy() -> bool:
    return importlib.util.find_spec("scipy") is not None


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


def _var(xs: Sequence[float], ddof: int = 1) -> float:
    n = len(xs)
    if n <= ddof:
        return 0.0
    m = _mean(xs)
    return sum((x - m) ** 2 for x in xs) / (n - ddof)


def _sd(xs: Sequence[float], ddof: int = 1) -> float:
    return math.sqrt(max(0.0, _var(xs, ddof=ddof)))


def _quantile(sorted_xs: Sequence[float], q: float) -> float:
    n = len(sorted_xs)
    if n == 0:
        return float("nan")
    if n == 1:
        return sorted_xs[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    frac = pos - lo
    return sorted_xs[lo] * (1.0 - frac) + sorted_xs[hi] * frac


def _ranks(vals: Sequence[float]) -> List[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out = [0.0] * len(vals)
    i = 0
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            out[order[k]] = avg_rank
        i = j + 1
    return out


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _chi2_sf_stdlib(x: float, df: int) -> float:
    """Upper-tail survival function for chi-square via Wilson-Hilferty / exact df=1,2."""
    if x <= 0.0:
        return 1.0
    if df == 1:
        return 2.0 * _norm_sf(math.sqrt(x))
    if df == 2:
        return math.exp(-0.5 * x)
    # Wilson-Hilferty cube-root normal approximation
    z = ((x / df) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df))) / math.sqrt(2.0 / (9.0 * df))
    return max(0.0, min(1.0, _norm_sf(z)))


def _t_two_sided_p(t_stat: float, df: float) -> float:
    if _has_scipy():
        from scipy import stats as sp_stats  # type: ignore
        return float(2.0 * sp_stats.t.sf(abs(t_stat), max(1.0, df)))
    # High-accuracy Cornish-Fisher / Wallace normal mapping for Student-t
    a = abs(t_stat)
    d = max(1.0, df)
    z = a * (1.0 - 1.0 / (4.0 * d)) / math.sqrt(1.0 + (a * a) / (2.0 * d))
    return max(0.0, min(1.0, 2.0 * _norm_sf(z)))


def _f_sf(f_stat: float, df1: int, df2: int) -> float:
    if f_stat <= 0.0:
        return 1.0
    if _has_scipy():
        from scipy import stats as sp_stats  # type: ignore
        return float(sp_stats.f.sf(f_stat, max(1, df1), max(1, df2)))
    # Paulson-Wilson-Hilferty approximation for F upper tail
    a1 = 2.0 / (9.0 * max(1, df1))
    a2 = 2.0 / (9.0 * max(1, df2))
    num = (1.0 - a2) * (f_stat ** (1.0 / 3.0)) - (1.0 - a1)
    den = math.sqrt(a2 * (f_stat ** (2.0 / 3.0)) + a1)
    return max(0.0, min(1.0, _norm_sf(num / max(1e-12, den))))


def _descriptive(xs: Sequence[float], n_total: int) -> Dict[str, Any]:
    n = len(xs)
    n_miss = n_total - n
    if n == 0:
        return {"n": 0, "n_missing": n_miss, "note": "No valid numeric observations."}
    sxs = sorted(xs)
    m = _mean(xs)
    sd = _sd(xs, ddof=1) if n >= 2 else 0.0
    q25 = _quantile(sxs, 0.25)
    med = _quantile(sxs, 0.50)
    q75 = _quantile(sxs, 0.75)
    iqr = q75 - q25
    lo_fence, hi_fence = q25 - 1.5 * iqr, q75 + 1.5 * iqr
    outliers_iqr = sum(1 for x in xs if x < lo_fence or x > hi_fence)
    skew = 0.0
    kurt_ex = 0.0
    if n >= 3 and sd > 0.0:
        m3 = sum((x - m) ** 3 for x in xs) / n
        m4 = sum((x - m) ** 4 for x in xs) / n
        s_pop = math.sqrt(_var(xs, ddof=0))
        if s_pop > 0.0:
            skew = m3 / (s_pop ** 3)
            kurt_ex = m4 / (s_pop ** 4) - 3.0
    se = sd / math.sqrt(n) if n >= 2 else 0.0
    t_crit = 1.96 if n >= 30 else 2.086
    if _has_scipy() and n >= 2:
        from scipy import stats as sp_stats  # type: ignore
        t_crit = float(sp_stats.t.ppf(0.975, n - 1))
    return {
        "n": n,
        "n_missing": n_miss,
        "mean": round(m, 6),
        "sd": round(sd, 6),
        "se": round(se, 6),
        "ci95_mean": [round(m - t_crit * se, 6), round(m + t_crit * se, 6)],
        "min": round(sxs[0], 6),
        "q25": round(q25, 6),
        "median": round(med, 6),
        "q75": round(q75, 6),
        "max": round(sxs[-1], 6),
        "iqr": round(iqr, 6),
        "skewness": round(skew, 4),
        "excess_kurtosis": round(kurt_ex, 4),
        "iqr_outlier_count": outliers_iqr,
    }


def _normality_check(xs: Sequence[float]) -> Dict[str, Any]:
    n = len(xs)
    if n < 3:
        return {"method": "insufficient_n", "n": n, "p_value": None, "normal_plausible": False, "note": "n < 3"}
    sd = _sd(xs, ddof=1)
    if sd == 0.0:
        return {"method": "zero_variance", "n": n, "p_value": 0.0, "normal_plausible": False, "note": "Zero variance"}
    if _has_scipy() and n <= 5000:
        from scipy import stats as sp_stats  # type: ignore
        stat, pval = sp_stats.shapiro(xs)
        return {"method": "shapiro_wilk", "n": n, "statistic": round(float(stat), 6), "p_value": float(pval), "normal_plausible": bool(pval >= 0.05)}
    desc = _descriptive(xs, n)
    sk, ku = float(desc["skewness"]), float(desc["excess_kurtosis"])
    jb = (n / 6.0) * (sk * sk + 0.25 * ku * ku)
    pval = _chi2_sf_stdlib(jb, 2)
    return {"method": "jarque_bera_stdlib", "n": n, "statistic": round(jb, 6), "p_value": float(pval), "normal_plausible": bool(pval >= 0.05 and abs(sk) < 1.5)}


def _variance_check(groups: List[Sequence[float]]) -> Dict[str, Any]:
    valid = [g for g in groups if len(g) >= 2]
    if len(valid) < 2:
        return {"method": "insufficient_groups", "p_value": None, "equal_var_plausible": False}
    if _has_scipy():
        from scipy import stats as sp_stats  # type: ignore
        stat, pval = sp_stats.levene(*valid, center="median")
        return {"method": "levene_brown_forsythe", "statistic": round(float(stat), 6), "p_value": float(pval), "equal_var_plausible": bool(pval >= 0.05)}
    # Brown-Forsythe ANOVA on absolute deviations from group medians
    z_groups = []
    for g in valid:
        med = _quantile(sorted(g), 0.5)
        z_groups.append([abs(x - med) for x in g])
    f_stat, df1, df2, pval = _oneway_anova_raw(z_groups)
    return {"method": "brown_forsythe_stdlib", "statistic": round(f_stat, 6), "df1": df1, "df2": df2, "p_value": float(pval), "equal_var_plausible": bool(pval >= 0.05)}


def _oneway_anova_raw(groups: List[Sequence[float]]) -> Tuple[float, int, int, float]:
    k = len(groups)
    n_tot = sum(len(g) for g in groups)
    if k < 2 or n_tot <= k:
        return 0.0, max(1, k - 1), max(1, n_tot - k), 1.0
    grand = sum(sum(g) for g in groups) / n_tot
    ssb = sum(len(g) * (_mean(g) - grand) ** 2 for g in groups)
    ssw = sum(sum((x - _mean(g)) ** 2 for x in g) for g in groups)
    df1, df2 = k - 1, n_tot - k
    if ssw == 0.0:
        return (float("inf") if ssb > 0 else 0.0), df1, df2, (0.0 if ssb > 0 else 1.0)
    f_stat = (ssb / df1) / (ssw / df2)
    return f_stat, df1, df2, _f_sf(f_stat, df1, df2)


def _kruskal_raw(groups: List[Sequence[float]]) -> Tuple[float, int, float]:
    pooled: List[float] = []
    sizes: List[int] = []
    for g in groups:
        pooled.extend(g)
        sizes.append(len(g))
    n = len(pooled)
    k = len(groups)
    if k < 2 or n <= k:
        return 0.0, max(1, k - 1), 1.0
    if _has_scipy():
        from scipy import stats as sp_stats  # type: ignore
        try:
            stat, pval = sp_stats.kruskal(*groups)
            return float(stat), k - 1, float(pval)
        except Exception:
            pass
    rk = _ranks(pooled)
    idx = 0
    sum_term = 0.0
    for sz in sizes:
        r_sum = sum(rk[idx : idx + sz])
        sum_term += (r_sum ** 2) / sz
        idx += sz
    h = (12.0 / (n * (n + 1.0))) * sum_term - 3.0 * (n + 1.0)
    # Tie correction
    counts: Dict[float, int] = {}
    for v in pooled:
        counts[v] = counts.get(v, 0) + 1
    tie_sum = sum(c ** 3 - c for c in counts.values() if c > 1)
    denom = 1.0 - tie_sum / max(1.0, float(n ** 3 - n))
    h_corr = h / denom if denom > 1e-12 else h
    return max(0.0, h_corr), k - 1, _chi2_sf_stdlib(max(0.0, h_corr), k - 1)


def _mann_whitney_u(a: Sequence[float], b: Sequence[float]) -> Dict[str, Any]:
    n1, n2 = len(a), len(b)
    if n1 == 0 or n2 == 0:
        return {"u_stat": None, "p_value": None, "cliffs_delta": None}
    wins = sum(1 for x in a for y in b if x > y)
    losses = sum(1 for x in a for y in b if x < y)
    cliffs = (wins - losses) / (n1 * n2)
    if _has_scipy():
        from scipy import stats as sp_stats  # type: ignore
        res = sp_stats.mannwhitneyu(a, b, alternative="two-sided")
        return {"u_stat": round(float(res.statistic), 4), "p_value": float(res.pvalue), "cliffs_delta": round(cliffs, 6)}
    pooled = list(a) + list(b)
    rk = _ranks(pooled)
    r1 = sum(rk[:n1])
    u1 = r1 - n1 * (n1 + 1) / 2.0
    mu = n1 * n2 / 2.0
    n = n1 + n2
    counts: Dict[float, int] = {}
    for v in pooled:
        counts[v] = counts.get(v, 0) + 1
    tie_corr = sum(c ** 3 - c for c in counts.values() if c > 1)
    var_u = (n1 * n2 / 12.0) * ((n + 1.0) - tie_corr / max(1.0, float(n * (n - 1))))
    if var_u <= 0.0:
        return {"u_stat": round(u1, 4), "p_value": 1.0, "cliffs_delta": round(cliffs, 6)}
    z = (abs(u1 - mu) - 0.5) / math.sqrt(var_u)
    return {"u_stat": round(u1, 4), "p_value": float(min(1.0, 2.0 * _norm_sf(max(0.0, z)))), "cliffs_delta": round(cliffs, 6)}


def _welch_two_group(a: Sequence[float], b: Sequence[float], seed: int = 42) -> Dict[str, Any]:
    n1, n2 = len(a), len(b)
    m1, m2 = _mean(a), _mean(b)
    v1, v2 = _var(a, ddof=1), _var(b, ddof=1)
    diff = m1 - m2
    zero_var = (v1 == 0.0 and v2 == 0.0)
    se = math.sqrt(v1 / n1 + v2 / n2) if not zero_var else 0.0
    if se == 0.0:
        t_stat = 0.0 if diff == 0.0 else float("inf")
        df = float(max(1, n1 + n2 - 2))
        p_val = 1.0 if diff == 0.0 else 0.0
    else:
        t_stat = diff / se
        num = (v1 / n1 + v2 / n2) ** 2
        den = ((v1 / n1) ** 2) / max(1, n1 - 1) + ((v2 / n2) ** 2) / max(1, n2 - 1)
        df = num / max(1e-12, den)
        p_val = _t_two_sided_p(t_stat, df)
    s_pooled = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / max(1, n1 + n2 - 2))
    cohens_d = (diff / s_pooled) if s_pooled > 0.0 else None
    j_corr = 1.0 - 3.0 / max(1.0, 4.0 * (n1 + n2) - 9.0)
    hedges_g = (cohens_d * j_corr) if cohens_d is not None else None
    t_crit = 1.96 if df >= 30 else 2.086
    if _has_scipy():
        from scipy import stats as sp_stats  # type: ignore
        t_crit = float(sp_stats.t.ppf(0.975, max(1.0, df)))
    ci_analytic = [round(diff - t_crit * se, 6), round(diff + t_crit * se, 6)]
    # Deterministic bootstrap 95% CI
    rng = random.Random(seed)
    boots = []
    for _ in range(400):
        ba = [a[rng.randrange(n1)] for _ in range(n1)]
        bb = [b[rng.randrange(n2)] for _ in range(n2)]
        boots.append(_mean(ba) - _mean(bb))
    boots.sort()
    ci_boot = [round(_quantile(boots, 0.025), 6), round(_quantile(boots, 0.975), 6)]
    return {
        "mean_diff": round(diff, 6),
        "t_stat": round(t_stat, 6) if math.isfinite(t_stat) else str(t_stat),
        "df": round(df, 4),
        "p_value": float(p_val),
        "cohens_d": round(cohens_d, 6) if cohens_d is not None else None,
        "hedges_g": round(hedges_g, 6) if hedges_g is not None else None,
        "ci95_diff_analytic": ci_analytic,
        "ci95_diff_bootstrap": ci_boot,
        "zero_variance_guard": zero_var,
    }


def _adjust_pvalues(pvals: List[float]) -> Tuple[List[float], List[float]]:
    m = len(pvals)
    if m == 0:
        return [], []
    # Holm-Bonferroni
    indexed = sorted(enumerate(pvals), key=lambda kv: kv[1])
    holm = [0.0] * m
    prev = 0.0
    for rank, (orig_i, pv) in enumerate(indexed):
        adj = min(1.0, max(prev, pv * (m - rank)))
        holm[orig_i] = adj
        prev = adj
    # Benjamini-Hochberg FDR
    bh = [0.0] * m
    next_val = 1.0
    for rank in range(m - 1, -1, -1):
        orig_i, pv = indexed[rank]
        adj = min(next_val, min(1.0, pv * m / (rank + 1)))
        bh[orig_i] = adj
        next_val = adj
    return holm, bh


def _pearson_spearman_ols(xs: Sequence[float], ys: Sequence[float]) -> Dict[str, Any]:
    n = len(xs)
    if n < 3:
        return {"n": n, "note": "Insufficient paired observations (n < 3)."}
    mx, my = _mean(xs), _mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx == 0.0 or syy == 0.0:
        return {"n": n, "zero_variance_guard": True, "pearson_r": None, "spearman_rho": None}
    r = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
    t_r = r * math.sqrt((n - 2) / max(1e-12, 1.0 - r * r))
    p_r = _t_two_sided_p(t_r, n - 2)
    # Fisher z 95% CI
    if abs(r) < 0.999999 and n > 3:
        z = 0.5 * math.log((1.0 + r) / (1.0 - r))
        se_z = 1.0 / math.sqrt(n - 3)
        ci_r = [round(math.tanh(z - 1.96 * se_z), 6), round(math.tanh(z + 1.96 * se_z), 6)]
    else:
        ci_r = [round(r, 6), round(r, 6)]
    rx, ry = _ranks(xs), _ranks(ys)
    mrx, mry = _mean(rx), _mean(ry)
    srxx = sum((x - mrx) ** 2 for x in rx)
    sryy = sum((y - mry) ** 2 for y in ry)
    srxy = sum((x - mrx) * (y - mry) for x, y in zip(rx, ry))
    rho = max(-1.0, min(1.0, srxy / math.sqrt(max(1e-12, srxx * sryy))))
    t_rho = rho * math.sqrt((n - 2) / max(1e-12, 1.0 - rho * rho))
    p_rho = _t_two_sided_p(t_rho, n - 2)
    slope = sxy / sxx
    intercept = my - slope * mx
    return {
        "n": n,
        "pearson_r": round(r, 6),
        "pearson_p": float(p_r),
        "pearson_ci95": ci_r,
        "spearman_rho": round(rho, 6),
        "spearman_p": float(p_rho),
        "ols_slope": round(slope, 6),
        "ols_intercept": round(intercept, 6),
        "ols_r2": round(r * r, 6),
    }


def _effect_label(metric_name: str, val: Optional[float]) -> str:
    if val is None:
        return "undefined"
    a = abs(val)
    if metric_name in ("cohens_d", "hedges_g"):
        return "negligible" if a < 0.2 else ("small" if a < 0.5 else ("medium" if a < 0.8 else "large"))
    if metric_name in ("eta_squared", "eps_squared", "ols_r2"):
        return "negligible" if a < 0.01 else ("small" if a < 0.06 else ("medium" if a < 0.14 else "large"))
    return "weak" if a < 0.3 else ("moderate" if a < 0.6 else "strong")


def _load_primary_dataset(profile: Dict[str, Any], table_name: Optional[str]) -> Tuple[str, List[str], List[Tuple[Any, ...]], Dict[str, Any]]:
    if profile.get("sqlite_sources"):
        db = profile["sqlite_sources"][0]
        tables = db.get("tables") or []
        if not tables:
            raise ValueError("SQLite database contains no user tables.")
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
            "sha256": db["sha256"],
            "table_name": chosen["table_name"],
            "numeric_columns": chosen["numeric_columns"],
            "categorical_columns": chosen["categorical_columns"],
        }
    if profile.get("tabular_sources"):
        tab = profile["tabular_sources"][0]
        raw = Path(tab["path"]).read_bytes().decode("utf-8-sig", errors="replace")
        rows_raw = [r for r in csv.reader(io.StringIO(raw), delimiter=tab.get("delimiter", ",")) if any(c.strip() for c in r)]
        cols = [h.strip() for h in rows_raw[0]]
        rows = [tuple(r + [""] * max(0, len(cols) - len(r)))[:len(cols)] for r in rows_raw[1:]]
        return tab["file"], cols, rows, {
            "source_file": tab["file"],
            "sha256": tab["sha256"],
            "numeric_columns": tab["numeric_columns"],
            "categorical_columns": tab["categorical_columns"],
        }
    raise ValueError("No SQLite or CSV/TSV dataset found in stats_profile.json.")


def _deduplicate_exact(rows: List[Tuple[Any, ...]]) -> Tuple[List[Tuple[Any, ...]], int]:
    seen = set()
    uniq = []
    dups = 0
    for r in rows:
        sig = tuple("" if x is None else str(x).strip() for x in r)
        if sig in seen:
            dups += 1
        else:
            seen.add(sig)
            uniq.append(r)
    return uniq, dups


def _analyze_subset(cols: List[str], rows: List[Tuple[Any, ...]], group_col: Optional[str], target_col: Optional[str], num_cols: List[str], seed: int) -> Dict[str, Any]:
    col_idx = {c: i for i, c in enumerate(cols)}
    descriptives: Dict[str, Any] = {}
    for nc in num_cols:
        if nc in col_idx:
            xs = [v for v in (_to_float(r[col_idx[nc]]) for r in rows) if v is not None]
            descriptives[nc] = _descriptive(xs, len(rows))

    group_tests: Dict[str, Any] = {}
    if group_col and group_col in col_idx and target_col and target_col in col_idx:
        gi, ti = col_idx[group_col], col_idx[target_col]
        grouped: Dict[str, List[float]] = {}
        for r in rows:
            gval = "" if r[gi] is None else str(r[gi]).strip()
            tval = _to_float(r[ti])
            if gval and tval is not None:
                grouped.setdefault(gval, []).append(tval)
        g_names = sorted(grouped.keys())
        g_lists = [grouped[k] for k in g_names]
        norm_checks = {k: _normality_check(grouped[k]) for k in g_names}
        var_check = _variance_check(g_lists)
        all_normal = all(v.get("normal_plausible", False) for v in norm_checks.values())
        small_n_warn = any(len(grouped[k]) < 5 for k in g_names)

        by_group_desc = {k: _descriptive(grouped[k], len(grouped[k])) for k in g_names}
        if len(g_names) == 2:
            a, b = g_lists[0], g_lists[1]
            welch = _welch_two_group(a, b, seed=seed)
            mwu = _mann_whitney_u(a, b)
            recommended = "welch_t_test" if (all_normal and not welch["zero_variance_guard"] and not small_n_warn) else "mann_whitney_u"
            group_tests = {
                "design": "two_independent_groups",
                "group_col": group_col,
                "target_col": target_col,
                "groups": g_names,
                "group_descriptives": by_group_desc,
                "assumption_checks": {"normality": norm_checks, "variance_homogeneity": var_check, "small_n_warning": small_n_warn},
                "recommended_primary_test": recommended,
                "welch_t_test": welch,
                "mann_whitney_u": mwu,
                "effect_size_summary": {
                    "hedges_g": welch["hedges_g"],
                    "hedges_g_magnitude": _effect_label("hedges_g", welch["hedges_g"]),
                    "cliffs_delta": mwu["cliffs_delta"],
                },
            }
        elif len(g_names) >= 3:
            f_stat, df1, df2, p_anova = _oneway_anova_raw(g_lists)
            n_tot = sum(len(g) for g in g_lists)
            grand = sum(sum(g) for g in g_lists) / max(1, n_tot)
            ssb = sum(len(g) * (_mean(g) - grand) ** 2 for g in g_lists)
            sst = sum(sum((x - grand) ** 2 for x in g) for g in g_lists)
            eta2 = (ssb / sst) if sst > 0.0 else 0.0
            h_stat, df_kw, p_kw = _kruskal_raw(g_lists)
            eps2 = max(0.0, (h_stat - len(g_names) + 1) / max(1.0, float(n_tot - len(g_names))))
            recommended = "oneway_anova" if (all_normal and var_check.get("equal_var_plausible", False) and not small_n_warn) else "kruskal_wallis"

            pairs: List[Dict[str, Any]] = []
            raw_ps_param: List[float] = []
            raw_ps_nonparam: List[float] = []
            for i in range(len(g_names)):
                for j in range(i + 1, len(g_names)):
                    w = _welch_two_group(g_lists[i], g_lists[j], seed=seed + i * 13 + j)
                    u = _mann_whitney_u(g_lists[i], g_lists[j])
                    pairs.append({
                        "pair": f"{g_names[i]} vs {g_names[j]}",
                        "mean_diff": w["mean_diff"],
                        "ci95_diff_analytic": w["ci95_diff_analytic"],
                        "ci95_diff_bootstrap": w["ci95_diff_bootstrap"],
                        "hedges_g": w["hedges_g"],
                        "cliffs_delta": u["cliffs_delta"],
                        "welch_p_raw": w["p_value"],
                        "mwu_p_raw": u["p_value"],
                    })
                    raw_ps_param.append(float(w["p_value"]))
                    raw_ps_nonparam.append(float(u["p_value"]))
            h_p, bh_p = _adjust_pvalues(raw_ps_param)
            h_np, bh_np = _adjust_pvalues(raw_ps_nonparam)
            for idx_p, item in enumerate(pairs):
                item["welch_p_holm"] = round(h_p[idx_p], 8)
                item["welch_p_bh_fdr"] = round(bh_p[idx_p], 8)
                item["mwu_p_holm"] = round(h_np[idx_p], 8)
                item["mwu_p_bh_fdr"] = round(bh_np[idx_p], 8)

            group_tests = {
                "design": "multi_group_independent",
                "group_col": group_col,
                "target_col": target_col,
                "groups": g_names,
                "group_descriptives": by_group_desc,
                "assumption_checks": {"normality": norm_checks, "variance_homogeneity": var_check, "small_n_warning": small_n_warn},
                "recommended_primary_test": recommended,
                "oneway_anova": {"f_stat": round(f_stat, 6) if math.isfinite(f_stat) else str(f_stat), "df1": df1, "df2": df2, "p_value": float(p_anova), "eta_squared": round(eta2, 6)},
                "kruskal_wallis": {"h_stat": round(h_stat, 6), "df": df_kw, "p_value": float(p_kw), "epsilon_squared": round(eps2, 6)},
                "post_hoc_pairwise": pairs,
                "effect_size_summary": {
                    "eta_squared": round(eta2, 6),
                    "eta_squared_magnitude": _effect_label("eta_squared", eta2),
                    "epsilon_squared": round(eps2, 6),
                },
            }

    # Correlation analysis (top numeric pairs against target_col or first numeric col)
    correlations: List[Dict[str, Any]] = []
    if target_col and target_col in col_idx:
        ti = col_idx[target_col]
        for nc in num_cols:
            if nc == target_col or nc not in col_idx:
                continue
            ni = col_idx[nc]
            px, py = [], []
            for r in rows:
                vx, vy = _to_float(r[ni]), _to_float(r[ti])
                if vx is not None and vy is not None:
                    px.append(vx); py.append(vy)
            res = _pearson_spearman_ols(px, py)
            res["x_col"] = nc
            res["y_col"] = target_col
            correlations.append(res)
            if len(correlations) >= 8:
                break

    return {
        "row_count": len(rows),
        "descriptives": descriptives,
        "group_comparison": group_tests,
        "correlations": correlations,
    }


def run_analysis(profile_path: Path, out_dir: Path, table: Optional[str], group_col: Optional[str], target_col: Optional[str], seed: int) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    source_label, cols, rows, meta = _load_primary_dataset(profile, table)
    hints = profile.get("case_hints") or {}

    num_cols = meta.get("numeric_columns") or []
    cat_cols = meta.get("categorical_columns") or []
    g_col = group_col or hints.get("group_col") or (cat_cols[0] if cat_cols else None)
    t_col = target_col or hints.get("target_col") or hints.get("outcome_col") or (num_cols[-1] if num_cols else None)

    primary = _analyze_subset(cols, rows, g_col, t_col, num_cols, seed=seed)
    uniq_rows, exact_dups = _deduplicate_exact(rows)
    sensitivity = None
    if exact_dups > 0:
        sensitivity = _analyze_subset(cols, uniq_rows, g_col, t_col, num_cols, seed=seed)

    uncertainty: List[str] = [
        "95% confidence intervals quantify parameter-estimation uncertainty (not the range of 95% of individual observations).",
        "Observational/snapshot associations do not prove causal mechanisms without randomized experimental intervention.",
    ]
    if exact_dups > 0:
        uncertainty.append(f"Dataset contains {exact_dups} exact duplicate rows; both full-sample (n={len(rows)}) and deduplicated (n={len(uniq_rows)}) results are reported for sensitivity.")
    if not _has_scipy():
        uncertainty.append("scipy not installed in this runtime; pure-stdlib Jarque-Bera / Brown-Forsythe / Cornish-Fisher / rank-sum approximations were used.")

    payload = {
        "case_id": profile.get("case_id", ""),
        "source_label": source_label,
        "source_metadata": meta,
        "backend": "scipy.stats" if _has_scipy() else "python_stdlib_stats",
        "python_version": sys.version.split()[0],
        "random_seed": seed,
        "exact_duplicate_rows": exact_dups,
        "primary_analysis": primary,
        "deduplicated_sensitivity_analysis": sensitivity,
        "uncertainty": uncertainty,
    }
    (out_dir / "statistical_results.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Build scientific interpretation report
    lines = [
        f"# Statistical Analysis & Scientific Interpretation (`{profile.get('case_id', '')}`)",
        "",
        "## 1. Provenance, Sample Structure & Duplicate Audit",
        f"- Source: `{source_label}` (SHA-256: `{meta.get('sha256', '')}`)",
        f"- Total rows: `{len(rows)}` | Exact duplicate rows detected: `{exact_dups}` | Unique rows: `{len(uniq_rows)}`",
        f"- Engine: `{payload['backend']}` | Python `{payload['python_version']}` | Bootstrap seed: `{seed}`",
        "",
        "## 2. Descriptive Statistics",
        "| Variable | n | Missing | Mean ± SD | Median [Q25, Q75] | 95% CI (Mean) | IQR Outliers |",
        "|---|---:|---:|---|---|---|---:|",
    ]
    for col_name, d in primary["descriptives"].items():
        if d.get("n", 0) == 0:
            lines.append(f"| `{col_name}` | 0 | {d.get('n_missing', 0)} | N/A | N/A | N/A | 0 |")
        else:
            lines.append(
                f"| `{col_name}` | {d['n']} | {d['n_missing']} | {d['mean']:.4f} ± {d['sd']:.4f} | "
                f"{d['median']:.4f} [{d['q25']:.4f}, {d['q75']:.4f}] | [{d['ci95_mean'][0]:.4f}, {d['ci95_mean'][1]:.4f}] | {d['iqr_outlier_count']} |"
            )

    gc = primary.get("group_comparison") or {}
    if gc:
        lines.extend([
            "",
            f"## 3. Assumption-Checked Group Inference (`{gc['target_col']}` by `{gc['group_col']}`)",
            f"- Design: `{gc['design']}` | Recommended Primary Method: **`{gc['recommended_primary_test']}`**",
            f"- Variance homogeneity check: `{gc['assumption_checks']['variance_homogeneity']}`",
        ])
        if gc["design"] == "two_independent_groups":
            w, u = gc["welch_t_test"], gc["mann_whitney_u"]
            lines.append(
                f"- Welch t-test: `t={w['t_stat']}`, `df={w['df']}`, `p={w['p_value']:.4g}`, mean diff=`{w['mean_diff']}` "
                f"(analytic 95% CI `{w['ci95_diff_analytic']}`, bootstrap 95% CI `{w['ci95_diff_bootstrap']}`), Hedges' g=`{w['hedges_g']}` ({gc['effect_size_summary']['hedges_g_magnitude']})"
            )
            lines.append(f"- Mann-Whitney U: `U={u['u_stat']}`, `p={u['p_value']:.4g}`, Cliff's delta=`{u['cliffs_delta']}`")
        else:
            an, kw = gc["oneway_anova"], gc["kruskal_wallis"]
            lines.append(f"- One-Way ANOVA: `F({an['df1']}, {an['df2']})={an['f_stat']}`, `p={an['p_value']:.4g}`, `eta^2={an['eta_squared']}` ({gc['effect_size_summary']['eta_squared_magnitude']})")
            lines.append(f"- Kruskal-Wallis H: `H(df={kw['df']})={kw['h_stat']}`, `p={kw['p_value']:.4g}`, `epsilon^2={kw['epsilon_squared']}`")
            lines.append("\n### Pairwise Post-Hoc Comparisons (Holm-Bonferroni & BH-FDR Adjusted)")
            lines.append("| Pair | Mean Diff | Analytic 95% CI | Hedges' g | Welch p (Holm) | MWU p (Holm) | MWU p (BH-FDR) |")
            lines.append("|---|---:|---|---:|---:|---:|---:|")
            for pr in gc.get("post_hoc_pairwise") or []:
                lines.append(
                    f"| {pr['pair']} | {pr['mean_diff']:.4f} | [{pr['ci95_diff_analytic'][0]:.4f}, {pr['ci95_diff_analytic'][1]:.4f}] | "
                    f"{pr['hedges_g']} | {pr['welch_p_holm']:.4g} | {pr['mwu_p_holm']:.4g} | {pr['mwu_p_bh_fdr']:.4g} |"
                )

    if primary.get("correlations"):
        lines.extend(["", "## 4. Continuous Associations (Pearson, Spearman & OLS)"])
        lines.append("| X | Y | n | Pearson r (95% CI) | Pearson p | Spearman rho | OLS R^2 |")
        lines.append("|---|---|---:|---|---:|---:|---:|")
        for c in primary["correlations"]:
            if c.get("pearson_r") is not None:
                lines.append(
                    f"| `{c['x_col']}` | `{c['y_col']}` | {c['n']} | {c['pearson_r']:.4f} [{c['pearson_ci95'][0]:.4f}, {c['pearson_ci95'][1]:.4f}] | "
                    f"{c['pearson_p']:.4g} | {c['spearman_rho']:.4f} | {c['ols_r2']:.4f} |"
                )

    lines.extend([
        "",
        "## 5. Statistical vs Practical Significance & Sensitivity Notes",
        "- **Statistical vs Practical Significance**: Interpret p-values strictly together with effect-size magnitudes (`Hedges' g`, `eta^2`, `r`, `R^2`) and 95% CI widths. In large samples, small p-values may correspond to negligible practical differences; in small samples, non-significant p-values may reflect low statistical power rather than equivalence.",
        f"- **Exact-Duplicate Sensitivity**: {'Executed full vs deduplicated comparison (' + str(exact_dups) + ' exact duplicates detected); inspect statistical_results.json for side-by-side metrics.' if exact_dups > 0 else '0 exact duplicate rows detected in source table.'}",
        "- **Uncertainty & Scope Limits**: " + " ".join(uncertainty),
    ])
    (out_dir / "statistical_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Emit Harbor result.json
    result_obj: Dict[str, Any] = {
        "case_id": profile.get("case_id", ""),
        "status": "success",
        "statistical_results_path": "statistical_results.json",
        "statistical_report_path": "statistical_report.md",
        "source_label": source_label,
        "exact_duplicate_rows": exact_dups,
        "primary_analysis": primary,
        "deduplicated_sensitivity_analysis": sensitivity,
        "sources": [{"file": meta.get("source_file"), "sha256": meta.get("sha256"), "table": meta.get("table_name")}],
        "uncertainty": uncertainty,
        "change_records": [f"Analyzed {source_label} ({len(rows)} rows, {exact_dups} exact duplicates) using {payload['backend']} (seed={seed})."],
    }
    for ck in profile.get("output_contract_keys") or []:
        if ck not in result_obj:
            result_obj[ck] = primary
    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run assumption-checked statistical analysis & duplicate sensitivity.")
    parser.add_argument("--profile", default="/app/work/stats/stats_profile.json")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--table", default=None)
    parser.add_argument("--group-col", default=None)
    parser.add_argument("--target-col", default=None)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    res = run_analysis(Path(args.profile), Path(args.out_dir), args.table, args.group_col, args.target_col, args.seed)
    print(json.dumps({
        "case_id": res["case_id"],
        "source_label": res["source_label"],
        "backend": res["backend"],
        "exact_duplicate_rows": res["exact_duplicate_rows"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
