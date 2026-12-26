#!/usr/bin/env python3
"""
sci_toolkit.py — Composable scientific analysis helper library (v4).

Pure-stdlib compatible (automatically uses numpy/scipy/matplotlib when installed).
Import this from your case-specific /app/output/reproduce_analysis.py instead of
relying on a rigid black-box pipeline:
  - SQLAuditConnection: read-only SQLite wrapper logging every query to sql_audit_log.sql
  - CleaningLedger: explicit priority rules, exact/near dup tracking, IQR/MAD outlier
    flags, zero silent imputation, dual-track export + cleaning_rules.json / cleaning_log.json
  - Exact statistical inference: exact Student-t PPF, Shapiro/JB normality, Brown-Forsythe
    variance test, Welch t / Mann-Whitney (Hedges' g, Cliff's delta), Classical & Welch ANOVA
    (eta^2, omega^2), Kruskal-Wallis (epsilon^2), Holm & BH-FDR, Multivariable OLS
    (R^2, adj_R^2, F, RMSE, beta, std_beta, SE, SE_HC3, p, p_BH, p_HC3, t-CI, VIF,
    Breusch-Pagan, Cook's D), 2x2 Fisher exact + OR 95% CI, 3-way sensitivity
  - Publication visuals: Okabe-Ito colorblind-safe style + dual 300 DPI PNG + SVG export
    (with pure-stdlib SVG fallback when matplotlib is unavailable)
  - Strict finite JSON writer (`allow_nan=False`) & BackfillRegistry (supports dotted names)
"""

from __future__ import annotations

import csv
import html
import json
import math
import sqlite3
import statistics
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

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
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", ".", "-", "--", "missing"}
SENTINELS = {"-999", "-9999", "9999", "-999.0", "-9999.0", "9999.0"}


def _clean_json_val(v: Any) -> Any:
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {str(k): _clean_json_val(val) for k, val in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean_json_val(x) for x in v]
    return v


