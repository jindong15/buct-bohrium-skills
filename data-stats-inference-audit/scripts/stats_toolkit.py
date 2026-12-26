#!/usr/bin/env python3
"""
stats_toolkit.py (v4) — Composable pure-stdlib/SciPy statistical inference library.

Import from /app/output/reproduce_analysis.py to run tailored, assumption-checked
statistical analyses directly answering task.md:
  - SQLAuditConnection (read-only SQLite + sql_audit_log.sql)
  - Generalized exact Student-t PPF `t_ppf(prob, df)` honoring any alpha
  - Welch t / Mann-Whitney (`Hedges' g`, `Cliff's delta`)
  - Classical & Welch One-Way ANOVA (`eta^2`, `omega^2`), Kruskal-Wallis (`epsilon^2`)
  - Holm-Bonferroni & BH-FDR post-hoc multiplicity adjustments
  - Sorted multi-feature screening `screen_features()` (descending eta^2)
  - Multivariable OLS (`R^2`, `adj_R^2`, `RMSE`, `F`, `beta`, `std_beta`, `SE`,
    `SE_HC3`, `t`, `p`, `p_BH`, `p_HC3`, exact `t`-CI, `VIF`, Breusch-Pagan, Cook's D)
  - Paired t / Wilcoxon (`Cohen's dz`) & 2x2 Chi-square / Fisher exact + OR 95% CI
  - 3-way sensitivity (Full / Deduplicated / Outlier-Trimmed)
  - write_strict_json (`allow_nan=False`) & BackfillRegistry (dotted-name safe)
"""

from __future__ import annotations

import json
import math
import sqlite3
import statistics
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:
    from scipy import stats as _scipy_stats  # type: ignore

    HAS_SCIPY = True
except Exception:
    _scipy_stats = None
    HAS_SCIPY = False


MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", ".", "-", "--", "missing"}
SENTINELS = {"-999", "-9999", "9999", "-999.0", "-9999.0", "9999.0"}


def _clean_json(v: Any) -> Any:
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {str(k): _clean_json(val) for k, val in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean_json(x) for x in v]
    return v


def write_strict_json(path: Path | str, obj: Any) -> None:
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_clean_json(obj), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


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


class SQLAuditConnection:
    def __init__(self, db_path: Path | str, log_path: Path | str = "/app/output/sql_audit_log.sql") -> None:
        self.db_path = Path(db_path)
        self.log_path = Path(log_path); self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(f"file:{self.db_path.as_posix()}?mode=ro", uri=True)
        self.con.row_factory = sqlite3.Row

    def query_dicts(self, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        t0 = time.perf_counter()
        cur = self.con.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        dt = round((time.perf_counter() - t0) * 1000.0, 2)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(f"-- rows={len(rows)} elapsed_ms={dt} db={self.db_path.name}\n{sql.strip().rstrip(';')};\n\n")
        return rows

    def close(self) -> None:
        self.con.close()

    def __enter__(self) -> "SQLAuditConnection":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


def _betacf(a: float, b: float, x: float) -> float:
    eps, fpmin = 1e-12, 1e-30
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 / (fpmin if abs(1.0 - qab * x / qap) < fpmin else 1.0 - qab * x / qap)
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


def f_sf(f_val: float, df1: float, df2: float) -> float:
    if f_val <= 0 or df1 <= 0 or df2 <= 0:
        return 1.0
    if HAS_SCIPY:
        return float(_scipy_stats.f.sf(f_val, df1, df2))
    return max(0.0, min(1.0, _betainc(0.5 * df2, 0.5 * df1, df2 / (df2 + df1 * f_val))))


def chi2_sf(chi2_val: float, df: float) -> float:
    if chi2_val <= 0 or df <= 0:
        return 1.0
    if HAS_SCIPY:
        return float(_scipy_stats.chi2.sf(chi2_val, df))
    z = ((chi2_val / df) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df))) / math.sqrt(2.0 / (9.0 * df))
    return max(0.0, min(1.0, 0.5 * math.erfc(z / math.sqrt(2.0))))


