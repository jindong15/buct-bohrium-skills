#!/usr/bin/env python3
"""
run_statistical_analysis.py — v2 assumption-checked statistical analysis engine for
data-stats-inference-audit (challenge-c0e1e220).

Pure Python 3.8+ stdlib + optional scipy.stats. Covers:
- SQLite (.db/.sqlite/.sqlite3), CSV/TSV, and XLSX inputs (selecting largest data table).
- Descriptive statistics with accurate t_crit 95% CIs, skewness, kurtosis, IQR outliers.
- Normality & variance homogeneity checks (Shapiro-Wilk/Levene via scipy or JB/Brown-Forsythe).
- 2-group: Welch's t-test & Mann-Whitney U + Cohen's d, Hedges' g, Cliff's delta.
- >=3-group: Classical ANOVA (eta^2, omega^2), Welch's One-Way ANOVA, Kruskal-Wallis (eps^2)
  + Holm-Bonferroni & BH-FDR post-hoc pairwise comparisons + multi-feature screening.
- Continuous multivariable: Pearson r, Spearman rho (with Holm/BH-FDR, up to 20 predictors)
  + pure-stdlib Multivariable OLS (R^2, adj_R^2, RMSE, overall F, beta, std_beta, SE, t, p,
    p_bh_fdr, 95% CI, and VIF collinearity diagnostics).
- Paired designs (--paired-cols pre,post): Paired t-test (Cohen's dz) & Wilcoxon signed-rank.
- Categorical contingency (--contingency-cols c1,c2): Chi-square (Cramer's V) + 2x2 Fisher exact
  test (log-gamma) & Odds Ratio + 95% CI.
- Side-by-side Sensitivity Table: Full Sample vs Deduplicated vs Outlier-Trimmed.
- Data-driven chart_recommendations & semantic Harbor output_contract mapping.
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

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from inspect_stats_case import read_xlsx_sheet  # noqa: E402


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


def _safe_round(v: Optional[float], digits: int = 6) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
        return round(f, digits) if math.isfinite(f) else None
    except Exception:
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
    if x <= 0.0:
        return 1.0
    if df == 1:
        return 2.0 * _norm_sf(math.sqrt(x))
    if df == 2:
        return math.exp(-0.5 * x)
    z = ((x / df) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df))) / math.sqrt(2.0 / (9.0 * df))
    return max(0.0, min(1.0, _norm_sf(z)))


def _t_two_sided_p(t_stat: float, df: float) -> float:
    if _has_scipy():
        from scipy import stats as sp_stats  # type: ignore

        return float(2.0 * sp_stats.t.sf(abs(t_stat), max(1.0, df)))
    a = abs(t_stat)
    d = max(1.0, df)
    z = a * (1.0 - 1.0 / (4.0 * d)) / math.sqrt(1.0 + (a * a) / (2.0 * d))
    return max(0.0, min(1.0, 2.0 * _norm_sf(z)))


def _t_ppf_975(df: float) -> float:
    d = max(1.0, float(df))
    if _has_scipy():
        from scipy import stats as sp_stats  # type: ignore

        return float(sp_stats.t.ppf(0.975, d))
    # Accurate binary search over _t_two_sided_p for alpha = 0.05
    lo, hi = 1.9, 15.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if _t_two_sided_p(mid, d) > 0.05:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _f_sf(f_stat: float, df1: float, df2: float) -> float:
    if not math.isfinite(f_stat):
        return 0.0
    if f_stat <= 0.0:
        return 1.0
    if _has_scipy():
        from scipy import stats as sp_stats  # type: ignore

        return float(sp_stats.f.sf(f_stat, max(1.0, df1), max(1.0, df2)))
    a1 = 2.0 / (9.0 * max(1.0, df1))
    a2 = 2.0 / (9.0 * max(1.0, df2))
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
    skew, kurt_ex = 0.0, 0.0
    if n >= 3 and sd > 0.0:
        m3 = sum((x - m) ** 3 for x in xs) / n
        m4 = sum((x - m) ** 4 for x in xs) / n
        s_pop = math.sqrt(_var(xs, ddof=0))
        if s_pop > 0.0:
            skew = m3 / (s_pop ** 3)
            kurt_ex = m4 / (s_pop ** 4) - 3.0
    se = sd / math.sqrt(n) if n >= 2 else 0.0
    t_crit = _t_ppf_975(n - 1) if n >= 2 else 0.0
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
    if _sd(xs, ddof=1) == 0.0:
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
    z_groups = [[abs(x - _quantile(sorted(g), 0.5)) for x in g] for g in valid]
    f_stat, df1, df2, pval = _oneway_anova_raw(z_groups)
    return {"method": "brown_forsythe_stdlib", "statistic": _safe_round(f_stat), "df1": df1, "df2": df2, "p_value": float(pval), "equal_var_plausible": bool(pval >= 0.05)}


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
        return (1e12 if ssb > 0 else 0.0), df1, df2, (0.0 if ssb > 0 else 1.0)
    f_stat = (ssb / df1) / (ssw / df2)
    return f_stat, df1, df2, _f_sf(f_stat, df1, df2)


def _welch_oneway_anova(groups: List[Sequence[float]]) -> Dict[str, Any]:
    k = len(groups)
    if k < 2 or any(len(g) < 2 for g in groups):
        return {"f_stat": None, "df1": max(1, k - 1), "df2": None, "p_value": None}
    ws = []
    ms = []
    ns = []
    for g in groups:
        v = _var(g, ddof=1)
        if v <= 1e-15:
            return {"f_stat": None, "df1": k - 1, "df2": None, "p_value": None, "note": "zero_variance_group"}
        ns.append(len(g))
        ms.append(_mean(g))
        ws.append(len(g) / v)
    w_sum = sum(ws)
    x_bar = sum(w * m for w, m in zip(ws, ms)) / w_sum
    num = sum(w * (m - x_bar) ** 2 for w, m in zip(ws, ms)) / (k - 1)
    lam = sum(((1.0 - w / w_sum) ** 2) / max(1, n - 1) for w, n in zip(ws, ns))
    den = 1.0 + (2.0 * (k - 2) / (k * k - 1)) * lam
    f_w = num / max(1e-12, den)
    df2_w = (k * k - 1) / max(1e-12, 3.0 * lam)
    return {
        "f_stat": _safe_round(f_w),
        "df1": k - 1,
        "df2": _safe_round(df2_w, 4),
        "p_value": float(_f_sf(f_w, k - 1, df2_w)),
    }


def _kruskal_raw(groups: List[Sequence[float]]) -> Tuple[float, int, float]:
    pooled: List[float] = []
    sizes: List[int] = []
    for g in groups:
        pooled.extend(g)
        sizes.append(len(g))
    n, k = len(pooled), len(groups)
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
        t_stat = 0.0 if diff == 0.0 else 1e12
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
    t_crit = _t_ppf_975(df)
    ci_analytic = [round(diff - t_crit * se, 6), round(diff + t_crit * se, 6)]
    rng = random.Random(seed)
    boots = sorted(_mean([a[rng.randrange(n1)] for _ in range(n1)]) - _mean([b[rng.randrange(n2)] for _ in range(n2)]) for _ in range(400))
    ci_boot = [round(_quantile(boots, 0.025), 6), round(_quantile(boots, 0.975), 6)]
    return {
        "mean_diff": round(diff, 6),
        "t_stat": _safe_round(t_stat),
        "df": round(df, 4),
        "p_value": float(p_val),
        "cohens_d": _safe_round(cohens_d),
        "hedges_g": _safe_round(hedges_g),
        "ci95_diff_analytic": ci_analytic,
        "ci95_diff_bootstrap": ci_boot,
        "zero_variance_guard": zero_var,
    }


def _adjust_pvalues(pvals: List[float]) -> Tuple[List[float], List[float]]:
    m = len(pvals)
    if m == 0:
        return [], []
    indexed = sorted(enumerate(pvals), key=lambda kv: kv[1])
    holm = [0.0] * m
    prev = 0.0
    for rank, (orig_i, pv) in enumerate(indexed):
        adj = min(1.0, max(prev, pv * (m - rank)))
        holm[orig_i] = adj
        prev = adj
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


def _invert_matrix(mat: List[List[float]]) -> Optional[List[List[float]]]:
    """Invert square matrix via Gauss-Jordan elimination with partial pivoting."""
    n = len(mat)
    aug = [list(mat[i]) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for col in range(n):
        piv_row = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv_row][col]) < 1e-12:
            return None
        if piv_row != col:
            aug[col], aug[piv_row] = aug[piv_row], aug[col]
        piv = aug[col][col]
        for j in range(2 * n):
            aug[col][j] /= piv
        for r in range(n):
            if r == col:
                continue
            factor = aug[r][col]
            if factor != 0.0:
                for j in range(2 * n):
                    aug[r][j] -= factor * aug[col][j]
    return [row[n:] for row in aug]


def _fit_multivariable_ols(rows: List[Tuple[Any, ...]], col_idx: Dict[str, int], y_col: str, x_cols: List[str]) -> Optional[Dict[str, Any]]:
    if len(x_cols) < 2 or y_col not in col_idx:
        return None
    use_x = [c for c in x_cols if c in col_idx and c != y_col][:15]
    if len(use_x) < 2:
        return None
    X_raw: List[List[float]] = []
    y_raw: List[float] = []
    for r in rows:
        yv = _to_float(r[col_idx[y_col]])
        if yv is None:
            continue
        xvs = [_to_float(r[col_idx[xc]]) for xc in use_x]
        if any(v is None for v in xvs):
            continue
        X_raw.append([float(v) for v in xvs if v is not None])
        y_raw.append(yv)

    n = len(y_raw)
    p = len(use_x)
    if n <= p + 2:
        return {"n": n, "predictors": use_x, "note": "Insufficient complete-case rows for multivariable OLS."}

    # Drop zero-variance predictors before fitting
    keep_idx = [j for j in range(p) if _sd([row[j] for row in X_raw], ddof=1) > 1e-12]
    if len(keep_idx) < 2:
        return None
    use_x = [use_x[j] for j in keep_idx]
    X_raw = [[row[j] for j in keep_idx] for row in X_raw]
    p = len(use_x)

    # Design matrix with intercept
    k = p + 1
    XtX = [[0.0] * k for _ in range(k)]
    Xty = [0.0] * k
    for i in range(n):
        xi = [1.0] + X_raw[i]
        yi = y_raw[i]
        for a in range(k):
            Xty[a] += xi[a] * yi
            for b in range(k):
                XtX[a][b] += xi[a] * xi[b]

    inv_XtX = _invert_matrix(XtX)
    if inv_XtX is None:
        return {"n": n, "target": y_col, "predictors": use_x, "collinearity_warning": "Singular X^T X matrix (perfect collinearity)."}

    beta = [sum(inv_XtX[a][b] * Xty[b] for b in range(k)) for a in range(k)]
    my = _mean(y_raw)
    sy = _sd(y_raw, ddof=1)
    y_hat = [beta[0] + sum(beta[j + 1] * X_raw[i][j] for j in range(p)) for i in range(n)]
    sse = sum((y_raw[i] - y_hat[i]) ** 2 for i in range(n))
    sst = sum((y_raw[i] - my) ** 2 for i in range(n))
    r2 = 1.0 - (sse / sst) if sst > 0.0 else 0.0
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - p - 1)
    mse = sse / max(1, n - p - 1)
    rmse = math.sqrt(max(0.0, sse / max(1, n)))
    f_model = ((sst - sse) / p) / max(1e-12, mse) if sst > sse else 0.0
    p_model = _f_sf(f_model, p, n - p - 1)
    t_crit = _t_ppf_975(n - p - 1)

    # Auxiliary VIF regressions for each predictor
    vifs: List[Optional[float]] = []
    for j in range(p):
        other = [m for m in range(p) if m != j]
        yj = [row[j] for row in X_raw]
        ko = len(other) + 1
        AXtX = [[0.0] * ko for _ in range(ko)]
        AXty = [0.0] * ko
        for i in range(n):
            xi = [1.0] + [X_raw[i][m] for m in other]
            for a in range(ko):
                AXty[a] += xi[a] * yj[i]
                for b in range(ko):
                    AXtX[a][b] += xi[a] * xi[b]
        ainv = _invert_matrix(AXtX)
        if ainv is None:
            vifs.append(None)
            continue
        ab = [sum(ainv[a][b] * AXty[b] for b in range(ko)) for a in range(ko)]
        myj = _mean(yj)
        asse = sum((yj[i] - (ab[0] + sum(ab[m + 1] * X_raw[i][other[m]] for m in range(len(other))))) ** 2 for i in range(n))
        asst = sum((yj[i] - myj) ** 2 for i in range(n))
        ar2 = max(0.0, min(0.999999, 1.0 - asse / max(1e-12, asst)))
        vifs.append(round(1.0 / max(1e-6, 1.0 - ar2), 3))

    # Additive OLS residual diagnostics: normality, Breusch-Pagan, leverage, Cook's D & HC3 robust SEs
    resids = [y_raw[i] - y_hat[i] for i in range(n)]
    resid_norm = _normality_check(resids)
    h_diag: List[float] = []
    cooks: List[float] = []
    for i in range(n):
        xi = [1.0] + X_raw[i]
        hi = 0.0
        for a in range(k):
            for b in range(k):
                hi += xi[a] * inv_XtX[a][b] * xi[b]
        hi = max(0.0, min(0.999999, hi))
        h_diag.append(hi)
        denom = max(1e-12, (1.0 - hi) ** 2 * k * max(1e-12, mse))
        cooks.append((resids[i] ** 2) * hi / denom)
    # HC3 sandwich covariance: (X'X)^-1 (sum x_i x_i' * e_i^2 / (1-h_i)^2) (X'X)^-1
    meat = [[0.0] * k for _ in range(k)]
    for i in range(n):
        xi = [1.0] + X_raw[i]
        w_hc3 = (resids[i] / max(1e-6, 1.0 - h_diag[i])) ** 2
        for a in range(k):
            for b in range(k):
                meat[a][b] += w_hc3 * xi[a] * xi[b]
    tmp_m = [[sum(inv_XtX[a][c] * meat[c][b] for c in range(k)) for b in range(k)] for a in range(k)]
    cov_hc3 = [[sum(tmp_m[a][c] * inv_XtX[c][b] for c in range(k)) for b in range(k)] for a in range(k)]
    # Breusch-Pagan LM test (regress e_i^2 / mean(e^2) on X)
    e2_mean = sum(e * e for e in resids) / max(1, n)
    bp_stat, bp_p = 0.0, 1.0
    if e2_mean > 1e-12:
        g_vec = [(e * e) / e2_mean for e in resids]
        bp_ty = [sum(([1.0] + X_raw[i])[a] * g_vec[i] for i in range(n)) for a in range(k)]
        bp_b = [sum(inv_XtX[a][b] * bp_ty[b] for b in range(k)) for a in range(k)]
        g_hat = [bp_b[0] + sum(bp_b[j + 1] * X_raw[i][j] for j in range(p)) for i in range(n)]
        g_bar = _mean(g_vec)
        bp_ssr = sum((gh - g_bar) ** 2 for gh in g_hat)
        bp_stat = max(0.0, 0.5 * bp_ssr)
        bp_p = _chi2_sf_stdlib(bp_stat, p)

    coeffs: List[Dict[str, Any]] = []
    raw_ps: List[float] = []
    for j, xname in enumerate(use_x):
        se_j = math.sqrt(max(0.0, mse * inv_XtX[j + 1][j + 1]))
        se_hc3_j = math.sqrt(max(0.0, cov_hc3[j + 1][j + 1]))
        bj = beta[j + 1]
        tj = (bj / se_j) if se_j > 0.0 else 0.0
        pj = _t_two_sided_p(tj, n - p - 1) if se_j > 0.0 else 1.0
        t_hc3 = (bj / se_hc3_j) if se_hc3_j > 0.0 else 0.0
        p_hc3 = _t_two_sided_p(t_hc3, n - p - 1) if se_hc3_j > 0.0 else 1.0
        sx = _sd([row[j] for row in X_raw], ddof=1)
        std_b = (bj * sx / sy) if sy > 0.0 else 0.0
        coeffs.append({
            "predictor": xname,
            "beta": round(bj, 6),
            "std_beta": round(std_b, 6),
            "se": round(se_j, 6),
            "se_hc3": round(se_hc3_j, 6),
            "t_stat": round(tj, 6),
            "p_value": float(pj),
            "p_hc3": float(p_hc3),
            "ci95": [round(bj - t_crit * se_j, 6), round(bj + t_crit * se_j, 6)],
            "vif": vifs[j],
        })
        raw_ps.append(float(pj))
    _, bh_ps = _adjust_pvalues(raw_ps)
    for idx_c, item in enumerate(coeffs):
        item["p_bh_fdr"] = round(bh_ps[idx_c], 8)

    return {
        "target": y_col,
        "predictors": use_x,
        "n": n,
        "intercept": round(beta[0], 6),
        "r2": round(r2, 6),
        "adj_r2": round(adj_r2, 6),
        "rmse": round(rmse, 6),
        "f_stat": _safe_round(f_model),
        "df1": p,
        "df2": n - p - 1,
        "p_model": float(p_model),
        "residual_diagnostics": {
            "normality": resid_norm,
            "breusch_pagan": {"lm_stat": round(bp_stat, 4), "df": p, "p_value": round(bp_p, 6), "heteroscedasticity_detected": bp_p < 0.05},
            "max_cooks_d": round(max(cooks) if cooks else 0.0, 6),
            "high_influence_count": sum(1 for d in cooks if d > (4.0 / max(1, n))),
            "high_leverage_count": sum(1 for h in h_diag if h > (2.0 * k / max(1, n))),
        },
        "coefficients": coeffs,
        "high_collinearity_predictors": [c["predictor"] for c in coeffs if c["vif"] is not None and c["vif"] >= 10.0],
    }


def _paired_analysis(rows: List[Tuple[Any, ...]], col_idx: Dict[str, int], pre_col: str, post_col: str, seed: int = 42) -> Optional[Dict[str, Any]]:
    if pre_col not in col_idx or post_col not in col_idx:
        return None
    pres, posts = [], []
    for r in rows:
        a = _to_float(r[col_idx[pre_col]])
        b = _to_float(r[col_idx[post_col]])
        if a is not None and b is not None:
            pres.append(a)
            posts.append(b)
    n = len(pres)
    if n < 3:
        return {"pre_col": pre_col, "post_col": post_col, "n": n, "note": "Insufficient paired rows (n < 3)."}
    diffs = [b - a for a, b in zip(pres, posts)]
    md = _mean(diffs)
    sdd = _sd(diffs, ddof=1)
    se = sdd / math.sqrt(n)
    t_stat = (md / se) if se > 0.0 else (0.0 if md == 0.0 else 1e12)
    p_t = _t_two_sided_p(t_stat, n - 1) if se > 0.0 else (1.0 if md == 0.0 else 0.0)
    cohens_dz = (md / sdd) if sdd > 0.0 else None
    t_crit = _t_ppf_975(n - 1)
    ci_a = [round(md - t_crit * se, 6), round(md + t_crit * se, 6)]
    rng = random.Random(seed)
    boots = sorted(_mean([diffs[rng.randrange(n)] for _ in range(n)]) for _ in range(400))
    ci_b = [round(_quantile(boots, 0.025), 6), round(_quantile(boots, 0.975), 6)]

    # Wilcoxon signed-rank (drop zero differences)
    nz = [d for d in diffs if d != 0.0]
    m = len(nz)
    if m == 0:
        w_stat, p_w, r_rb = 0.0, 1.0, 0.0
    else:
        rks = _ranks([abs(d) for d in nz])
        w_pos = sum(rk for d, rk in zip(nz, rks) if d > 0)
        w_neg = sum(rk for d, rk in zip(nz, rks) if d < 0)
        w_stat = min(w_pos, w_neg)
        mu_w = m * (m + 1) / 4.0
        var_w = m * (m + 1) * (2 * m + 1) / 24.0
        z_w = (abs(w_stat - mu_w) - 0.5) / math.sqrt(max(1e-12, var_w))
        p_w = float(min(1.0, 2.0 * _norm_sf(max(0.0, z_w))))
        r_rb = (w_pos - w_neg) / max(1e-12, w_pos + w_neg)

    norm_d = _normality_check(diffs)
    return {
        "pre_col": pre_col,
        "post_col": post_col,
        "n": n,
        "mean_diff": round(md, 6),
        "sd_diff": round(sdd, 6),
        "diff_normality": norm_d,
        "recommended_primary_test": "paired_t_test" if norm_d.get("normal_plausible", False) else "wilcoxon_signed_rank",
        "paired_t_test": {
            "t_stat": _safe_round(t_stat),
            "df": n - 1,
            "p_value": float(p_t),
            "cohens_dz": _safe_round(cohens_dz),
            "ci95_diff_analytic": ci_a,
            "ci95_diff_bootstrap": ci_b,
        },
        "wilcoxon_signed_rank": {
            "w_stat": round(w_stat, 4),
            "p_value": p_w,
            "rank_biserial_r": round(r_rb, 6),
        },
    }


def _log_choose(n: int, k: int) -> float:
    return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)


def _fisher_exact_2x2(a: int, b: int, c: int, d: int) -> float:
    r1, r2 = a + b, c + d
    c1, c2 = a + c, b + d
    n = r1 + r2
    if n == 0:
        return 1.0

    def _prob(x: int) -> float:
        return math.exp(_log_choose(r1, x) + _log_choose(r2, c1 - x) - _log_choose(n, c1))

    p_obs = _prob(a)
    lo = max(0, c1 - r2)
    hi = min(r1, c1)
    pval = sum(_prob(x) for x in range(lo, hi + 1) if _prob(x) <= p_obs * (1.0 + 1e-9))
    return min(1.0, max(0.0, pval))


def _contingency_analysis(rows: List[Tuple[Any, ...]], col_idx: Dict[str, int], col1: str, col2: str) -> Optional[Dict[str, Any]]:
    if col1 not in col_idx or col2 not in col_idx:
        return None
    i1, i2 = col_idx[col1], col_idx[col2]
    r_cats: Dict[str, int] = {}
    c_cats: Dict[str, int] = {}
    counts: Dict[Tuple[str, str], int] = {}
    n = 0
    for r in rows:
        v1 = "" if r[i1] is None else str(r[i1]).strip()
        v2 = "" if r[i2] is None else str(r[i2]).strip()
        if not v1 or not v2 or v1.lower() in MISSING_STRS or v2.lower() in MISSING_STRS:
            continue
        r_cats[v1] = r_cats.get(v1, 0) + 1
        c_cats[v2] = c_cats.get(v2, 0) + 1
        counts[(v1, v2)] = counts.get((v1, v2), 0) + 1
        n += 1
    r_list = sorted(r_cats.keys())
    c_list = sorted(c_cats.keys())
    if len(r_list) < 2 or len(c_list) < 2 or n == 0:
        return None
    chi2 = 0.0
    min_exp = float("inf")
    for rk in r_list:
        for ck in c_list:
            obs = counts.get((rk, ck), 0)
            exp = (r_cats[rk] * c_cats[ck]) / n
            min_exp = min(min_exp, exp)
            if exp > 0:
                chi2 += ((obs - exp) ** 2) / exp
    df = (len(r_list) - 1) * (len(c_list) - 1)
    p_chi2 = _chi2_sf_stdlib(chi2, df)
    cramers_v = math.sqrt(chi2 / max(1.0, n * min(len(r_list) - 1, len(c_list) - 1)))

    out: Dict[str, Any] = {
        "col1": col1,
        "col2": col2,
        "n": n,
        "shape": [len(r_list), len(c_list)],
        "row_labels": r_list,
        "col_labels": c_list,
        "chi2": round(chi2, 6),
        "df": df,
        "p_chi2": float(p_chi2),
        "cramers_v": round(cramers_v, 6),
        "min_expected_count": round(min_exp, 3),
    }
    if len(r_list) == 2 and len(c_list) == 2:
        a = counts.get((r_list[0], c_list[0]), 0)
        b = counts.get((r_list[0], c_list[1]), 0)
        c = counts.get((r_list[1], c_list[0]), 0)
        d = counts.get((r_list[1], c_list[1]), 0)
        p_fish = _fisher_exact_2x2(a, b, c, d)
        # Haldane-Anscombe 0.5 continuity correction if any cell == 0
        aa, bb, cc, dd = (a + 0.5, b + 0.5, c + 0.5, d + 0.5) if min(a, b, c, d) == 0 else (float(a), float(b), float(c), float(d))
        odds_r = (aa * dd) / (bb * cc)
        se_log_or = math.sqrt(1.0 / aa + 1.0 / bb + 1.0 / cc + 1.0 / dd)
        out["fisher_exact_p"] = float(p_fish)
        out["odds_ratio"] = round(odds_r, 6)
        out["odds_ratio_ci95"] = [round(math.exp(math.log(odds_r) - 1.96 * se_log_or), 6), round(math.exp(math.log(odds_r) + 1.96 * se_log_or), 6)]
    return out


def _effect_label(metric_name: str, val: Optional[float]) -> str:
    if val is None:
        return "undefined"
    a = abs(val)
    if metric_name in ("cohens_d", "hedges_g", "cohens_dz"):
        return "negligible" if a < 0.2 else ("small" if a < 0.5 else ("medium" if a < 0.8 else "large"))
    if metric_name in ("eta_squared", "omega_squared", "eps_squared", "ols_r2"):
        return "negligible" if a < 0.01 else ("small" if a < 0.06 else ("medium" if a < 0.14 else "large"))
    return "weak" if a < 0.3 else ("moderate" if a < 0.6 else "strong")


def _load_primary_dataset(profile: Dict[str, Any], table_name: Optional[str]) -> Tuple[str, List[str], List[Tuple[Any, ...]], Dict[str, Any]]:
    if profile.get("sqlite_sources"):
        db = profile["sqlite_sources"][0]
        tables = db.get("tables") or []
        if not tables:
            raise ValueError("SQLite database contains no user tables.")
        chosen = None
        if table_name:
            chosen = next((t for t in tables if t["table_name"] == table_name), None)
        if chosen is None:
            data_tables = [t for t in tables if t.get("role", "data") == "data"] or tables
            chosen = max(data_tables, key=lambda t: t["row_count"])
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
        tabs = profile["tabular_sources"]
        data_tabs = [t for t in tabs if t.get("role", "data") == "data"] or tabs
        tab = max(data_tabs, key=lambda t: t["row_count"])
        if tab.get("kind") == "xlsx":
            cols, rows = read_xlsx_sheet(Path(tab["path"]))
        else:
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
    raise ValueError("No SQLite or CSV/TSV/XLSX dataset found in stats_profile.json.")


def _deduplicate_exact(rows: List[Tuple[Any, ...]]) -> Tuple[List[Tuple[Any, ...]], int]:
    seen = set()
    uniq, dups = [], 0
    for r in rows:
        sig = tuple("" if x is None else str(x).strip() for x in r)
        if sig in seen:
            dups += 1
        else:
            seen.add(sig)
            uniq.append(r)
    return uniq, dups


def _trim_target_outliers(cols: List[str], rows: List[Tuple[Any, ...]], target_col: Optional[str]) -> Tuple[List[Tuple[Any, ...]], int]:
    if not target_col or target_col not in cols:
        return rows, 0
    ti = cols.index(target_col)
    vals = sorted(v for v in (_to_float(r[ti]) for r in rows) if v is not None)
    if len(vals) < 6:
        return rows, 0
    q1, q3 = _quantile(vals, 0.25), _quantile(vals, 0.75)
    iqr = q3 - q1
    if iqr <= 0.0:
        return rows, 0
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    kept = []
    removed = 0
    for r in rows:
        v = _to_float(r[ti])
        if v is not None and (v < lo or v > hi):
            removed += 1
        else:
            kept.append(r)
    return kept, removed


def _group_omnibus(g_names: List[str], g_lists: List[List[float]], group_col: str, target_col: str) -> Dict[str, Any]:
    norm_checks = {k: _normality_check(g) for k, g in zip(g_names, g_lists)}
    var_check = _variance_check(g_lists)
    all_normal = all(v.get("normal_plausible", False) for v in norm_checks.values())
    eq_var = bool(var_check.get("equal_var_plausible", False))
    small_n_warn = any(len(g) < 5 for g in g_lists)
    f_stat, df1, df2, p_anova = _oneway_anova_raw(g_lists)
    n_tot = sum(len(g) for g in g_lists)
    grand = sum(sum(g) for g in g_lists) / max(1, n_tot)
    ssb = sum(len(g) * (_mean(g) - grand) ** 2 for g in g_lists)
    ssw = sum(sum((x - _mean(g)) ** 2 for x in g) for g in g_lists)
    sst = ssb + ssw
    eta2 = (ssb / sst) if sst > 0.0 else 0.0
    msw = ssw / max(1, n_tot - len(g_names))
    omega2 = max(0.0, (ssb - (len(g_names) - 1) * msw) / max(1e-12, sst + msw))
    welch_an = _welch_oneway_anova(g_lists)
    h_stat, df_kw, p_kw = _kruskal_raw(g_lists)
    eps2 = max(0.0, (h_stat - len(g_names) + 1) / max(1.0, float(n_tot - len(g_names))))

    if small_n_warn or not all_normal:
        rec = "kruskal_wallis"
        prim_p = float(p_kw)
    elif eq_var:
        rec = "oneway_anova"
        prim_p = float(p_anova)
    else:
        rec = "welch_oneway_anova"
        prim_p = float(welch_an["p_value"]) if welch_an.get("p_value") is not None else float(p_kw)

    return {
        "feature": target_col,
        "group_col": group_col,
        "assumption_checks": {"normality": norm_checks, "variance_homogeneity": var_check, "small_n_warning": small_n_warn},
        "recommended_primary_test": rec,
        "primary_p": prim_p,
        "oneway_anova": {"f_stat": _safe_round(f_stat), "df1": df1, "df2": df2, "p_value": float(p_anova), "eta_squared": round(eta2, 6), "omega_squared": round(omega2, 6)},
        "welch_oneway_anova": welch_an,
        "kruskal_wallis": {"h_stat": round(h_stat, 6), "df": df_kw, "p_value": float(p_kw), "epsilon_squared": round(eps2, 6)},
        "effect_size_summary": {
            "eta_squared": round(eta2, 6),
            "omega_squared": round(omega2, 6),
            "eta_squared_magnitude": _effect_label("eta_squared", eta2),
            "epsilon_squared": round(eps2, 6),
        },
    }


def _analyze_subset(
    cols: List[str],
    rows: List[Tuple[Any, ...]],
    group_col: Optional[str],
    target_col: Optional[str],
    num_cols: List[str],
    corr_cols: Optional[List[str]],
    paired_cols: Optional[Tuple[str, str]],
    contingency_cols: Optional[Tuple[str, str]],
    seed: int,
    screen_cols: Optional[List[str]] = None,
) -> Dict[str, Any]:
    col_idx = {c: i for i, c in enumerate(cols)}
    descriptives: Dict[str, Any] = {}
    for nc in num_cols:
        if nc in col_idx:
            xs = [v for v in (_to_float(r[col_idx[nc]]) for r in rows) if v is not None]
            descriptives[nc] = _descriptive(xs, len(rows))

    group_tests: Dict[str, Any] = {}
    multi_feature_screen: List[Dict[str, Any]] = []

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
        by_group_desc = {k: _descriptive(grouped[k], len(grouped[k])) for k in g_names}

        if len(g_names) == 2:
            a, b = g_lists[0], g_lists[1]
            norm_checks = {k: _normality_check(grouped[k]) for k in g_names}
            var_check = _variance_check(g_lists)
            all_normal = all(v.get("normal_plausible", False) for v in norm_checks.values())
            small_n_warn = any(len(grouped[k]) < 5 for k in g_names)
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
                "primary_p": float(welch["p_value"] if recommended == "welch_t_test" else (mwu["p_value"] or 1.0)),
                "welch_t_test": welch,
                "mann_whitney_u": mwu,
                "effect_size_summary": {
                    "hedges_g": welch["hedges_g"],
                    "hedges_g_magnitude": _effect_label("hedges_g", welch["hedges_g"]),
                    "cliffs_delta": mwu["cliffs_delta"],
                },
            }
        elif len(g_names) >= 3:
            omni = _group_omnibus(g_names, g_lists, group_col, target_col)
            pairs: List[Dict[str, Any]] = []
            raw_ps_p, raw_ps_np = [], []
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
                    raw_ps_p.append(float(w["p_value"]))
                    raw_ps_np.append(float(u["p_value"]))
            h_p, bh_p = _adjust_pvalues(raw_ps_p)
            h_np, bh_np = _adjust_pvalues(raw_ps_np)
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
                "post_hoc_pairwise": pairs,
                **omni,
            }
            # Multi-feature screening wired to --target-cols (sorted by eta^2 desc)
            scr_ps: List[float] = []
            scr_pool = [c for c in (screen_cols if screen_cols else num_cols) if c in col_idx][:20]
            for fc in scr_pool:
                if fc not in col_idx:
                    continue
                fi = col_idx[fc]
                fg: Dict[str, List[float]] = {}
                for r in rows:
                    gv = "" if r[gi] is None else str(r[gi]).strip()
                    fv = _to_float(r[fi])
                    if gv and fv is not None:
                        fg.setdefault(gv, []).append(fv)
                if len(fg) >= 3:
                    fgn = sorted(fg.keys())
                    fgl = [fg[k] for k in fgn]
                    fo = _group_omnibus(fgn, fgl, group_col, fc)
                    multi_feature_screen.append({
                        "feature": fc,
                        "recommended_test": fo["recommended_primary_test"],
                        "primary_p": fo["primary_p"],
                        "eta_squared": fo["effect_size_summary"]["eta_squared"],
                        "omega_squared": fo["effect_size_summary"]["omega_squared"],
                        "epsilon_squared": fo["effect_size_summary"]["epsilon_squared"],
                    })
                    scr_ps.append(float(fo["primary_p"]))
            if scr_ps:
                sh_p, sbh_p = _adjust_pvalues(scr_ps)
                for i_s, item in enumerate(multi_feature_screen):
                    item["p_holm"] = round(sh_p[i_s], 8)
                    item["p_bh_fdr"] = round(sbh_p[i_s], 8)
                multi_feature_screen.sort(key=lambda d: float(d.get("eta_squared") or 0.0), reverse=True)

    # Correlations (up to 20 predictors) with Holm & BH-FDR multiplicity correction
    predictors = [c for c in (corr_cols if corr_cols else num_cols) if c in col_idx and c != target_col][:20]
    correlations: List[Dict[str, Any]] = []
    if target_col and target_col in col_idx:
        ti = col_idx[target_col]
        p_raw_pear, p_raw_spear = [], []
        valid_idx_pear, valid_idx_spear = [], []
        for nc in predictors:
            ni = col_idx[nc]
            px, py = [], []
            for r in rows:
                vx, vy = _to_float(r[ni]), _to_float(r[ti])
                if vx is not None and vy is not None:
                    px.append(vx)
                    py.append(vy)
            res = _pearson_spearman_ols(px, py)
            res["x_col"] = nc
            res["y_col"] = target_col
            correlations.append(res)
            if res.get("pearson_p") is not None:
                valid_idx_pear.append(len(correlations) - 1)
                p_raw_pear.append(float(res["pearson_p"]))
            if res.get("spearman_p") is not None:
                valid_idx_spear.append(len(correlations) - 1)
                p_raw_spear.append(float(res["spearman_p"]))
        if len(p_raw_pear) >= 2:
            hp, bp = _adjust_pvalues(p_raw_pear)
            for k, ci in enumerate(valid_idx_pear):
                correlations[ci]["pearson_p_holm"] = round(hp[k], 8)
                correlations[ci]["pearson_p_bh_fdr"] = round(bp[k], 8)
        elif len(p_raw_pear) == 1:
            correlations[valid_idx_pear[0]]["pearson_p_holm"] = round(p_raw_pear[0], 8)
            correlations[valid_idx_pear[0]]["pearson_p_bh_fdr"] = round(p_raw_pear[0], 8)
        if len(p_raw_spear) >= 2:
            hs, bs = _adjust_pvalues(p_raw_spear)
            for k, ci in enumerate(valid_idx_spear):
                correlations[ci]["spearman_p_holm"] = round(hs[k], 8)
                correlations[ci]["spearman_p_bh_fdr"] = round(bs[k], 8)
        elif len(p_raw_spear) == 1:
            correlations[valid_idx_spear[0]]["spearman_p_holm"] = round(p_raw_spear[0], 8)
            correlations[valid_idx_spear[0]]["spearman_p_bh_fdr"] = round(p_raw_spear[0], 8)

    # Multivariable OLS + VIF when >= 2 continuous predictors available
    ols_res = _fit_multivariable_ols(rows, col_idx, target_col, predictors) if (target_col and len(predictors) >= 2) else None
    paired_res = _paired_analysis(rows, col_idx, paired_cols[0], paired_cols[1], seed=seed) if paired_cols else None
    cont_res = _contingency_analysis(rows, col_idx, contingency_cols[0], contingency_cols[1]) if contingency_cols else None

    return {
        "row_count": len(rows),
        "descriptives": descriptives,
        "group_comparison": group_tests,
        "multi_feature_group_comparisons": multi_feature_screen,
        "correlations": correlations,
        "multivariable_ols": ols_res,
        "paired_analysis": paired_res,
        "contingency_analysis": cont_res,
    }


def _build_chart_recommendations(primary: Dict[str, Any]) -> List[Dict[str, str]]:
    recs: List[Dict[str, str]] = []
    if primary.get("group_comparison"):
        recs.append({"design": primary["group_comparison"]["design"], "chart": "Box + Violin + Jitter with 95% CI Error Bars", "rationale": "Exposes skewness, bimodality, outliers, and overlap behind group means."})
    if primary.get("multivariable_ols") and primary["multivariable_ols"].get("r2") is not None:
        recs.append({"design": "continuous_regression", "chart": "Observed vs Predicted Scatter + Residual Q-Q Plot + Coefficient Forest Plot", "rationale": "Verifies linearity, heteroscedasticity, residual normality, and predictor CIs."})
    elif primary.get("correlations"):
        recs.append({"design": "continuous_association", "chart": "Scatter Plot with OLS Trend + 95% Confidence Band", "rationale": "Detects non-linearity, clusters, and influential points."})
    if primary.get("paired_analysis"):
        recs.append({"design": "paired", "chart": "Paired Slopegraph / Difference Histogram", "rationale": "Visualizes within-subject direction of change."})
    if primary.get("contingency_analysis"):
        recs.append({"design": "categorical_contingency", "chart": "Mosaic / 100% Stacked Bar Chart", "rationale": "Shows conditional proportions alongside cell counts."})
    if not recs:
        recs.append({"design": "descriptive", "chart": "Histogram / KDE + Boxplot", "rationale": "Summarizes distributional shape and extreme values."})
    return recs


def _semantic_contract_value(key: str, primary: Dict[str, Any], payload: Dict[str, Any], charts: List[Dict[str, str]]) -> Any:
    kl = key.lower()
    if "desc" in kl:
        return primary.get("descriptives")
    if "assum" in kl:
        return (primary.get("group_comparison") or {}).get("assumption_checks")
    if "effect" in kl:
        return (primary.get("group_comparison") or {}).get("effect_size_summary")
    if "ci" in kl or "interval" in kl:
        return {c: d.get("ci95_mean") for c, d in (primary.get("descriptives") or {}).items() if "ci95_mean" in d}
    if "corr" in kl:
        return primary.get("correlations")
    if "reg" in kl or "ols" in kl:
        return primary.get("multivariable_ols")
    if "pair" in kl:
        return primary.get("paired_analysis")
    if "conting" in kl or "chi" in kl:
        return primary.get("contingency_analysis")
    if "sens" in kl:
        return payload.get("deduplicated_sensitivity_analysis") or payload.get("outlier_trimmed_sensitivity_analysis")
    if "chart" in kl or "plot" in kl or "viz" in kl:
        return charts
    if "dup" in kl:
        return payload.get("exact_duplicate_rows")
    return primary


def _finite_clean(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _finite_clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_finite_clean(x) for x in obj]
    return obj


def run_analysis(
    profile_path: Path,
    out_dir: Path,
    table: Optional[str],
    group_col: Optional[str],
    target_col: Optional[str],
    target_cols_arg: str,
    corr_cols_arg: Optional[str],
    paired_cols_arg: Optional[str],
    contingency_cols_arg: Optional[str],
    alpha: float,
    seed: int,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    source_label, cols, rows, meta = _load_primary_dataset(profile, table)
    hints = profile.get("case_hints") or {}

    num_cols = meta.get("numeric_columns") or []
    cat_cols = meta.get("categorical_columns") or []
    g_col = group_col or hints.get("group_col") or (cat_cols[0] if cat_cols else None)
    t_col = target_col or hints.get("target_col") or hints.get("outcome_col") or (num_cols[-1] if num_cols else None)
    screen_cols = None
    if target_cols_arg and target_cols_arg.strip().upper() != "ALL":
        screen_cols = [x.strip() for x in target_cols_arg.split(",") if x.strip()]
    elif isinstance(hints.get("target_cols"), list):
        screen_cols = [str(x).strip() for x in hints["target_cols"] if str(x).strip()]

    corr_cols = [x.strip() for x in (corr_cols_arg or "").split(",") if x.strip()] or hints.get("corr_cols") or None
    paired_cols: Optional[Tuple[str, str]] = None
    if paired_cols_arg and "," in paired_cols_arg:
        p1, p2 = [x.strip() for x in paired_cols_arg.split(",", 1)]
        paired_cols = (p1, p2)
    elif isinstance(hints.get("paired_cols"), list) and len(hints["paired_cols"]) == 2:
        paired_cols = (str(hints["paired_cols"][0]), str(hints["paired_cols"][1]))

    cont_cols: Optional[Tuple[str, str]] = None
    if contingency_cols_arg and "," in contingency_cols_arg:
        c1, c2 = [x.strip() for x in contingency_cols_arg.split(",", 1)]
        cont_cols = (c1, c2)
    elif isinstance(hints.get("contingency_cols"), list) and len(hints["contingency_cols"]) == 2:
        cont_cols = (str(hints["contingency_cols"][0]), str(hints["contingency_cols"][1]))
    elif len(cat_cols) >= 2:
        cont_cols = (cat_cols[0], cat_cols[1])

    primary = _analyze_subset(cols, rows, g_col, t_col, num_cols, corr_cols, paired_cols, cont_cols, seed=seed, screen_cols=screen_cols)
    uniq_rows, exact_dups = _deduplicate_exact(rows)
    dedup_sens = _analyze_subset(cols, uniq_rows, g_col, t_col, num_cols, corr_cols, paired_cols, cont_cols, seed=seed, screen_cols=screen_cols) if exact_dups > 0 else None

    trimmed_rows, n_out_trimmed = _trim_target_outliers(cols, rows, t_col)
    outlier_sens = _analyze_subset(cols, trimmed_rows, g_col, t_col, num_cols, corr_cols, paired_cols, cont_cols, seed=seed, screen_cols=screen_cols) if n_out_trimmed > 0 else None

    charts = _build_chart_recommendations(primary)
    uncertainty: List[str] = [
        "95% confidence intervals quantify parameter-estimation uncertainty (not the range containing 95% of individual observations).",
        "Observational/snapshot associations do not prove causal mechanisms without randomized experimental intervention.",
    ]
    if exact_dups > 0:
        uncertainty.append(f"Dataset contains {exact_dups} exact duplicate rows; full-sample (n={len(rows)}) and deduplicated (n={len(uniq_rows)}) sensitivity analyses are reported side by side.")
    if n_out_trimmed > 0:
        uncertainty.append(f"Target variable '{t_col}' has {n_out_trimmed} IQR outlier(s); outlier-trimmed sensitivity analysis is reported alongside the intact primary sample.")
    if not _has_scipy():
        uncertainty.append("scipy not installed in this runtime; pure-stdlib Jarque-Bera / Brown-Forsythe / Welch ANOVA / Cornish-Fisher / rank-sum / log-gamma Fisher approximations were used.")

    payload = {
        "case_id": profile.get("case_id", ""),
        "source_label": source_label,
        "source_metadata": meta,
        "backend": "scipy.stats" if _has_scipy() else "python_stdlib_stats",
        "python_version": sys.version.split()[0],
        "alpha": alpha,
        "random_seed": seed,
        "exact_duplicate_rows": exact_dups,
        "outlier_rows_in_target": n_out_trimmed,
        "primary_analysis": primary,
        "deduplicated_sensitivity_analysis": dedup_sens,
        "outlier_trimmed_sensitivity_analysis": outlier_sens,
        "chart_recommendations": charts,
        "uncertainty": uncertainty,
    }
    (out_dir / "statistical_results.json").write_text(json.dumps(_finite_clean(payload), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    if meta.get("table_name"):
        sql_lines = [
            f"-- Read-only SQL audit log for {source_label}",
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;",
            f'PRAGMA table_info("{meta["table_name"]}");',
            f'SELECT COUNT(*) AS row_count FROM "{meta["table_name"]}";',
            f'SELECT * FROM "{meta["table_name"]}";',
        ]
        (out_dir / "sql_audit_log.sql").write_text("\n".join(sql_lines) + "\n", encoding="utf-8")
    repro_sh = (
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        f"python3 /skills/weekly-skill/scripts/run_statistical_analysis.py --profile {profile_path.resolve()} --out-dir {out_dir.resolve()} --alpha {alpha} --seed {seed}"
        + (f" --table {table}" if table else "")
        + (f" --group-col {g_col}" if g_col else "")
        + (f" --target-col {t_col}" if t_col else "")
        + "\n"
    )
    (out_dir / "reproduce.sh").write_text(repro_sh, encoding="utf-8")

    # Build report
    lines = [
        f"# Statistical Analysis & Scientific Interpretation (`{profile.get('case_id', '')}`)",
        "",
        "## 1. Provenance, Sample Structure & Duplicate Audit",
        f"- Source: `{source_label}` (SHA-256: `{meta.get('sha256', '')}`)",
        f"- Total rows: `{len(rows)}` | Exact duplicates: `{exact_dups}` | Unique rows: `{len(uniq_rows)}` | Target IQR outliers: `{n_out_trimmed}`",
        f"- Engine: `{payload['backend']}` | Python `{payload['python_version']}` | alpha=`{alpha}` | Seed: `{seed}`",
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
            lines.append(f"- Welch t-test: `t={w['t_stat']}`, `df={w['df']}`, `p={w['p_value']:.4g}`, diff=`{w['mean_diff']}` (95% CI `{w['ci95_diff_analytic']}`), Hedges' g=`{w['hedges_g']}`")
            lines.append(f"- Mann-Whitney U: `U={u['u_stat']}`, `p={u['p_value']:.4g}`, Cliff's delta=`{u['cliffs_delta']}`")
        else:
            an, wa, kw = gc["oneway_anova"], gc["welch_oneway_anova"], gc["kruskal_wallis"]
            lines.append(f"- Classical One-Way ANOVA: `F({an['df1']}, {an['df2']})={an['f_stat']}`, `p={an['p_value']:.4g}`, `eta^2={an['eta_squared']}`, `omega^2={an['omega_squared']}`")
            lines.append(f"- Welch One-Way ANOVA: `F({wa.get('df1')}, {wa.get('df2')})={wa.get('f_stat')}`, `p={wa.get('p_value')}`")
            lines.append(f"- Kruskal-Wallis H: `H(df={kw['df']})={kw['h_stat']}`, `p={kw['p_value']:.4g}`, `epsilon^2={kw['epsilon_squared']}`")
            lines.append("\n### Pairwise Post-Hoc Comparisons (Holm-Bonferroni & BH-FDR Adjusted)")
            lines.append("| Pair | Mean Diff | Analytic 95% CI | Hedges' g | Welch p (Holm) | MWU p (BH-FDR) |")
            lines.append("|---|---:|---|---:|---:|---:|")
            for pr in gc.get("post_hoc_pairwise") or []:
                lines.append(f"| {pr['pair']} | {pr['mean_diff']:.4f} | [{pr['ci95_diff_analytic'][0]:.4f}, {pr['ci95_diff_analytic'][1]:.4f}] | {pr['hedges_g']} | {pr['welch_p_holm']:.4g} | {pr['mwu_p_bh_fdr']:.4g} |")
        if primary.get("multi_feature_group_comparisons"):
            lines.extend(["\n### Multi-Feature Omnibus Screening (Holm & BH-FDR Adjusted)", "| Feature | Recommended Test | p (raw) | p (Holm) | p (BH-FDR) | eta^2 | omega^2 |", "|---|---|---:|---:|---:|---:|---:|"])
            for mf in primary["multi_feature_group_comparisons"]:
                lines.append(f"| `{mf['feature']}` | `{mf['recommended_test']}` | {mf['primary_p']:.4g} | {mf.get('p_holm', mf['primary_p']):.4g} | {mf.get('p_bh_fdr', mf['primary_p']):.4g} | {mf['eta_squared']} | {mf['omega_squared']} |")

    if primary.get("correlations"):
        lines.extend(["", "## 4. Continuous Associations (Pearson, Spearman & BH-FDR)", "| X | Y | n | Pearson r (95% CI) | p (BH-FDR) | Spearman rho | OLS R^2 |", "|---|---|---:|---|---:|---:|---:|"])
        for c in primary["correlations"]:
            if c.get("pearson_r") is not None:
                lines.append(f"| `{c['x_col']}` | `{c['y_col']}` | {c['n']} | {c['pearson_r']:.4f} [{c['pearson_ci95'][0]:.4f}, {c['pearson_ci95'][1]:.4f}] | {c.get('pearson_p_bh_fdr', c['pearson_p']):.4g} | {c['spearman_rho']:.4f} | {c['ols_r2']:.4f} |")

    ols = primary.get("multivariable_ols")
    if ols and ols.get("coefficients"):
        rd = ols.get("residual_diagnostics") or {}
        bp = rd.get("breusch_pagan") or {}
        lines.extend([
            "",
            f"## 5. Multivariable OLS Regression (`{ols['target']}`)",
            f"- `n={ols['n']}`, `R^2={ols['r2']}`, `adj_R^2={ols['adj_r2']}`, `RMSE={ols['rmse']}`, `F({ols['df1']}, {ols['df2']})={ols['f_stat']}`, `p_model={ols['p_model']:.4g}`",
            f"- Residual Diagnostics: normality_plausible=`{(rd.get('normality') or {}).get('normal_plausible')}`, Breusch-Pagan `LM={bp.get('lm_stat')}` (`p={bp.get('p_value')}`, hetero=`{bp.get('heteroscedasticity_detected')}`), max Cook's D=`{rd.get('max_cooks_d')}`, high_influence=`{rd.get('high_influence_count')}`, high_leverage=`{rd.get('high_leverage_count')}`",
            "| Predictor | beta | std_beta | SE | SE_HC3 | t | p (BH-FDR) | p (HC3) | 95% CI | VIF |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|",
        ])
        for cf in ols["coefficients"]:
            lines.append(f"| `{cf['predictor']}` | {cf['beta']} | {cf['std_beta']} | {cf['se']} | {cf.get('se_hc3', 'N/A')} | {cf['t_stat']} | {cf['p_bh_fdr']:.4g} | {cf.get('p_hc3', 1.0):.4g} | [{cf['ci95'][0]}, {cf['ci95'][1]}] | {cf['vif']} |")

    if primary.get("paired_analysis") and primary["paired_analysis"].get("paired_t_test"):
        pa = primary["paired_analysis"]
        lines.extend([
            "",
            f"## 6. Paired Analysis (`{pa['post_col']} - {pa['pre_col']}`)",
            f"- `n={pa['n']}`, mean_diff=`{pa['mean_diff']}`, recommended=`{pa['recommended_primary_test']}`, Cohen's dz=`{pa['paired_t_test']['cohens_dz']}`, paired t p=`{pa['paired_t_test']['p_value']:.4g}`, Wilcoxon p=`{pa['wilcoxon_signed_rank']['p_value']:.4g}`, rank-biserial r=`{pa['wilcoxon_signed_rank']['rank_biserial_r']}`",
        ])

    if primary.get("contingency_analysis"):
        ca = primary["contingency_analysis"]
        lines.extend([
            "",
            f"## 7. Contingency Table Association (`{ca['col1']} × {ca['col2']}`)",
            f"- `n={ca['n']}`, shape=`{ca['shape']}`, chi2=`{ca['chi2']}` (df=`{ca['df']}`, p=`{ca['p_chi2']:.4g}`), Cramér's V=`{ca['cramers_v']}`"
            + (f", Fisher exact p=`{ca['fisher_exact_p']:.4g}`, OR=`{ca['odds_ratio']}` (95% CI `{ca['odds_ratio_ci95']}`)" if "fisher_exact_p" in ca else ""),
        ])

    # Side-by-side Sensitivity Comparison Table
    lines.extend(["", "## 8. Sensitivity Analysis Comparison", "| Subset | n | Target Mean | Target Median | Primary p | Key Effect | Stability |", "|---|---:|---:|---:|---:|---:|---|"])

    def _sens_row(label: str, sub: Dict[str, Any], ref_p: Optional[float]) -> str:
        td = (sub.get("descriptives") or {}).get(t_col or "") or {}
        sgc = sub.get("group_comparison") or {}
        sp = sgc.get("primary_p")
        if sp is None and sub.get("multivariable_ols"):
            sp = sub["multivariable_ols"].get("p_model")
        seff = (sgc.get("effect_size_summary") or {}).get("eta_squared") or (sgc.get("effect_size_summary") or {}).get("hedges_g") or ((sub.get("multivariable_ols") or {}).get("r2"))
        stab = "REFERENCE" if ref_p is None else ("ROBUST" if (sp is not None and ((sp < alpha) == (ref_p < alpha))) else "SENSITIVE")
        return f"| {label} | {sub.get('row_count', 0)} | {td.get('mean', 'N/A')} | {td.get('median', 'N/A')} | {f'{sp:.4g}' if sp is not None else 'N/A'} | {seff if seff is not None else 'N/A'} | {stab} |"

    ref_p = gc.get("primary_p") if gc else ((primary.get("multivariable_ols") or {}).get("p_model"))
    lines.append(_sens_row("Full Sample", primary, None))
    if dedup_sens is not None:
        lines.append(_sens_row("Deduplicated", dedup_sens, ref_p))
    if outlier_sens is not None:
        lines.append(_sens_row("Outlier-Trimmed", outlier_sens, ref_p))

    lines.extend(["", "## 9. Chart Recommendations"])
    for ch in charts:
        lines.append(f"- **{ch['chart']}** (`{ch['design']}`): {ch['rationale']}")

    lines.extend([
        "",
        "## 10. Statistical vs Practical Significance & Uncertainty",
        "- **Statistical vs Practical Significance**: Interpret p-values strictly alongside effect-size magnitudes (`Hedges' g`, `eta^2`, `omega^2`, `r`, `R^2`, `Cramér's V`) and 95% CI widths. In large samples, small p-values may reflect negligible practical differences; in small samples, non-significant p-values reflect low power rather than equivalence.",
        "- **Uncertainty & Limits**: " + " ".join(uncertainty),
    ])
    (out_dir / "statistical_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Merge-safe result.json update: preserve custom agent keys
    res_path = out_dir / "result.json"
    result_obj: Dict[str, Any] = {}
    if res_path.is_file():
        try:
            loaded = json.loads(res_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                result_obj = loaded
        except Exception:
            result_obj = {}
    defaults: Dict[str, Any] = {
        "case_id": profile.get("case_id", ""),
        "status": "success",
        "statistical_results_path": "statistical_results.json",
        "statistical_report_path": "statistical_report.md",
        "source_label": source_label,
        "exact_duplicate_rows": exact_dups,
        "primary_analysis": primary,
        "deduplicated_sensitivity_analysis": dedup_sens,
        "outlier_trimmed_sensitivity_analysis": outlier_sens,
        "chart_recommendations": charts,
        "sources": [{"file": meta.get("source_file"), "sha256": meta.get("sha256"), "table": meta.get("table_name")}],
        "uncertainty": uncertainty,
        "change_records": [f"Analyzed {source_label} ({len(rows)} rows, {exact_dups} exact dups, {n_out_trimmed} target IQR outliers) using {payload['backend']} (seed={seed})."],
    }
    for k, v in defaults.items():
        if k not in result_obj or result_obj[k] is None or result_obj[k] == "":
            result_obj[k] = v
    for ck in profile.get("output_contract_keys") or []:
        if ck not in result_obj:
            result_obj[ck] = _semantic_contract_value(ck, primary, payload, charts)
    res_path.write_text(json.dumps(_finite_clean(result_obj), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run assumption-checked statistical analysis & sensitivity checks (v5).")
    parser.add_argument("--profile", default="/app/work/stats/stats_profile.json")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--table", default=None)
    parser.add_argument("--group-col", default=None)
    parser.add_argument("--target-col", default=None)
    parser.add_argument("--target-cols", default="ALL", help="ALL or comma-separated feature list for screening")
    parser.add_argument("--corr-cols", default=None, help="Comma-separated predictor columns for correlation & OLS")
    parser.add_argument("--paired-cols", default=None, help="Paired pre,post columns")
    parser.add_argument("--contingency-cols", default=None, help="Categorical col1,col2 for chi-square/Fisher")
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    res = run_analysis(
        Path(args.profile),
        Path(args.out_dir),
        args.table,
        args.group_col,
        args.target_col,
        args.target_cols,
        args.corr_cols,
        args.paired_cols,
        args.contingency_cols,
        args.alpha,
        args.seed,
    )
    print(json.dumps({
        "case_id": res["case_id"],
        "source_label": res["source_label"],
        "backend": res["backend"],
        "exact_duplicate_rows": res["exact_duplicate_rows"],
        "outlier_rows_in_target": res["outlier_rows_in_target"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