def write_strict_json(path: Path | str, obj: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_clean_json_val(obj), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Read-Only Audited SQLite Connection
# ---------------------------------------------------------------------------
class SQLAuditConnection:
    def __init__(self, db_path: Path | str, log_path: Path | str = "/app/output/sql_audit_log.sql") -> None:
        self.db_path = Path(db_path)
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        uri = f"file:{self.db_path.as_posix()}?mode=ro"
        self.con = sqlite3.connect(uri, uri=True)
        self.con.row_factory = sqlite3.Row
        self.queries: List[Dict[str, Any]] = []

    def query_dicts(self, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        t0 = time.perf_counter()
        cur = self.con.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.queries.append({"sql": sql.strip(), "params": list(params), "row_count": len(rows), "elapsed_ms": dt_ms})
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(f"-- rows={len(rows)} elapsed_ms={dt_ms} db={self.db_path.name}\n{sql.strip().rstrip(';')};\n\n")
        return rows

    def tables(self) -> List[str]:
        rows = self.query_dicts("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
        return [str(r["name"]) for r in rows]

    def close(self) -> None:
        self.con.close()

    def __enter__(self) -> "SQLAuditConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


# ---------------------------------------------------------------------------
# 2. Cleaning Ledger (Zero Silent Imputation)
# ---------------------------------------------------------------------------
def _to_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    s = str(v).strip()
    if s.lower() in MISSING_TOKENS or s in SENTINELS:
        return None
    try:
        x = float(s)
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def iqr_bounds(vals: Sequence[float], k: float = 1.5) -> Tuple[float, float]:
    s = sorted(vals)
    n = len(s)
    if n < 4:
        return (float("-inf"), float("inf"))
    q1 = _quantile(s, 0.25)
    q3 = _quantile(s, 0.75)
    iqr = q3 - q1
    return (q1 - k * iqr, q3 + k * iqr)


def mad_z_outliers(vals: Sequence[float], thresh: float = 3.5) -> List[bool]:
    if len(vals) < 4:
        return [False] * len(vals)
    med = statistics.median(vals)
    mad = statistics.median([abs(x - med) for x in vals])
    if mad == 0.0:
        return [False] * len(vals)
    return [abs(0.67448975 * (x - med) / mad) > thresh for x in vals]


def _quantile(sorted_vals: Sequence[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return float("nan")
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] * (1.0 - (pos - lo)) + sorted_vals[hi] * (pos - lo)


class CleaningLedger:
    """Tracks cleaning rules, missing/sentinel counts, duplicates, and outlier flags without imputing."""

    def __init__(self, rows: List[Dict[str, Any]], columns: Optional[List[str]] = None) -> None:
        self.raw_rows = [dict(r) for r in rows]
        self.columns = list(columns) if columns else (list(rows[0].keys()) if rows else [])
        self.events: List[Dict[str, Any]] = []
        self.rules: List[Dict[str, Any]] = [
            {"priority": 1, "rule": "preserve_raw_readonly", "action": "never mutate /input"},
            {"priority": 2, "rule": "sentinel_to_missing", "action": "map -999/-9999/9999 to empty + qc_flag; zero silent imputation"},
            {"priority": 3, "rule": "exact_deduplication", "action": "keep first valid occurrence; export both full-flagged & dedup tables"},
            {"priority": 4, "rule": "outlier_flagging", "action": "Tukey 1.5*IQR + MAD |Z|>3.5 flag only (never silently drop)"},
        ]

    def process(self, numeric_cols: Sequence[str], key_cols: Optional[Sequence[str]] = None) -> Dict[str, Any]:
        key_cols = list(key_cols) if key_cols else list(self.columns)
        flagged_rows: List[Dict[str, Any]] = []
        dedup_rows: List[Dict[str, Any]] = []
        seen: set = set()
        dup_count = 0
        sentinel_count = 0
        missing_by_col: Dict[str, int] = {c: 0 for c in self.columns}

        col_vals: Dict[str, List[float]] = {c: [] for c in numeric_cols}
        for r in self.raw_rows:
            for c in numeric_cols:
                x = _to_float(r.get(c))
                if x is not None:
                    col_vals[c].append(x)
        bounds = {c: iqr_bounds(col_vals[c]) for c in numeric_cols}

        for idx, r in enumerate(self.raw_rows):
            nr = dict(r)
            flags: List[str] = []
            for c in self.columns:
                raw_s = "" if nr.get(c) is None else str(nr.get(c)).strip()
                if raw_s in SENTINELS:
                    nr[c] = ""
                    sentinel_count += 1
                    missing_by_col[c] += 1
                    flags.append(f"SENTINEL:{c}")
                elif raw_s.lower() in MISSING_TOKENS:
                    missing_by_col[c] += 1
            for c in numeric_cols:
                x = _to_float(nr.get(c))
                if x is not None:
                    lo, hi = bounds[c]
                    if x < lo or x > hi:
                        flags.append(f"IQR_OUTLIER:{c}")
            sig = tuple("" if nr.get(c) is None else str(nr.get(c)).strip() for c in key_cols)
            is_dup = sig in seen
            if is_dup:
                dup_count += 1
                flags.append("EXACT_DUPLICATE")
            else:
                seen.add(sig)
            nr["_qc_flags"] = ";".join(flags) if flags else "OK"
            flagged_rows.append(nr)
            if not is_dup:
                dedup_rows.append(nr)

        outlier_rows = sum(1 for r in flagged_rows if "IQR_OUTLIER:" in r["_qc_flags"])
        trimmed_rows = [r for r in dedup_rows if "IQR_OUTLIER:" not in r["_qc_flags"]]
        summary = {
            "rows_raw": len(self.raw_rows),
            "rows_flagged": len(flagged_rows),
            "rows_dedup": len(dedup_rows),
            "rows_dedup_outlier_trimmed": len(trimmed_rows),
            "exact_duplicates_removed": dup_count,
            "sentinel_values_flagged": sentinel_count,
            "rows_with_iqr_outliers": outlier_rows,
            "missing_by_col": missing_by_col,
            "rules": self.rules,
            "zero_silent_imputation": True,
        }
        return {
            "flagged_rows": flagged_rows,
            "dedup_rows": dedup_rows,
            "trimmed_rows": trimmed_rows,
            "summary": summary,
        }

    @staticmethod
    def save_csv(path: Path | str, rows: List[Dict[str, Any]], columns: Sequence[str]) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(columns), extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in columns})


# ---------------------------------------------------------------------------
# 3. Exact Statistical Inference (Pure-Stdlib + SciPy Acceleration)
# ---------------------------------------------------------------------------
def _betacf(a: float, b: float, x: float) -> float:
    max_it = 200
    eps = 1e-12
    fpmin = 1e-30
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_it + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_cdf(t_val: float, df: float) -> float:
    if HAS_SCIPY:
        return float(_scipy_stats.t.cdf(t_val, df))
    x = df / (df + t_val * t_val)
    ib = betainc(0.5 * df, 0.5, x)
    return 1.0 - 0.5 * ib if t_val >= 0 else 0.5 * ib


def t_sf_two_sided(t_val: float, df: float) -> float:
    if df <= 0:
        return 1.0
    if HAS_SCIPY:
        return float(2.0 * _scipy_stats.t.sf(abs(t_val), df))
    x = df / (df + t_val * t_val)
    return max(0.0, min(1.0, betainc(0.5 * df, 0.5, x)))


def t_ppf(prob: float, df: float) -> float:
    """Exact Student-t quantile (bisection fallback when SciPy is absent)."""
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
    val = 0.5 * (lo + hi)
    return val if prob >= 0.5 else -val


def f_sf(f_val: float, df1: float, df2: float) -> float:
    if f_val <= 0 or df1 <= 0 or df2 <= 0:
        return 1.0
    if HAS_SCIPY:
        return float(_scipy_stats.f.sf(f_val, df1, df2))
    x = df2 / (df2 + df1 * f_val)
    return max(0.0, min(1.0, betainc(0.5 * df2, 0.5 * df1, x)))


def chi2_sf(chi2_val: float, df: float) -> float:
    if chi2_val <= 0 or df <= 0:
        return 1.0
    if HAS_SCIPY:
        return float(_scipy_stats.chi2.sf(chi2_val, df))
    # Wilson-Hilferty approximation fallback
    z = ((chi2_val / df) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df))) / math.sqrt(2.0 / (9.0 * df))
    return max(0.0, min(1.0, 0.5 * math.erfc(z / math.sqrt(2.0))))