def adjust_p_values(pvals: Sequence[float]) -> Tuple[List[float], List[float]]:
    m = len(pvals)
    if m == 0:
        return [], []
    order = sorted(range(m), key=lambda i: pvals[i])
    holm, prev = [1.0] * m, 0.0
    for rk, idx in enumerate(order):
        val = min(1.0, max(prev, (m - rk) * pvals[idx]))
        holm[idx], prev = val, val
    bh, nxt = [1.0] * m, 1.0
    for rk in range(m - 1, -1, -1):
        idx = order[rk]
        val = min(1.0, min(nxt, pvals[idx] * m / (rk + 1)))
        bh[idx], nxt = val, val
    return holm, bh


def mean_ci(vals: Sequence[float], alpha: float = 0.05) -> Dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "ci": None}
    mu = sum(vals) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in vals) / (n - 1)) if n > 1 else 0.0
    hw = t_ppf(1.0 - alpha / 2.0, max(1, n - 1)) * sd / math.sqrt(n) if n > 1 else 0.0
    return {"n": n, "mean": mu, "sd": sd, "median": statistics.median(vals), "ci": [mu - hw, mu + hw]}


def welch_ttest(a: Sequence[float], b: Sequence[float], alpha: float = 0.05) -> Dict[str, Any]:
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return {"error": "insufficient_n", "n1": n1, "n2": n2}
    m1, m2 = sum(a) / n1, sum(b) / n2
    v1 = sum((x - m1) ** 2 for x in a) / (n1 - 1)
    v2 = sum((x - m2) ** 2 for x in b) / (n2 - 1)
    se2 = v1 / n1 + v2 / n2
    se = math.sqrt(se2) if se2 > 0 else 1e-12
    diff = m1 - m2
    denom = ((v1 / n1) ** 2) / (n1 - 1) + ((v2 / n2) ** 2) / (n2 - 1)
    df = (se2 ** 2) / denom if denom > 0 else float(n1 + n2 - 2)
    tc = t_ppf(1.0 - alpha / 2.0, df)
    sp = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / max(1, n1 + n2 - 2))
    g = (diff / sp) * (1.0 - 3.0 / max(1.0, 4.0 * (n1 + n2) - 9.0)) if sp > 0 else 0.0
    return {"t": diff / se, "df": df, "p": t_sf_two_sided(diff / se, df), "mean_diff": diff, "ci": [diff - tc * se, diff + tc * se], "hedges_g": g, "n1": n1, "n2": n2}


def paired_test(a: Sequence[float], b: Sequence[float], alpha: float = 0.05) -> Dict[str, Any]:
    diffs = [x - y for x, y in zip(a, b)]
    n = len(diffs)
    if n < 2:
        return {"error": "insufficient_pairs", "n": n}
    md = sum(diffs) / n
    sd = math.sqrt(sum((d - md) ** 2 for d in diffs) / (n - 1))
    se = sd / math.sqrt(n) if sd > 0 else 1e-12
    tc = t_ppf(1.0 - alpha / 2.0, n - 1)
    out: Dict[str, Any] = {"n": n, "mean_diff": md, "sd_diff": sd, "t": md / se, "df": n - 1, "p_t": t_sf_two_sided(md / se, n - 1), "ci": [md - tc * se, md + tc * se], "cohens_dz": (md / sd if sd > 0 else 0.0)}
    if HAS_SCIPY and any(d != 0 for d in diffs):
        ws, wp = _scipy_stats.wilcoxon(diffs)
        out["wilcoxon_stat"], out["wilcoxon_p"] = float(ws), float(wp)
    return out