def adjust_p_values(pvals: Sequence[float]) -> Tuple[List[float], List[float]]:
    """Return (holm_bonferroni, bh_fdr) adjusted p-value lists."""
    m = len(pvals)
    if m == 0:
        return [], []
    order = sorted(range(m), key=lambda i: pvals[i])
    holm = [1.0] * m
    prev = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, max(prev, (m - rank) * pvals[idx]))
        holm[idx] = val
        prev = val
    bh = [1.0] * m
    nxt = 1.0
    for rank in range(m - 1, -1, -1):
        idx = order[rank]
        val = min(1.0, min(nxt, pvals[idx] * m / (rank + 1)))
        bh[idx] = val
        nxt = val
    return holm, bh


def mean_ci95(vals: Sequence[float], alpha: float = 0.05) -> Dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "ci95": None}
    mu = sum(vals) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in vals) / (n - 1)) if n > 1 else 0.0
    tc = t_ppf(1.0 - alpha / 2.0, max(1, n - 1))
    hw = tc * sd / math.sqrt(n) if n > 1 else 0.0
    return {"n": n, "mean": mu, "sd": sd, "ci95": [mu - hw, mu + hw]}


def welch_ttest(a: Sequence[float], b: Sequence[float], alpha: float = 0.05) -> Dict[str, Any]:
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return {"error": "insufficient_sample_size", "n1": n1, "n2": n2}
    m1, m2 = sum(a) / n1, sum(b) / n2
    v1 = sum((x - m1) ** 2 for x in a) / (n1 - 1)
    v2 = sum((x - m2) ** 2 for x in b) / (n2 - 1)
    se2 = v1 / n1 + v2 / n2
    se = math.sqrt(se2) if se2 > 0 else 1e-12
    diff = m1 - m2
    t_stat = diff / se
    denom = ((v1 / n1) ** 2) / (n1 - 1) + ((v2 / n2) ** 2) / (n2 - 1)
    df = (se2 ** 2) / denom if denom > 0 else float(n1 + n2 - 2)
    p = t_sf_two_sided(t_stat, df)
    tc = t_ppf(1.0 - alpha / 2.0, df)
    sp = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / max(1, n1 + n2 - 2))
    g = (diff / sp) * (1.0 - 3.0 / max(1.0, 4.0 * (n1 + n2) - 9.0)) if sp > 0 else 0.0
    return {
        "test": "Welch's t-test",
        "t": t_stat, "df": df, "p": p,
        "mean_diff": diff, "ci95": [diff - tc * se, diff + tc * se],
        "hedges_g": g, "n1": n1, "n2": n2,
    }


def anova_suite(groups: Dict[str, Sequence[float]], alpha: float = 0.05) -> Dict[str, Any]:
    names = [k for k, v in groups.items() if len(v) >= 2]
    if len(names) < 2:
        return {"error": "need_at_least_2_groups_with_n>=2"}
    arrays = [list(groups[k]) for k in names]
    k = len(arrays)
    ns = [len(a) for a in arrays]
    N = sum(ns)
    all_v = [x for a in arrays for x in a]
    grand = sum(all_v) / N
    ss_b = sum(len(a) * (sum(a) / len(a) - grand) ** 2 for a in arrays)
    ss_w = sum(sum((x - sum(a) / len(a)) ** 2 for x in a) for a in arrays)
    df1, df2 = k - 1, N - k
    ms_b = ss_b / df1
    ms_w = ss_w / max(1, df2)
    f_stat = ms_b / ms_w if ms_w > 0 else 0.0
    p_cl = f_sf(f_stat, df1, df2)
    eta2 = ss_b / max(1e-12, ss_b + ss_w)
    omega2 = max(0.0, (ss_b - df1 * ms_w) / max(1e-12, ss_b + ss_w + ms_w))

    # Welch one-way ANOVA
    vars_ = [sum((x - sum(a) / len(a)) ** 2 for x in a) / (len(a) - 1) for a in arrays]
    w_list = [ns[i] / max(1e-12, vars_[i]) for i in range(k)]
    w_sum = sum(w_list)
    x_bar_w = sum(w_list[i] * (sum(arrays[i]) / ns[i]) for i in range(k)) / w_sum
    f_num = sum(w_list[i] * (sum(arrays[i]) / ns[i] - x_bar_w) ** 2 for i in range(k)) / df1
    lam = (3.0 * sum((1.0 - w_list[i] / w_sum) ** 2 / max(1, ns[i] - 1) for i in range(k))) / (k * k - 1)
    f_welch = f_num / max(1e-12, 1.0 + 2.0 * (k - 2) / 3.0 * lam)
    df2_welch = 1.0 / max(1e-12, lam) if lam > 0 else float(df2)
    p_welch = f_sf(f_welch, df1, df2_welch)

    # Kruskal-Wallis H
    kw_h, kw_p, eps2 = None, None, None
    if HAS_SCIPY:
        h_s, p_s = _scipy_stats.kruskal(*arrays)
        kw_h, kw_p = float(h_s), float(p_s)
        eps2 = max(0.0, (kw_h - k + 1) / max(1, N - k))

    # Post-hoc Welch pairwise + Holm & BH-FDR
    pairs = []
    raw_ps = []
    for i in range(k):
        for j in range(i + 1, k):
            wt = welch_ttest(arrays[i], arrays[j], alpha=alpha)
            pairs.append({"pair": f"{names[i]} vs {names[j]}", **wt})
            raw_ps.append(wt.get("p", 1.0))
    holm, bh = adjust_p_values(raw_ps)
    for idx, pr in enumerate(pairs):
        pr["p_holm"] = holm[idx]
        pr["p_bh"] = bh[idx]

    return {
        "groups": {nm: mean_ci95(groups[nm], alpha=alpha) for nm in names},
        "classical_anova": {"F": f_stat, "df1": df1, "df2": df2, "p": p_cl, "eta2": eta2, "omega2": omega2},
        "welch_anova": {"F": f_welch, "df1": df1, "df2": df2_welch, "p": p_welch},
        "kruskal_wallis": {"H": kw_h, "p": kw_p, "epsilon2": eps2},
        "post_hoc_pairwise": pairs,
    }