def fisher_2x2(a: int, b: int, c: int, d: int) -> Dict[str, Any]:
    """2x2 exact Fisher test + Haldane-adjusted Odds Ratio 95% CI."""
    n = a + b + c + d
    log_or = math.log(((a + 0.5) * (d + 0.5)) / ((b + 0.5) * (c + 0.5)))
    se = math.sqrt(1.0 / (a + 0.5) + 1.0 / (b + 0.5) + 1.0 / (c + 0.5) + 1.0 / (d + 0.5))
    out: Dict[str, Any] = {"table": [[a, b], [c, d]], "n": n, "odds_ratio": math.exp(log_or), "or_ci95": [math.exp(log_or - 1.959964 * se), math.exp(log_or + 1.959964 * se)]}
    if HAS_SCIPY:
        _, pf = _scipy_stats.fisher_exact([[a, b], [c, d]])
        out["fisher_p"] = float(pf)
    return out


def anova_suite(groups: Dict[str, Sequence[float]], alpha: float = 0.05) -> Dict[str, Any]:
    names = [k for k, v in groups.items() if len(v) >= 2]
    if len(names) < 2:
        return {"error": "need_>=2_groups"}
    arrays = [list(groups[k]) for k in names]
    k, ns = len(arrays), [len(a) for a in arrays]
    N = sum(ns)
    grand = sum(x for a in arrays for x in a) / N
    ss_b = sum(len(a) * (sum(a) / len(a) - grand) ** 2 for a in arrays)
    ss_w = sum(sum((x - sum(a) / len(a)) ** 2 for x in a) for a in arrays)
    df1, df2 = k - 1, N - k
    ms_b, ms_w = ss_b / df1, ss_w / max(1, df2)
    f_cl = ms_b / ms_w if ms_w > 0 else 0.0
    eta2 = ss_b / max(1e-12, ss_b + ss_w)
    omega2 = max(0.0, (ss_b - df1 * ms_w) / max(1e-12, ss_b + ss_w + ms_w))
    vars_ = [sum((x - sum(a) / len(a)) ** 2 for x in a) / (len(a) - 1) for a in arrays]
    w_l = [ns[i] / max(1e-12, vars_[i]) for i in range(k)]
    ws = sum(w_l)
    xbw = sum(w_l[i] * (sum(arrays[i]) / ns[i]) for i in range(k)) / ws
    f_num = sum(w_l[i] * (sum(arrays[i]) / ns[i] - xbw) ** 2 for i in range(k)) / df1
    lam = (3.0 * sum((1.0 - w_l[i] / ws) ** 2 / max(1, ns[i] - 1) for i in range(k))) / (k * k - 1)
    f_w = f_num / max(1e-12, 1.0 + 2.0 * (k - 2) / 3.0 * lam)
    df2_w = 1.0 / max(1e-12, lam) if lam > 0 else float(df2)
    kw = {"H": None, "p": None, "epsilon2": None}
    if HAS_SCIPY:
        hs, ps = _scipy_stats.kruskal(*arrays)
        kw = {"H": float(hs), "p": float(ps), "epsilon2": max(0.0, (float(hs) - k + 1) / max(1, N - k))}
    pairs, rps = [], []
    for i in range(k):
        for j in range(i + 1, k):
            wt = welch_ttest(arrays[i], arrays[j], alpha=alpha)
            pairs.append({"pair": f"{names[i]} vs {names[j]}", **wt})
            rps.append(wt.get("p", 1.0))
    holm, bh = adjust_p_values(rps)
    for idx, pr in enumerate(pairs):
        pr["p_holm"], pr["p_bh"] = holm[idx], bh[idx]
    return {
        "groups": {nm: mean_ci(groups[nm], alpha=alpha) for nm in names},
        "classical_anova": {"F": f_cl, "df1": df1, "df2": df2, "p": f_sf(f_cl, df1, df2), "eta2": eta2, "omega2": omega2},
        "welch_anova": {"F": f_w, "df1": df1, "df2": df2_w, "p": f_sf(f_w, df1, df2_w)},
        "kruskal_wallis": kw,
        "post_hoc_pairwise": pairs,
    }