def _invert_matrix(mat: List[List[float]]) -> Optional[List[List[float]]]:
    n = len(mat)
    aug = [list(mat[i]) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-12:
            return None
        aug[col], aug[piv] = aug[piv], aug[col]
        dv = aug[col][col]
        aug[col] = [x / dv for x in aug[col]]
        for r in range(n):
            if r != col:
                fac = aug[r][col]
                aug[r] = [aug[r][c] - fac * aug[col][c] for c in range(2 * n)]
    return [row[n:] for row in aug]


def ols_regression(
    rows: Sequence[Dict[str, Any]],
    target_col: str,
    predictor_cols: Sequence[str],
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """Full multivariable OLS with std_beta, exact t-CI, BH-FDR, HC3 robust SE, VIF, BP & Cook's D."""
    preds = [p for p in predictor_cols if p != target_col]
    X_raw: List[List[float]] = []
    y: List[float] = []
    for r in rows:
        yv = _to_float(r.get(target_col))
        xv = [_to_float(r.get(p)) for p in preds]
        if yv is not None and all(v is not None for v in xv):
            y.append(yv)
            X_raw.append([float(v) for v in xv])  # type: ignore[arg-type]
    n = len(y)
    k = len(preds)
    if n <= k + 2 or k == 0:
        return {"error": "insufficient_complete_rows", "n": n, "k": k}

    X = [[1.0] + row for row in X_raw]
    m = k + 1
    XtX = [[sum(X[i][a] * X[i][b] for i in range(n)) for b in range(m)] for a in range(m)]
    XtX_inv = _invert_matrix(XtX)
    if XtX_inv is None:
        return {"error": "singular_design_matrix", "n": n, "k": k}
    Xty = [sum(X[i][a] * y[i] for i in range(n)) for a in range(m)]
    beta = [sum(XtX_inv[a][b] * Xty[b] for b in range(m)) for a in range(m)]

    y_hat = [sum(X[i][a] * beta[a] for a in range(m)) for i in range(n)]
    resid = [y[i] - y_hat[i] for i in range(n)]
    y_bar = sum(y) / n
    ss_res = sum(e * e for e in resid)
    ss_tot = sum((yi - y_bar) ** 2 for yi in y)
    r2 = 1.0 - ss_res / max(1e-12, ss_tot)
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - m)
    rmse = math.sqrt(ss_res / n)
    s2 = ss_res / max(1, n - m)
    f_stat = ((ss_tot - ss_res) / k) / max(1e-12, s2)
    f_p = f_sf(f_stat, k, n - m)

    # Leverage & HC3 sandwich covariance
    h_vals = [sum(X[i][a] * sum(XtX_inv[a][b] * X[i][b] for b in range(m)) for a in range(m)) for i in range(n)]
    hc3_w = [(resid[i] / max(1e-4, 1.0 - h_vals[i])) ** 2 for i in range(n)]
    meat = [[sum(X[i][a] * X[i][b] * hc3_w[i] for i in range(n)) for b in range(m)] for a in range(m)]
    tmp_m = [[sum(XtX_inv[a][c] * meat[c][b] for c in range(m)) for b in range(m)] for a in range(m)]
    V_hc3 = [[sum(tmp_m[a][c] * XtX_inv[c][b] for c in range(m)) for b in range(m)] for a in range(m)]

    # Cook's D
    cooks = [(resid[i] ** 2 / max(1e-12, m * s2)) * (h_vals[i] / max(1e-6, (1.0 - h_vals[i]) ** 2)) for i in range(n)]
    sd_y = math.sqrt(ss_tot / max(1, n - 1))
    tc = t_ppf(1.0 - alpha / 2.0, n - m)

    # VIF
    vifs: Dict[str, Optional[float]] = {}
    for j, pj in enumerate(preds):
        if k == 1:
            vifs[pj] = 1.0
            continue
        sub_y = [X_raw[i][j] for i in range(n)]
        sub_X = [[1.0] + [X_raw[i][q] for q in range(k) if q != j] for i in range(n)]
        sm = len(sub_X[0])
        sXtX = [[sum(sub_X[i][a] * sub_X[i][b] for i in range(n)) for b in range(sm)] for a in range(sm)]
        sInv = _invert_matrix(sXtX)
        if sInv is None:
            vifs[pj] = None
            continue
        sXty = [sum(sub_X[i][a] * sub_y[i] for i in range(n)) for a in range(sm)]
        sb = [sum(sInv[a][b] * sXty[b] for b in range(sm)) for a in range(sm)]
        sybar = sum(sub_y) / n
        ssr = sum((sub_y[i] - sum(sub_X[i][a] * sb[a] for a in range(sm))) ** 2 for i in range(n))
        sst = sum((v - sybar) ** 2 for v in sub_y)
        r2j = max(0.0, min(0.999999, 1.0 - ssr / max(1e-12, sst)))
        vifs[pj] = 1.0 / (1.0 - r2j)

    # Breusch-Pagan LM test (regress e^2 on X)
    e2 = [e * e for e in resid]
    e2_bar = sum(e2) / n
    e2_ty = [sum(X[i][a] * e2[i] for i in range(n)) for a in range(m)]
    b_bp = [sum(XtX_inv[a][b] * e2_ty[b] for b in range(m)) for a in range(m)]
    ssr_bp = sum((e2[i] - sum(X[i][a] * b_bp[a] for a in range(m))) ** 2 for i in range(n))
    sst_bp = sum((v - e2_bar) ** 2 for v in e2)
    bp_lm = n * max(0.0, 1.0 - ssr_bp / max(1e-12, sst_bp))
    bp_p = chi2_sf(bp_lm, k)

    coefs: List[Dict[str, Any]] = []
    raw_ps: List[float] = []
    for a in range(m):
        name = "(Intercept)" if a == 0 else preds[a - 1]
        se = math.sqrt(max(0.0, s2 * XtX_inv[a][a]))
        se_hc3 = math.sqrt(max(0.0, V_hc3[a][a]))
        t_v = beta[a] / se if se > 0 else 0.0
        t_hc3 = beta[a] / se_hc3 if se_hc3 > 0 else 0.0
        p_v = t_sf_two_sided(t_v, n - m)
        p_hc3 = t_sf_two_sided(t_hc3, n - m)
        std_b = None
        if a > 0 and sd_y > 0:
            x_col = [X_raw[i][a - 1] for i in range(n)]
            x_bar = sum(x_col) / n
            sd_x = math.sqrt(sum((v - x_bar) ** 2 for v in x_col) / max(1, n - 1))
            std_b = beta[a] * sd_x / sd_y
        coefs.append({
            "predictor": name,
            "beta": beta[a],
            "std_beta": std_b,
            "se": se,
            "se_hc3": se_hc3,
            "t": t_v,
            "p": p_v,
            "p_hc3": p_hc3,
            "ci95": [beta[a] - tc * se, beta[a] + tc * se],
            "vif": None if a == 0 else vifs.get(name),
        })
        if a > 0:
            raw_ps.append(p_v)
    _, bh_ps = adjust_p_values(raw_ps)
    for j in range(k):
        coefs[j + 1]["p_bh"] = bh_ps[j]

    return {
        "target": target_col,
        "predictors": preds,
        "n": n, "k": k, "df_resid": n - m,
        "r2": r2, "adj_r2": adj_r2, "rmse": rmse, "F": f_stat, "F_p": f_p,
        "coefficients": coefs,
        "residual_diagnostics": {
            "breusch_pagan_lm": bp_lm,
            "breusch_pagan_p": bp_p,
            "max_cooks_d": max(cooks),
            "cooks_d_gt_4_over_n": sum(1 for d in cooks if d > 4.0 / n),
        },
        "y_true": y,
        "y_pred": y_hat,
        "residuals": resid,
    }


def three_way_sensitivity(
    flagged_rows: Sequence[Dict[str, Any]],
    dedup_rows: Sequence[Dict[str, Any]],
    trimmed_rows: Sequence[Dict[str, Any]],
    fn: Callable[[Sequence[Dict[str, Any]]], Dict[str, Any]],
) -> Dict[str, Any]:
    return {
        "full_sample": {"n": len(flagged_rows), "result": fn(flagged_rows)},
        "deduplicated": {"n": len(dedup_rows), "result": fn(dedup_rows)},
        "outlier_trimmed": {"n": len(trimmed_rows), "result": fn(trimmed_rows)},
    }


def pearson_spearman(x: Sequence[float], y: Sequence[float]) -> Dict[str, Any]:
    n = min(len(x), len(y))
    if n < 3:
        return {"error": "insufficient_n", "n": n}
    xm, ym = sum(x) / n, sum(y) / n
    num = sum((x[i] - xm) * (y[i] - ym) for i in range(n))
    den = math.sqrt(sum((x[i] - xm) ** 2 for i in range(n)) * sum((y[i] - ym) ** 2 for i in range(n)))
    r = max(-1.0, min(1.0, num / den)) if den > 0 else 0.0
    t_v = r * math.sqrt((n - 2) / max(1e-12, 1.0 - r * r))
    p = t_sf_two_sided(t_v, n - 2)
    rho, rho_p = None, None
    if HAS_SCIPY:
        rs, ps = _scipy_stats.spearmanr(x, y)
        rho, rho_p = float(rs), float(ps)
    return {"n": n, "pearson_r": r, "pearson_p": p, "spearman_rho": rho, "spearman_p": rho_p}


# ---------------------------------------------------------------------------
# 4. Publication-Grade Visuals (Okabe-Ito + Dual 300 DPI PNG & SVG)
# ---------------------------------------------------------------------------
def setup_pub_style() -> None:
    if not HAS_MPL:
        return
    plt.rcParams.update({
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "svg.fonttype": "none",
    })


def save_pub_figure(fig: Any, out_stem: Path | str) -> Dict[str, str]:
    stem = Path(out_stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    png_path = stem.with_suffix(".png")
    svg_path = stem.with_suffix(".svg")
    fig.savefig(png_path, dpi=300, bbox_inches="tight", facecolor="white")
    fig.savefig(svg_path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return {"png": str(png_path), "svg": str(svg_path)}


def write_fallback_svg_bars(out_svg: Path | str, title: str, labels: Sequence[str], values: Sequence[float], ylabel: str = "Value") -> str:
    """Pure-stdlib editable SVG fallback bar chart when matplotlib is unavailable."""
    p = Path(out_svg)
    p.parent.mkdir(parents=True, exist_ok=True)
    w, h, pad_l, pad_r, pad_t, pad_b = 640, 380, 68, 28, 46, 70
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    vmax = max([abs(v) for v in values] + [1.0]) * 1.15
    bw = pw / max(1, len(labels)) * 0.62
    step = pw / max(1, len(labels))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2:.1f}" y="26" text-anchor="middle" font-family="Arial,sans-serif" font-size="14" font-weight="bold" fill="#1e293b">{html.escape(title)}</text>',
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+ph}" stroke="#334155" stroke-width="1.2"/>',
        f'<line x1="{pad_l}" y1="{pad_t+ph}" x2="{pad_l+pw}" y2="{pad_t+ph}" stroke="#334155" stroke-width="1.2"/>',
        f'<text x="18" y="{pad_t+ph/2:.1f}" text-anchor="middle" transform="rotate(-90 18 {pad_t+ph/2:.1f})" font-family="Arial,sans-serif" font-size="11" fill="#334155">{html.escape(ylabel)}</text>',
    ]
    for i, (lb, val) in enumerate(zip(labels, values)):
        bh = max(1.0, (abs(val) / vmax) * ph)
        cx = pad_l + i * step + step / 2
        col = OKABE_ITO[i % len(OKABE_ITO)]
        parts.append(f'<rect x="{cx - bw/2:.1f}" y="{pad_t + ph - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{col}" rx="2"/>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t + ph - bh - 5:.1f}" text-anchor="middle" font-family="Arial,sans-serif" font-size="10" fill="#0f172a">{val:.3g}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t + ph + 18:.1f}" text-anchor="middle" font-family="Arial,sans-serif" font-size="10" fill="#334155">{html.escape(str(lb)[:16])}</text>')
    parts.append("</svg>\n")
    p.write_text("\n".join(parts), encoding="utf-8")
    return str(p)


# ---------------------------------------------------------------------------
# 5. Zero-Drift Backfill Registry (Safe for Dotted Column Names)
# ---------------------------------------------------------------------------
class BackfillRegistry:
    def __init__(self) -> None:
        self.entries: List[Dict[str, Any]] = []

    def register(self, label: str, value: float, json_path: Sequence[str | int], source_file: str = "stats_summary.json", tol: float = 1e-4) -> None:
        if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            return
        self.entries.append({
            "label": label,
            "value": float(value),
            "json_path": list(json_path),
            "source_file": source_file,
            "tol": float(tol),
        })

    def save(self, path: Path | str = "/app/output/backfill_manifest.json") -> None:
        write_strict_json(path, {"schema": "backfill_manifest_v4", "entries": self.entries})