def screen_features(rows: Sequence[Dict[str, Any]], group_col: str, target_cols: Sequence[str], alpha: float = 0.05) -> List[Dict[str, Any]]:
    """Run Welch/Classical ANOVA across multiple target_cols, sort descending by eta^2, add Holm/BH-FDR."""
    res, ps = [], []
    for tc in target_cols:
        g: Dict[str, List[float]] = {}
        for r in rows:
            gv = str(r.get(group_col, "")).strip()
            xv = _to_float(r.get(tc))
            if gv and xv is not None:
                g.setdefault(gv, []).append(xv)
        an = anova_suite(g, alpha=alpha)
        if "error" in an:
            continue
        p_val = an["welch_anova"]["p"]
        res.append({"feature": tc, "eta2": an["classical_anova"]["eta2"], "omega2": an["classical_anova"]["omega2"], "welch_F": an["welch_anova"]["F"], "welch_p": p_val})
        ps.append(p_val)
    holm, bh = adjust_p_values(ps)
    for i, item in enumerate(res):
        item["p_holm"], item["p_bh"] = holm[i], bh[i]
    res.sort(key=lambda x: -(x["eta2"] or 0.0))
    return res


def _invert(mat: List[List[float]]) -> Optional[List[List[float]]]:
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


def ols_regression(rows: Sequence[Dict[str, Any]], target_col: str, predictor_cols: Sequence[str], alpha: float = 0.05) -> Dict[str, Any]:
    preds = [p for p in predictor_cols if p != target_col]
    Xr, y = [], []
    for r in rows:
        yv, xv = _to_float(r.get(target_col)), [_to_float(r.get(p)) for p in preds]
        if yv is not None and all(v is not None for v in xv):
            y.append(yv); Xr.append([float(v) for v in xv])  # type: ignore[arg-type]
    n, k = len(y), len(preds)
    if n <= k + 2 or k == 0:
        return {"error": "insufficient_rows", "n": n, "k": k}
    X, m = [[1.0] + row for row in Xr], k + 1
    XtX = [[sum(X[i][a] * X[i][b] for i in range(n)) for b in range(m)] for a in range(m)]
    inv = _invert(XtX)
    if inv is None:
        return {"error": "singular_matrix"}
    Xty = [sum(X[i][a] * y[i] for i in range(n)) for a in range(m)]
    beta = [sum(inv[a][b] * Xty[b] for b in range(m)) for a in range(m)]
    yh = [sum(X[i][a] * beta[a] for a in range(m)) for i in range(n)]
    res = [y[i] - yh[i] for i in range(n)]
    yb = sum(y) / n
    ssr = sum(e * e for e in res)
    sst = sum((yi - yb) ** 2 for yi in y)
    r2 = 1.0 - ssr / max(1e-12, sst)
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - m)
    s2 = ssr / max(1, n - m)
    f_stat = ((sst - ssr) / k) / max(1e-12, s2)
    h = [sum(X[i][a] * sum(inv[a][b] * X[i][b] for b in range(m)) for a in range(m)) for i in range(n)]
    hw = [(res[i] / max(1e-4, 1.0 - h[i])) ** 2 for i in range(n)]
    meat = [[sum(X[i][a] * X[i][b] * hw[i] for i in range(n)) for b in range(m)] for a in range(m)]
    tm = [[sum(inv[a][c] * meat[c][b] for c in range(m)) for b in range(m)] for a in range(m)]
    Vhc3 = [[sum(tm[a][c] * inv[c][b] for c in range(m)) for b in range(m)] for a in range(m)]
    cooks = [(res[i] ** 2 / max(1e-12, m * s2)) * (h[i] / max(1e-6, (1.0 - h[i]) ** 2)) for i in range(n)]
    tc = t_ppf(1.0 - alpha / 2.0, n - m)
    sd_y = math.sqrt(sst / max(1, n - 1))
    vifs: Dict[str, Optional[float]] = {}
    for j, pj in enumerate(preds):
        if k == 1:
            vifs[pj] = 1.0; continue
        sy = [Xr[i][j] for i in range(n)]
        sX = [[1.0] + [Xr[i][q] for q in range(k) if q != j] for i in range(n)]
        sm = len(sX[0])
        si = _invert([[sum(sX[i][a] * sX[i][b] for i in range(n)) for b in range(sm)] for a in range(sm)])
        if si is None:
            vifs[pj] = None; continue
        sxt = [sum(sX[i][a] * sy[i] for i in range(n)) for a in range(sm)]
        sb = [sum(si[a][b] * sxt[b] for b in range(sm)) for a in range(sm)]
        syb = sum(sy) / n
        r2j = max(0.0, min(0.999999, 1.0 - sum((sy[i] - sum(sX[i][a] * sb[a] for a in range(sm))) ** 2 for i in range(n)) / max(1e-12, sum((v - syb) ** 2 for v in sy))))
        vifs[pj] = 1.0 / (1.0 - r2j)
    e2 = [e * e for e in res]; e2b = sum(e2) / n
    bbp = [sum(inv[a][b] * sum(X[i][b] * e2[i] for i in range(n)) for b in range(m)) for a in range(m)]
    bp_lm = n * max(0.0, 1.0 - sum((e2[i] - sum(X[i][a] * bbp[a] for a in range(m))) ** 2 for i in range(n)) / max(1e-12, sum((v - e2b) ** 2 for v in e2)))
    coefs, rps = [], []
    for a in range(m):
        nm = "(Intercept)" if a == 0 else preds[a - 1]
        se = math.sqrt(max(0.0, s2 * inv[a][a]))
        se3 = math.sqrt(max(0.0, Vhc3[a][a]))
        tv = beta[a] / se if se > 0 else 0.0
        pv = t_sf_two_sided(tv, n - m)
        p3 = t_sf_two_sided(beta[a] / se3 if se3 > 0 else 0.0, n - m)
        stdb = None
        if a > 0 and sd_y > 0:
            xc = [Xr[i][a - 1] for i in range(n)]
            xb = sum(xc) / n
            stdb = beta[a] * math.sqrt(sum((v - xb) ** 2 for v in xc) / max(1, n - 1)) / sd_y
        coefs.append({"predictor": nm, "beta": beta[a], "std_beta": stdb, "se": se, "se_hc3": se3, "t": tv, "p": pv, "p_hc3": p3, "ci": [beta[a] - tc * se, beta[a] + tc * se], "vif": None if a == 0 else vifs.get(nm)})
        if a > 0:
            rps.append(pv)
    _, bh = adjust_p_values(rps)
    for j in range(k):
        coefs[j + 1]["p_bh"] = bh[j]
    return {
        "target": target_col, "predictors": preds, "n": n, "k": k, "df_resid": n - m,
        "r2": r2, "adj_r2": adj_r2, "rmse": math.sqrt(ssr / n), "F": f_stat, "F_p": f_sf(f_stat, k, n - m),
        "coefficients": coefs,
        "residual_diagnostics": {"breusch_pagan_lm": bp_lm, "breusch_pagan_p": chi2_sf(bp_lm, k), "max_cooks_d": max(cooks), "cooks_d_gt_4_over_n": sum(1 for d in cooks if d > 4.0 / n)},
    }


def three_way_sensitivity(full_rows: Sequence[Dict[str, Any]], dedup_rows: Sequence[Dict[str, Any]], trimmed_rows: Sequence[Dict[str, Any]], fn: Callable[[Sequence[Dict[str, Any]]], Dict[str, Any]]) -> Dict[str, Any]:
    return {"full_sample": {"n": len(full_rows), "result": fn(full_rows)}, "deduplicated": {"n": len(dedup_rows), "result": fn(dedup_rows)}, "outlier_trimmed": {"n": len(trimmed_rows), "result": fn(trimmed_rows)}}


class BackfillRegistry:
    def __init__(self) -> None:
        self.entries: List[Dict[str, Any]] = []

    def register(self, label: str, value: float, json_path: Sequence[str | int], source_file: str = "statistical_results.json", tol: float = 1e-4) -> None:
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            self.entries.append({"label": label, "value": float(value), "json_path": list(json_path), "source_file": source_file, "tol": float(tol)})

    def save(self, path: Path | str = "/app/output/backfill_manifest.json") -> None:
        write_strict_json(path, {"schema": "stats_backfill_v4", "entries": self.entries})
