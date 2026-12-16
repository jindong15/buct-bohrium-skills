#!/usr/bin/env python3
"""
run_multistep_pipeline.py (v2) — Plan-driven, fault-isolated 5-stage scientific
data analysis pipeline for data-multistep-analysis-agent (agent-6aefb2fd):
  Stage 1: Multi-source ingest (all SQLite tables + CSV/TSV encodings), dictionary/unit
           extraction, cross-source reconciliation, and auto_analysis_plan generation
  Stage 2: Audited cleaning & QC (zero silent imputation, sentinel/LOD/IQR-outlier tags,
           deduplicated snapshot export)
  Stage 3: Assumption-checked stats (Shapiro/JB + Brown-Forsythe routing, 2+ group tests,
           up to 20 predictors correlations + Spearman + Fisher CI, multiple OLS, chi-square,
           plan Q&A, exact-duplicate sensitivity matrix)
  Stage 4: Multi-figure Okabe-Ito SVG + 300-DPI PNG plotting (matplotlib > PIL > stdlib)
  Stage 5: 8-section backfilled Markdown report, backfill_manifest.json, reproduce.sh,
           and semantic Harbor result.json packaging

Supports --plan, --stop-after <1..5>, --resume-from <1..5>, and stage fault isolation.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import math
import random
import re
import shlex
import shutil
import sqlite3
import struct
import sys
import xml.sax.saxutils as sax
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


MISSING_STRS = {"", "na", "n/a", "null", "none", "nan", "-", "--", "missing", "未测", "缺失"}
SENTINEL_STRS = {"-999", "-9999", "9999", "99999", "-888"}
LOD_RE = re.compile(r"^(?:<\s*[\d.]+(?:e[+-]?\d+)?|<\s*lod|<\s*loq|nd|bdl|blq|n\.d\.|未检出)$", re.IGNORECASE)
DICT_NAME_RE = re.compile(r"(?:dict|codebook|schema|meta|readme)", re.IGNORECASE)
UNIT_PAREN_RE = re.compile(r"\(([^()]+)\)")
OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
MARKERS = ["o", "s", "^", "D", "v", "P"]


class PipelineStageError(Exception):
    def __init__(self, error_type: str, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.error_type = error_type
        self.message = message
        self.hint = hint or "Inspect stage checkpoint and input files."


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_contract_keys(case_data: Dict[str, Any]) -> List[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "mandatory_fields", "required"):
            if isinstance(oc.get(k), list):
                for x in oc[k]:
                    keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
    elif isinstance(oc, list):
        for x in oc:
            keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))
    return sorted(keys)


def _norm_col(name: str) -> str:
    no_unit = UNIT_PAREN_RE.sub("", name.strip()).lower()
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", no_unit).strip("_")
    return s or re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", name.lower()).strip("_")


def _extract_unit(name: str) -> str:
    matches = UNIT_PAREN_RE.findall(name)
    return matches[-1].strip() if matches else ""


def _to_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        x = float(v)
        return x if math.isfinite(x) else None
    s = str(v).strip()
    if s.lower() in MISSING_STRS or s.lower() in SENTINEL_STRS or LOD_RE.match(s):
        return None
    try:
        x = float(s.replace(",", ""))
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def _decode_csv_bytes(raw: bytes) -> Tuple[str, str]:
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1"


def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def _var(xs: Sequence[float], ddof: int = 1) -> float:
    if len(xs) <= ddof:
        return 0.0
    m = _mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - ddof)


def _sd(xs: Sequence[float], ddof: int = 1) -> float:
    return math.sqrt(max(0.0, _var(xs, ddof=ddof)))


def _quantile(sxs: Sequence[float], q: float) -> float:
    n = len(sxs)
    if n == 0:
        return float("nan")
    if n == 1:
        return sxs[0]
    pos = q * (n - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return sxs[lo] * (1.0 - (pos - lo)) + sxs[hi] * (pos - lo)


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _chi2_sf(x: float, df: int) -> float:
    if x <= 0.0:
        return 1.0
    if importlib.util.find_spec("scipy") is not None:
        try:
            from scipy import stats as sp_stats  # type: ignore
            return float(sp_stats.chi2.sf(x, max(1, df)))
        except Exception:
            pass
    if df == 1:
        return 2.0 * _norm_sf(math.sqrt(x))
    if df == 2:
        return math.exp(-0.5 * x)
    z = ((x / df) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df))) / math.sqrt(2.0 / (9.0 * df))
    return max(0.0, min(1.0, _norm_sf(z)))


def _t_p(t_stat: float, df: float) -> float:
    if not math.isfinite(t_stat):
        return 0.0
    if importlib.util.find_spec("scipy") is not None:
        try:
            from scipy import stats as sp_stats  # type: ignore
            return float(2.0 * sp_stats.t.sf(abs(t_stat), max(1.0, df)))
        except Exception:
            pass
    a, d = abs(t_stat), max(1.0, df)
    z = a * (1.0 - 1.0 / (4.0 * d)) / math.sqrt(1.0 + (a * a) / (2.0 * d))
    return max(0.0, min(1.0, 2.0 * _norm_sf(z)))


def _f_p(f_stat: float, df1: int, df2: int) -> float:
    if f_stat <= 0.0:
        return 1.0
    if not math.isfinite(f_stat):
        return 0.0
    if importlib.util.find_spec("scipy") is not None:
        try:
            from scipy import stats as sp_stats  # type: ignore
            return float(sp_stats.f.sf(f_stat, max(1, df1), max(1, df2)))
        except Exception:
            pass
    a1, a2 = 2.0 / (9.0 * max(1, df1)), 2.0 / (9.0 * max(1, df2))
    num = (1.0 - a2) * (f_stat ** (1.0 / 3.0)) - (1.0 - a1)
    den = math.sqrt(a2 * (f_stat ** (2.0 / 3.0)) + a1)
    return max(0.0, min(1.0, _norm_sf(num / max(1e-12, den))))


def _ranks(vals: Sequence[float]) -> List[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out = [0.0] * len(vals)
    i = 0
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def _holm_bh(pvals: List[float]) -> Tuple[List[float], List[float]]:
    m = len(pvals)
    if m == 0:
        return [], []
    idx = sorted(enumerate(pvals), key=lambda kv: kv[1])
    holm = [0.0] * m
    prev = 0.0
    for r, (oi, pv) in enumerate(idx):
        holm[oi] = min(1.0, max(prev, pv * (m - r)))
        prev = holm[oi]
    bh = [0.0] * m
    nxt = 1.0
    for r in range(m - 1, -1, -1):
        oi, pv = idx[r]
        bh[oi] = min(nxt, min(1.0, pv * m / (r + 1)))
        nxt = bh[oi]
    return holm, bh


def _effect_label(metric: str, val: Optional[float]) -> str:
    if val is None or not math.isfinite(val):
        return "undefined"
    a = abs(val)
    if metric in ("hedges_g", "cohens_d"):
        return "negligible" if a < 0.2 else ("small" if a < 0.5 else ("medium" if a < 0.8 else "large"))
    if metric in ("eta_squared", "eps_squared", "r2", "ols_r2"):
        return "negligible" if a < 0.01 else ("small" if a < 0.06 else ("medium" if a < 0.14 else "large"))
    if metric == "cramers_v":
        return "negligible" if a < 0.1 else ("small" if a < 0.3 else ("medium" if a < 0.5 else "large"))
    return "weak" if a < 0.3 else ("moderate" if a < 0.6 else "strong")


def _infer_roles(cols: List[str], rows: List[List[str]]) -> Tuple[List[str], List[str], Dict[str, str], Dict[str, int]]:
    num_cols: List[str] = []
    cat_cols: List[str] = []
    roles: Dict[str, str] = {}
    null_counts: Dict[str, int] = {}
    for idx, c in enumerate(cols):
        raw_vals = [r[idx].strip() if idx < len(r) else "" for r in rows]
        non_null = [v for v in raw_vals if v.lower() not in MISSING_STRS]
        null_counts[c] = len(rows) - len(non_null)
        nums = [x for x in (_to_float(v) for v in non_null) if x is not None]
        distinct = sorted(set(non_null))
        is_num = len(non_null) > 0 and (len(nums) / len(non_null) >= 0.80)
        is_cat = (not is_num and 2 <= len(distinct) <= 12) or (
            is_num
            and 2 <= len(distinct) <= 6
            and all(abs(x - round(x)) < 1e-9 for x in nums)
            and any(k in c.lower() for k in ("class", "species", "group", "type", "cultivar", "category", "label", "treatment", "grade"))
        )
        if is_cat:
            cat_cols.append(c)
            roles[c] = "categorical"
        elif is_num:
            num_cols.append(c)
            roles[c] = "numeric"
        else:
            roles[c] = "text_or_id"
    return num_cols, cat_cols, roles, null_counts


def _exact_dups_count(rows: List[List[str]]) -> int:
    seen: Set[Tuple[str, ...]] = set()
    dups = 0
    for r in rows:
        sig = tuple(c.strip() for c in r)
        if sig in seen:
            dups += 1
        else:
            seen.add(sig)
    return dups


# ---------------- STAGE 1: MULTI-SOURCE INGEST ----------------
def run_stage1_ingest(input_dir: Path, work_dir: Path, table_arg: Optional[str], plan_path: Optional[Path], group_col_arg: Optional[str], target_col_arg: Optional[str]) -> Dict[str, Any]:
    if not input_dir.exists():
        raise PipelineStageError("no_input_data", f"Input directory does not exist: {input_dir}")

    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data: Dict[str, Any] = {}
    if case_path.is_file():
        case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    raw_checksums = {str(p.relative_to(input_dir)).replace("\\", "/"): _sha256(p) for p in sorted(input_dir.rglob("*")) if p.is_file()}

    all_sources: List[Dict[str, Any]] = []
    dictionary_sources: List[Dict[str, Any]] = []
    source_errors: List[Dict[str, str]] = []
    raw_rows_cache: Dict[str, Tuple[List[str], List[List[str]]]] = {}

    db_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".db", ".sqlite", ".sqlite3"})
    csv_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".csv", ".tsv"})
    doc_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".md", ".txt", ".json"} and p.name not in {"case.json", "input.json", "task.md"})

    for docp in doc_files:
        rel = str(docp.relative_to(input_dir)).replace("\\", "/")
        if DICT_NAME_RE.search(docp.name):
            dictionary_sources.append({
                "kind": "doc_dictionary",
                "file": rel,
                "sha256": raw_checksums.get(rel, ""),
                "excerpt": docp.read_text(encoding="utf-8", errors="replace")[:3000],
            })

    for db in db_files:
        rel = str(db.relative_to(input_dir)).replace("\\", "/")
        try:
            conn = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")
            tnames = [r[0] for r in cur.fetchall()]
            for tname in tnames:
                cur.execute(f'PRAGMA table_info("{tname}");')
                cols = [r[1] for r in cur.fetchall()]
                cur.execute(f'SELECT * FROM "{tname}";')
                rows = [["" if v is None else str(v) for v in r] for r in cur.fetchall()]
                sid = f"{rel}::{tname}"
                is_dict = bool(DICT_NAME_RE.search(tname) or DICT_NAME_RE.search(db.name))
                num_c, cat_c, roles, null_c = _infer_roles(cols, rows)
                norm_cols = [_norm_col(c) for c in cols]
                units = {c: _extract_unit(c) for c in cols if _extract_unit(c)}
                meta = {
                    "source_id": sid,
                    "kind": "sqlite",
                    "file": rel,
                    "table": tname,
                    "path": str(db.resolve()),
                    "sha256": raw_checksums.get(rel, ""),
                    "encoding": "sqlite-utf8",
                    "row_count": len(rows),
                    "columns": cols,
                    "normalized_columns": norm_cols,
                    "column_units": units,
                    "column_roles": roles,
                    "null_counts": null_c,
                    "numeric_columns": num_c,
                    "categorical_columns": cat_c,
                    "exact_duplicate_rows": _exact_dups_count(rows),
                    "is_dictionary": is_dict,
                }
                if is_dict:
                    meta["excerpt"] = json.dumps([dict(zip(cols, r)) for r in rows[:25]], ensure_ascii=False)[:2500]
                    dictionary_sources.append(meta)
                else:
                    all_sources.append(meta)
                    raw_rows_cache[sid] = (cols, rows)
            conn.close()
        except (sqlite3.DatabaseError, sqlite3.OperationalError) as exc:
            source_errors.append({"file": rel, "error_type": "database_connection_failed", "error": str(exc)})

    for cf in csv_files:
        rel = str(cf.relative_to(input_dir)).replace("\\", "/")
        try:
            raw_bytes = cf.read_bytes()
            text, enc = _decode_csv_bytes(raw_bytes)
            delim = "\t" if cf.suffix.lower() == ".tsv" else ","
            try:
                sample = "\n".join(text.splitlines()[:10])
                if sample.strip():
                    delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
            except Exception:
                pass
            parsed = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
            cols = [h.strip() for h in parsed[0]] if parsed else []
            rows = [(r + [""] * max(0, len(cols) - len(r)))[: len(cols)] for r in parsed[1:]] if len(parsed) > 1 else []
            sid = rel
            is_dict = bool(DICT_NAME_RE.search(cf.name))
            num_c, cat_c, roles, null_c = _infer_roles(cols, rows)
            norm_cols = [_norm_col(c) for c in cols]
            units = {c: _extract_unit(c) for c in cols if _extract_unit(c)}
            meta = {
                "source_id": sid,
                "kind": "delimited",
                "file": rel,
                "table": None,
                "path": str(cf.resolve()),
                "sha256": raw_checksums.get(rel, ""),
                "encoding": enc,
                "delimiter": delim,
                "row_count": len(rows),
                "columns": cols,
                "normalized_columns": norm_cols,
                "column_units": units,
                "column_roles": roles,
                "null_counts": null_c,
                "numeric_columns": num_c,
                "categorical_columns": cat_c,
                "exact_duplicate_rows": _exact_dups_count(rows),
                "is_dictionary": is_dict,
            }
            if is_dict:
                meta["excerpt"] = json.dumps([dict(zip(cols, r)) for r in rows[:25]], ensure_ascii=False)[:2500]
                dictionary_sources.append(meta)
            else:
                all_sources.append(meta)
                raw_rows_cache[sid] = (cols, rows)
        except Exception as exc:
            source_errors.append({"file": rel, "error_type": "encoding_error", "error": str(exc)})

    if not all_sources:
        if source_errors:
            err0 = source_errors[0]
            raise PipelineStageError(err0["error_type"], f"Failed to load data sources: {err0['error']}", "Verify database file integrity or CSV encoding.")
        raise PipelineStageError("no_input_data", "No SQLite tables or CSV/TSV data sources found in input directory.")

    non_empty = [s for s in all_sources if s["row_count"] > 0]
    if not non_empty:
        raise PipelineStageError("empty_table", f"All discovered tables/files contain 0 data rows: {[s['source_id'] for s in all_sources]}")

    # Select primary source
    desired = table_arg
    if not desired and plan_path and plan_path.is_file():
        try:
            desired = json.loads(plan_path.read_text(encoding="utf-8")).get("source")
        except Exception:
            desired = None

    chosen: Optional[Dict[str, Any]] = None
    if desired:
        for s in non_empty:
            if desired in (s["source_id"], s["table"], s["file"]):
                chosen = s
                break
    if chosen is None:
        chosen = max(non_empty, key=lambda s: (s["row_count"], 1 if s["kind"] == "sqlite" else 0))

    cols, rows = raw_rows_cache[chosen["source_id"]]

    # Cross-source reconciliation
    reconciliations: List[Dict[str, Any]] = []
    prim_norm_map = {_norm_col(c): c for c in cols}
    prim_norms = set(prim_norm_map.keys())
    for other in non_empty:
        if other["source_id"] == chosen["source_id"]:
            continue
        other_cols, other_rows = raw_rows_cache[other["source_id"]]
        oth_norm_map = {_norm_col(c): c for c in other_cols}
        overlap = prim_norms & set(oth_norm_map.keys())
        ratio = len(overlap) / max(1, len(prim_norms))
        if ratio >= 0.80:
            fmap = {prim_norm_map[n]: oth_norm_map[n] for n in sorted(overlap)}
            row_delta = len(other_rows) - len(rows)
            p_idx = {c: i for i, c in enumerate(cols)}
            o_idx = {c: i for i, c in enumerate(other_cols)}
            sum_diffs: Dict[str, Any] = {}
            all_sums_match = True
            for pc, oc in fmap.items():
                if pc in chosen["numeric_columns"]:
                    sp = sum(v for v in (_to_float(r[p_idx[pc]]) for r in rows) if v is not None)
                    so = sum(v for v in (_to_float(r[o_idx[oc]]) for r in other_rows) if v is not None)
                    rel_d = abs(so - sp) / max(1.0, abs(sp), abs(so))
                    sum_diffs[pc] = {"primary_sum": round(sp, 6), "other_sum": round(so, 6), "rel_diff": round(rel_d, 8)}
                    if rel_d > 1e-6:
                        all_sums_match = False
            reconciliations.append({
                "other_source": other["source_id"],
                "overlap_ratio": round(ratio, 4),
                "field_mapping": fmap,
                "row_count_primary": len(rows),
                "row_count_other": len(other_rows),
                "row_delta": row_delta,
                "numeric_sum_checks": sum_diffs,
                "status": "consistent" if (row_delta == 0 and all_sums_match) else "mismatch",
            })

    # Generate auto_analysis_plan.json
    hints = {k: case_data[k] for k in ("group_col", "target_col", "outcome_col", "x_col", "table", "title") if k in case_data}
    g_cols = [group_col_arg] if (group_col_arg and group_col_arg in cols) else (
        [hints["group_col"]] if (hints.get("group_col") in cols) else list(chosen["categorical_columns"])
    )
    t_cand = target_col_arg or hints.get("target_col") or hints.get("outcome_col")
    if t_cand and t_cand in cols:
        t_cols = [t_cand]
    elif chosen["numeric_columns"]:
        t_cols = [chosen["numeric_columns"][-1]]
    else:
        t_cols = []
    pred_cols = [c for c in chosen["numeric_columns"] if c not in t_cols]

    questions: List[Dict[str, Any]] = []
    qid = 1
    for gc in g_cols:
        for tc in t_cols:
            questions.append({
                "id": f"Q{qid}",
                "text": f"Compare `{tc}` across `{gc}` groups with assumption checks, omnibus & pairwise post-hoc tests, effect size, and 95% CI.",
                "type": "group_compare",
                "group_col": gc,
                "target_col": tc,
            })
            qid += 1
    if len(pred_cols) >= 2 and t_cols:
        questions.append({
            "id": f"Q{qid}",
            "text": f"Fit multiple linear regression predicting `{t_cols[0]}` from {len(pred_cols[:20])} numeric predictors and report R², adjusted R², and coefficients.",
            "type": "regression",
            "target_col": t_cols[0],
            "predictor_cols": pred_cols[:20],
        })
        qid += 1
    if len(pred_cols) >= 1 and t_cols:
        questions.append({
            "id": f"Q{qid}",
            "text": f"Evaluate bivariate correlations (Pearson r, 95% CI, Spearman rho, OLS) between predictors and `{t_cols[0]}`.",
            "type": "correlation",
            "x_col": pred_cols[0],
            "y_col": t_cols[0],
            "predictor_cols": pred_cols[:20],
        })
        qid += 1
    if not questions and chosen["numeric_columns"]:
        questions.append({
            "id": f"Q{qid}",
            "text": f"Summarize descriptive distribution and IQR outliers for numeric variables ({chosen['numeric_columns'][:6]}).",
            "type": "descriptive",
            "target_col": chosen["numeric_columns"][0],
        })

    auto_plan = {
        "source": chosen["source_id"],
        "group_cols": g_cols,
        "target_cols": t_cols,
        "predictor_cols": pred_cols,
        "questions": questions,
    }
    (work_dir / "auto_analysis_plan.json").write_text(json.dumps(auto_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    stage1 = {
        "stage": 1,
        "status": "ok",
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "output_contract_keys": _extract_contract_keys(case_data),
        "raw_checksums": raw_checksums,
        "chosen_source": chosen,
        "all_sources": [{k: v for k, v in s.items() if k != "excerpt"} for s in all_sources],
        "dictionary_sources": dictionary_sources,
        "source_errors": source_errors,
        "cross_source_reconciliation": reconciliations,
        "columns": cols,
        "column_units": chosen["column_units"],
        "column_roles": chosen["column_roles"],
        "null_counts": chosen["null_counts"],
        "numeric_columns": chosen["numeric_columns"],
        "categorical_columns": chosen["categorical_columns"],
        "rows_raw": len(rows),
        "case_hints": hints,
    }
    (work_dir / "stage1_ingest.json").write_text(json.dumps(stage1, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (work_dir / "staged_rows.json").write_text(json.dumps({"columns": cols, "rows": rows}, ensure_ascii=False), encoding="utf-8")

    digest_lines = [
        f"# Stage 1 Ingest & Multi-Source Alignment Digest (`{stage1['case_id']}`)",
        f"- Primary Source: `{chosen['source_id']}` (`{chosen['kind']}`, enc=`{chosen['encoding']}`, rows=`{len(rows)}`, exact_dups=`{chosen['exact_duplicate_rows']}`)",
        f"- Dictionary Sources: {[d['file'] for d in dictionary_sources]}",
        f"- Cross-Source Reconciliations: {[(r['other_source'], r['status'], r['row_delta']) for r in reconciliations]}",
        "",
        "## Columns, Roles & Extracted Units",
        "| Column | Role | Extracted Unit | Null Count |",
        "|---|---|---|---:|",
    ]
    for c in cols:
        digest_lines.append(f"| `{c}` | {chosen['column_roles'][c]} | `{chosen['column_units'].get(c, '-')}` | {chosen['null_counts'][c]} |")
    if task_md.strip():
        digest_lines.extend(["", "## `task.md` Excerpt (First 3000 Chars)", "```markdown", task_md[:3000], "```"])
    (work_dir / "stage1_digest.md").write_text("\n".join(digest_lines) + "\n", encoding="utf-8")
    return stage1


# ---------------- STAGE 2: AUDITED CLEANING ----------------
def run_stage2_clean(work_dir: Path, out_dir: Path) -> Dict[str, Any]:
    s1 = json.loads((work_dir / "stage1_ingest.json").read_text(encoding="utf-8"))
    if s1.get("status") != "ok":
        raise PipelineStageError("no_input_data", "Cannot run Stage 2 because Stage 1 failed.")
    staged = json.loads((work_dir / "staged_rows.json").read_text(encoding="utf-8"))
    cols: List[str] = staged["columns"]
    rows: List[List[str]] = staged["rows"]
    num_set = set(s1["numeric_columns"])

    # Compute IQR bounds per numeric column for outlier tagging (never delete)
    iqr_bounds: Dict[str, Tuple[float, float]] = {}
    for idx, c in enumerate(cols):
        if c not in num_set:
            continue
        vals = sorted(x for x in (_to_float(r[idx] if idx < len(r) else "") for r in rows) if x is not None)
        if len(vals) >= 4:
            q25, q75 = _quantile(vals, 0.25), _quantile(vals, 0.75)
            iqr = q75 - q25
            if iqr > 0:
                iqr_bounds[c] = (q25 - 1.5 * iqr, q75 + 1.5 * iqr)

    cleaned_rows: List[Dict[str, str]] = []
    dedup_rows: List[Dict[str, str]] = []
    missing_events = sentinel_events = lod_events = 0
    outlier_by_col: Dict[str, int] = {c: 0 for c in s1["numeric_columns"]}
    seen_sigs: Set[Tuple[str, ...]] = set()
    exact_dups = 0

    for r in rows:
        rec: Dict[str, str] = {}
        flags: List[str] = []
        for idx, c in enumerate(cols):
            raw_v = r[idx] if idx < len(r) else ""
            val = re.sub(r"\s+", " ", raw_v.replace("\ufeff", "")).strip()
            low = val.lower()
            if c in num_set:
                if low in MISSING_STRS:
                    rec[c] = ""
                    missing_events += 1
                    flags.append(f"{c}:MISSING")
                elif LOD_RE.match(val):
                    rec[c] = ""
                    lod_events += 1
                    flags.append(f"{c}:BELOW_LOD({val})")
                elif low in SENTINEL_STRS:
                    rec[c] = ""
                    sentinel_events += 1
                    flags.append(f"{c}:SENTINEL({val})")
                else:
                    fv = _to_float(val)
                    rec[c] = f"{fv:.10g}" if fv is not None else ""
                    if fv is None:
                        flags.append(f"{c}:INVALID_NUM({val})")
                    elif c in iqr_bounds and (fv < iqr_bounds[c][0] or fv > iqr_bounds[c][1]):
                        outlier_by_col[c] += 1
                        flags.append(f"OUTLIER_IQR({c})")
            else:
                rec[c] = val
        sig = tuple(rec[c] for c in cols)
        is_dup = sig in seen_sigs
        if is_dup:
            exact_dups += 1
            flags.append("EXACT_DUPLICATE_ROW")
        else:
            seen_sigs.add(sig)
        rec["_qc_flags"] = "; ".join(flags) if flags else "OK"
        cleaned_rows.append(rec)
        if not is_dup:
            dedup_rows.append(rec)

    cleaned_csv = out_dir / "cleaned_dataset.csv"
    with cleaned_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols + ["_qc_flags"])
        w.writeheader()
        w.writerows(cleaned_rows)

    dedup_csv = out_dir / "cleaned_dataset_dedup.csv"
    with dedup_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols + ["_qc_flags"])
        w.writeheader()
        w.writerows(dedup_rows)

    missing_by_col = {c: sum(1 for r in cleaned_rows if r[c] == "") for c in cols}
    stage2 = {
        "stage": 2,
        "status": "ok",
        "cleaned_csv_path": str(cleaned_csv),
        "dedup_csv_path": str(dedup_csv),
        "rows_raw": len(rows),
        "rows_cleaned": len(cleaned_rows),
        "rows_dedup": len(dedup_rows),
        "exact_duplicate_rows_flagged": exact_dups,
        "missing_events": missing_events,
        "sentinel_events": sentinel_events,
        "below_lod_events": lod_events,
        "imputation_applied": False,
        "missing_by_column": missing_by_col,
        "outlier_flags_by_column": outlier_by_col,
    }
    (work_dir / "stage2_clean.json").write_text(json.dumps(stage2, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return stage2


# ---------------- STAGE 3: STATISTICAL ENGINE ----------------
def _brown_forsythe(groups: List[Sequence[float]]) -> Dict[str, Any]:
    valid = [g for g in groups if len(g) >= 2]
    if len(valid) < 2:
        return {"method": "insufficient_groups", "p_value": None, "equal_var_plausible": False}
    if importlib.util.find_spec("scipy") is not None:
        try:
            from scipy import stats as sp_stats  # type: ignore
            stat, pval = sp_stats.levene(*valid, center="median")
            return {"method": "levene_brown_forsythe", "statistic": round(float(stat), 6), "p_value": float(pval), "equal_var_plausible": bool(pval >= 0.05)}
        except Exception:
            pass
    z_groups = []
    for g in valid:
        med = _quantile(sorted(g), 0.5)
        z_groups.append([abs(x - med) for x in g])
    k, n_tot = len(z_groups), sum(len(g) for g in z_groups)
    grand = sum(sum(g) for g in z_groups) / max(1, n_tot)
    ssb = sum(len(g) * (_mean(g) - grand) ** 2 for g in z_groups)
    ssw = sum(sum((x - _mean(g)) ** 2 for x in g) for g in z_groups)
    df1, df2 = k - 1, max(1, n_tot - k)
    f_stat = (ssb / df1) / (ssw / df2) if ssw > 0 else 0.0
    pval = _f_p(f_stat, df1, df2)
    return {"method": "brown_forsythe_stdlib", "statistic": round(f_stat, 6), "df1": df1, "df2": df2, "p_value": float(pval), "equal_var_plausible": bool(pval >= 0.05)}


def _normality_check(xs: Sequence[float]) -> Dict[str, Any]:
    n = len(xs)
    if n < 3:
        return {"method": "insufficient_n", "n": n, "p_value": None, "normal_plausible": False}
    sd = _sd(xs)
    if sd == 0.0:
        return {"method": "zero_variance", "n": n, "p_value": 0.0, "normal_plausible": False}
    if importlib.util.find_spec("scipy") is not None and n <= 5000:
        try:
            from scipy import stats as sp_stats  # type: ignore
            stat, pv = sp_stats.shapiro(xs)
            return {"method": "shapiro_wilk", "n": n, "statistic": round(float(stat), 6), "p_value": round(float(pv), 6), "normal_plausible": bool(pv >= 0.05)}
        except Exception:
            pass
    m = _mean(xs)
    sp = math.sqrt(_var(xs, 0))
    sk = (sum((x - m) ** 3 for x in xs) / n) / (sp ** 3)
    ku = (sum((x - m) ** 4 for x in xs) / n) / (sp ** 4) - 3.0
    jb = (n / 6.0) * (sk * sk + 0.25 * ku * ku)
    pv = _chi2_sf(jb, 2)
    return {"method": "jarque_bera_stdlib", "n": n, "statistic": round(jb, 6), "p_value": round(float(pv), 6), "normal_plausible": bool(pv >= 0.05 and abs(sk) < 1.5)}


def _group_compare(records: List[Dict[str, str]], group_col: str, target_col: str, seed: int) -> Dict[str, Any]:
    grouped: Dict[str, List[float]] = {}
    for r in records:
        gv = (r.get(group_col) or "").strip()
        tv = _to_float(r.get(target_col))
        if gv and tv is not None:
            grouped.setdefault(gv, []).append(tv)
    gnames = sorted(grouped.keys())
    if len(gnames) < 2:
        raise PipelineStageError("type_mismatch", f"Column `{group_col}` has fewer than 2 non-empty groups for `{target_col}`.")
    glists = [grouped[k] for k in gnames]
    all_zero_var = all(_sd(g) == 0.0 for g in glists)

    norm = {k: _normality_check(grouped[k]) for k in gnames}
    bf = _brown_forsythe(glists)
    all_normal = all(v.get("normal_plausible", False) for v in norm.values())
    all_n5 = all(len(g) >= 5 for g in glists)
    eq_var = bool(bf.get("equal_var_plausible", False))

    if len(gnames) == 2:
        rec_test = "welch_t_test" if (all_normal and all_n5 and not all_zero_var) else "mann_whitney_u"
    else:
        rec_test = "oneway_anova" if (all_normal and eq_var and all_n5 and not all_zero_var) else "kruskal_wallis"
    routing_reason = f"all_normal={all_normal}, equal_var={eq_var}, all_group_n>=5={all_n5}, all_zero_var={all_zero_var}"

    n_tot = sum(len(g) for g in glists)
    grand = sum(sum(g) for g in glists) / max(1, n_tot)
    ssb = sum(len(g) * (_mean(g) - grand) ** 2 for g in glists)
    ssw = sum(sum((x - _mean(g)) ** 2 for x in g) for g in glists)
    sst = ssb + ssw
    df1, df2 = len(gnames) - 1, max(1, n_tot - len(gnames))
    f_stat = (ssb / df1) / (ssw / df2) if ssw > 0 else (float("inf") if ssb > 0 else 0.0)
    p_anova = _f_p(f_stat, df1, df2)
    eta2 = (ssb / sst) if sst > 0 else 0.0

    pooled = [x for g in glists for x in g]
    rk = _ranks(pooled)
    pos, sum_t = 0, 0.0
    for g in glists:
        sum_t += (sum(rk[pos : pos + len(g)]) ** 2) / len(g)
        pos += len(g)
    h_raw = max(0.0, (12.0 / (n_tot * (n_tot + 1.0))) * sum_t - 3.0 * (n_tot + 1.0))
    counts: Dict[float, int] = {}
    for v in pooled:
        counts[v] = counts.get(v, 0) + 1
    tie_c = sum(c ** 3 - c for c in counts.values() if c > 1)
    denom = 1.0 - tie_c / max(1.0, float(n_tot ** 3 - n_tot))
    h_stat = h_raw / denom if denom > 1e-12 else h_raw
    p_kw = _chi2_sf(h_stat, df1)
    eps2 = max(0.0, (h_stat - len(gnames) + 1) / max(1.0, float(n_tot - len(gnames))))

    pairs: List[Dict[str, Any]] = []
    raw_ps: List[float] = []
    rng = random.Random(seed)
    for i in range(len(gnames)):
        for j in range(i + 1, len(gnames)):
            a, b = glists[i], glists[j]
            diff = _mean(a) - _mean(b)
            va, vb = _var(a), _var(b)
            se = math.sqrt(va / len(a) + vb / len(b))
            t_s = diff / se if se > 0 else (0.0 if diff == 0 else float("inf"))
            df_w = (
                ((va / len(a) + vb / len(b)) ** 2)
                / max(1e-12, ((va / len(a)) ** 2) / max(1, len(a) - 1) + ((vb / len(b)) ** 2) / max(1, len(b) - 1))
                if se > 0
                else max(1, len(a) + len(b) - 2)
            )
            pv = _t_p(t_s, df_w)
            sp = math.sqrt(((len(a) - 1) * va + (len(b) - 1) * vb) / max(1, len(a) + len(b) - 2))
            g_eff = (diff / sp) * (1.0 - 3.0 / max(1.0, 4.0 * (len(a) + len(b)) - 9.0)) if sp > 0 else None
            # Cliff's delta + MWU p
            wins = sum(1 for x in a for y in b if x > y)
            losses = sum(1 for x in a for y in b if x < y)
            cliffs = (wins - losses) / (len(a) * len(b))
            prk = _ranks(list(a) + list(b))
            r1 = sum(prk[: len(a)])
            u1 = r1 - len(a) * (len(a) + 1) / 2.0
            mu = len(a) * len(b) / 2.0
            var_u = len(a) * len(b) * (len(a) + len(b) + 1) / 12.0
            p_mwu = min(1.0, 2.0 * _norm_sf(max(0.0, (abs(u1 - mu) - 0.5) / math.sqrt(var_u)))) if var_u > 0 else 1.0
            boots = sorted(_mean([a[rng.randrange(len(a))] for _ in range(len(a))]) - _mean([b[rng.randrange(len(b))] for _ in range(len(b))]) for _ in range(250))
            pairs.append({
                "pair": f"{gnames[i]} vs {gnames[j]}",
                "mean_diff": round(diff, 6),
                "welch_t": round(t_s, 6) if math.isfinite(t_s) else str(t_s),
                "welch_df": round(df_w, 4),
                "ci95_analytic": [round(diff - 1.96 * se, 6), round(diff + 1.96 * se, 6)],
                "ci95_bootstrap": [round(_quantile(boots, 0.025), 6), round(_quantile(boots, 0.975), 6)],
                "hedges_g": round(g_eff, 6) if g_eff is not None else None,
                "hedges_g_magnitude": _effect_label("hedges_g", g_eff),
                "cliffs_delta": round(cliffs, 6),
                "p_raw": float(pv),
                "mwu_p_raw": float(p_mwu),
            })
            raw_ps.append(float(pv))
    holm, bh = _holm_bh(raw_ps)
    for idx_p, item in enumerate(pairs):
        item["p_holm"] = round(holm[idx_p], 8)
        item["p_bh_fdr"] = round(bh[idx_p], 8)

    group_means = {
        k: {
            "n": len(grouped[k]),
            "mean": round(_mean(grouped[k]), 6),
            "sd": round(_sd(grouped[k]), 6),
            "median": round(_quantile(sorted(grouped[k]), 0.5), 6),
            "ci95_half": round(1.96 * _sd(grouped[k]) / math.sqrt(len(grouped[k])), 6) if len(grouped[k]) >= 2 else 0.0,
        }
        for k in gnames
    }
    return {
        "group_col": group_col,
        "target_col": target_col,
        "groups": gnames,
        "group_means": group_means,
        "assumption_normality": norm,
        "assumption_variance": bf,
        "recommended_primary_test": rec_test,
        "routing_reason": routing_reason,
        "zero_variance_guard": all_zero_var,
        "anova": {
            "f_stat": round(f_stat, 6) if math.isfinite(f_stat) else str(f_stat),
            "df1": df1, "df2": df2,
            "p_value": float(p_anova),
            "eta_squared": round(eta2, 6),
            "eta_magnitude": _effect_label("eta_squared", eta2),
        },
        "kruskal_wallis": {
            "h_stat": round(h_stat, 6),
            "df": df1,
            "p_value": float(p_kw),
            "epsilon_squared": round(eps2, 6),
        },
        "post_hoc": pairs,
    }


def _corr_pair(xs: Sequence[float], ys: Sequence[float], x_col: str, y_col: str) -> Dict[str, Any]:
    n = len(xs)
    mx, my = _mean(xs), _mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx == 0.0 or syy == 0.0:
        return {"x_col": x_col, "y_col": y_col, "n": n, "zero_variance_guard": True, "pearson_r": None, "spearman_rho": None}
    r = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
    p_r = _t_p(r * math.sqrt((n - 2) / max(1e-12, 1.0 - r * r)), n - 2)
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
    p_rho = _t_p(rho * math.sqrt((n - 2) / max(1e-12, 1.0 - rho * rho)), n - 2)
    slope = sxy / sxx
    return {
        "x_col": x_col,
        "y_col": y_col,
        "n": n,
        "pearson_r": round(r, 6),
        "pearson_p": float(p_r),
        "pearson_ci95": ci_r,
        "spearman_rho": round(rho, 6),
        "spearman_p": float(p_rho),
        "slope": round(slope, 6),
        "intercept": round(my - slope * mx, 6),
        "ols_r2": round(r * r, 6),
    }


def _ols_multi(records: List[Dict[str, str]], predictor_cols: List[str], target_col: str) -> Dict[str, Any]:
    feats = predictor_cols[:20]
    X_rows: List[List[float]] = []
    y_vals: List[float] = []
    for r in records:
        yv = _to_float(r.get(target_col))
        if yv is None:
            continue
        xvec = [_to_float(r.get(fc)) for fc in feats]
        if any(v is None for v in xvec):
            continue
        X_rows.append([1.0] + [float(v) for v in xvec])  # intercept + predictors
        y_vals.append(yv)

    n = len(y_vals)
    p = len(feats)
    m = p + 1
    if n <= m + 1 or p == 0:
        return {"status": "underdetermined", "n": n, "p": p, "note": "Insufficient complete rows for multiple OLS."}

    # Normal equations (X^T X) b = X^T y, augmented with identity for inverse
    xtx = [[0.0] * m for _ in range(m)]
    xty = [0.0] * m
    for row, y in zip(X_rows, y_vals):
        for i in range(m):
            xty[i] += row[i] * y
            ri = row[i]
            for j in range(m):
                xtx[i][j] += ri * row[j]

    aug = [xtx[i][:] + [1.0 if i == j else 0.0 for j in range(m)] + [xty[i]] for i in range(m)]
    for col in range(m):
        piv = max(range(col, m), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-11:
            return {"status": "singular", "n": n, "p": p, "note": "Design matrix X^T X is singular/collinear; drop collinear predictors."}
        aug[col], aug[piv] = aug[piv], aug[col]
        div = aug[col][col]
        for k in range(len(aug[col])):
            aug[col][k] /= div
        for r in range(m):
            if r != col and aug[r][col] != 0.0:
                fac = aug[r][col]
                for k in range(len(aug[r])):
                    aug[r][k] -= fac * aug[col][k]

    beta = [aug[i][-1] for i in range(m)]
    xtx_inv = [aug[i][m : 2 * m] for i in range(m)]
    my = _mean(y_vals)
    sse = sum((y - sum(row[i] * beta[i] for i in range(m))) ** 2 for row, y in zip(X_rows, y_vals))
    sst = sum((y - my) ** 2 for y in y_vals)
    r2 = 1.0 - (sse / sst) if sst > 0 else 0.0
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - m)
    mse = sse / max(1, n - m)

    names = ["(Intercept)"] + feats
    coef_rows = []
    for i, nm in enumerate(names):
        se = math.sqrt(max(0.0, mse * xtx_inv[i][i]))
        t_s = beta[i] / se if se > 0 else 0.0
        pv = _t_p(t_s, n - m)
        coef_rows.append({
            "feature": nm,
            "coef": round(beta[i], 6),
            "se": round(se, 6),
            "t_stat": round(t_s, 4),
            "p_value": float(pv),
            "ci95": [round(beta[i] - 1.96 * se, 6), round(beta[i] + 1.96 * se, 6)],
        })

    return {
        "status": "ok",
        "target_col": target_col,
        "n": n,
        "df_model": p,
        "df_resid": n - m,
        "r2": round(r2, 6),
        "adj_r2": round(adj_r2, 6),
        "rmse": round(math.sqrt(sse / n), 6),
        "coefficients": coef_rows,
    }


def _chi_square_test(records: List[Dict[str, str]], col_a: str, col_b: str) -> Dict[str, Any]:
    counts: Dict[Tuple[str, str], int] = {}
    r_tot: Dict[str, int] = {}
    c_tot: Dict[str, int] = {}
    n = 0
    for r in records:
        va, vb = (r.get(col_a) or "").strip(), (r.get(col_b) or "").strip()
        if va and vb:
            counts[(va, vb)] = counts.get((va, vb), 0) + 1
            r_tot[va] = r_tot.get(va, 0) + 1
            c_tot[vb] = c_tot.get(vb, 0) + 1
            n += 1
    rlabs, clabs = sorted(r_tot.keys()), sorted(c_tot.keys())
    if len(rlabs) < 2 or len(clabs) < 2 or n == 0:
        return {"status": "underdetermined", "n": n, "note": "Need >=2 distinct levels in both categorical columns."}
    chi2 = 0.0
    min_exp = float("inf")
    for rl in rlabs:
        for cl in clabs:
            exp = r_tot[rl] * c_tot[cl] / n
            min_exp = min(min_exp, exp)
            obs = counts.get((rl, cl), 0)
            if exp > 0:
                chi2 += ((obs - exp) ** 2) / exp
    df = (len(rlabs) - 1) * (len(clabs) - 1)
    pv = _chi2_sf(chi2, df)
    k_min = min(len(rlabs) - 1, len(clabs) - 1)
    v_cramer = math.sqrt(chi2 / max(1.0, float(n * k_min)))
    return {
        "status": "ok",
        "col_a": col_a, "col_b": col_b, "n": n,
        "chi2": round(chi2, 6), "df": df, "p_value": float(pv),
        "cramers_v": round(v_cramer, 6),
        "cramers_v_magnitude": _effect_label("cramers_v", v_cramer),
        "min_expected_cell": round(min_exp, 4),
    }


def _stats_on_records(records: List[Dict[str, str]], num_cols: List[str], group_col: Optional[str], target_col: Optional[str], pred_cols: List[str], seed: int) -> Dict[str, Any]:
    desc: Dict[str, Any] = {}
    for nc in num_cols:
        xs = [x for x in (_to_float(r.get(nc)) for r in records) if x is not None]
        if xs:
            sxs = sorted(xs)
            m, sd = _mean(xs), _sd(xs)
            se = sd / math.sqrt(len(xs)) if len(xs) >= 2 else 0.0
            q25, med, q75 = _quantile(sxs, 0.25), _quantile(sxs, 0.50), _quantile(sxs, 0.75)
            iqr = q75 - q25
            desc[nc] = {
                "n": len(xs),
                "n_missing": len(records) - len(xs),
                "mean": round(m, 6),
                "sd": round(sd, 6),
                "se": round(se, 6),
                "ci95_mean": [round(m - 1.96 * se, 6), round(m + 1.96 * se, 6)],
                "min": round(sxs[0], 6),
                "q25": round(q25, 6),
                "median": round(med, 6),
                "q75": round(q75, 6),
                "max": round(sxs[-1], 6),
                "iqr": round(iqr, 6),
                "iqr_outliers": sum(1 for x in xs if x < q25 - 1.5 * iqr or x > q75 + 1.5 * iqr),
            }

    group_res: Dict[str, Any] = {}
    if group_col and target_col:
        try:
            group_res = _group_compare(records, group_col, target_col, seed)
        except PipelineStageError:
            group_res = {}

    corrs: List[Dict[str, Any]] = []
    if target_col:
        for nc in (pred_cols or num_cols)[:20]:
            if nc == target_col:
                continue
            xs, ys = [], []
            for r in records:
                vx, vy = _to_float(r.get(nc)), _to_float(r.get(target_col))
                if vx is not None and vy is not None:
                    xs.append(vx); ys.append(vy)
            if len(xs) >= 3:
                corrs.append(_corr_pair(xs, ys, nc, target_col))

    multi_ols = _ols_multi(records, [c for c in (pred_cols or num_cols) if c != target_col][:20], target_col) if (target_col and len(pred_cols or num_cols) >= 2) else {}

    return {
        "row_count": len(records),
        "descriptives": desc,
        "group_comparison": group_res,
        "correlations": corrs,
        "multi_ols": multi_ols,
    }


def _answer_plan_questions(plan: Dict[str, Any], records: List[Dict[str, str]], cols_avail: Set[str], seed: int) -> List[Dict[str, Any]]:
    q_results: List[Dict[str, Any]] = []
    for q in plan.get("questions") or []:
        qid = str(q.get("id") or f"Q{len(q_results) + 1}")
        qtext = str(q.get("text") or qid)
        qtype = str(q.get("type") or "descriptive").lower()
        req_cols: List[str] = []
        for k in ("group_col", "target_col", "x_col", "y_col"):
            if q.get(k):
                req_cols.append(str(q[k]))
        for c in (q.get("predictor_cols") or []):
            req_cols.append(str(c))
        missing = [c for c in req_cols if c not in cols_avail]
        if missing:
            q_results.append({
                "id": qid, "text": qtext, "type": qtype,
                "status": "skipped_missing_column",
                "reason": f"Referenced column(s) {missing} not found in dataset columns.",
                "answer": None,
            })
            continue

        try:
            if qtype == "group_compare":
                gc = _group_compare(records, str(q["group_col"]), str(q["target_col"]), seed)
                an, kw = gc["anova"], gc["kruskal_wallis"]
                rec_m = gc["recommended_primary_test"]
                p_use = an["p_value"] if rec_m in ("oneway_anova", "welch_t_test") else kw["p_value"]
                stat_sig = "统计显著 (p < 0.05)" if p_use < 0.05 else "统计不显著 (p >= 0.05)"
                prac = gc["anova"]["eta_magnitude"]
                ph0 = gc["post_hoc"][0] if gc["post_hoc"] else {}
                q_results.append({
                    "id": qid, "text": qtext, "type": qtype, "status": "ok",
                    "group_col": q["group_col"], "target_col": q["target_col"],
                    "method": rec_m,
                    "routing_reason": gc["routing_reason"],
                    "key_metrics": {"anova": an, "kruskal_wallis": kw, "group_means": gc["group_means"], "post_hoc_top": gc["post_hoc"][:6]},
                    "effect_size": {"eta_squared": an["eta_squared"], "magnitude": prac, "hedges_g_first_pair": ph0.get("hedges_g")},
                    "ci95": ph0.get("ci95_bootstrap") or ph0.get("ci95_analytic"),
                    "interpretation": f"主方法选用 {rec_m}（{gc['routing_reason']}），组间差异{stat_sig}（p={p_use:.4g}），效应量 eta^2={an['eta_squared']:.4f} 属 {prac} 实际意义。",
                })
            elif qtype == "regression":
                feats = [str(c) for c in (q.get("predictor_cols") or []) if str(c) != str(q["target_col"])]
                ols = _ols_multi(records, feats, str(q["target_col"]))
                if ols.get("status") != "ok":
                    q_results.append({"id": qid, "text": qtext, "type": qtype, "status": "failed", "reason": ols.get("note"), "answer": ols})
                else:
                    top_f = max(ols["coefficients"][1:], key=lambda c: abs(c["t_stat"])) if len(ols["coefficients"]) > 1 else ols["coefficients"][0]
                    q_results.append({
                        "id": qid, "text": qtext, "type": qtype, "status": "ok",
                        "target_col": q["target_col"], "predictor_cols": feats,
                        "method": "multi_ols",
                        "key_metrics": ols,
                        "effect_size": {"r2": ols["r2"], "adj_r2": ols["adj_r2"], "magnitude": _effect_label("r2", ols["r2"])},
                        "ci95": top_f["ci95"],
                        "interpretation": f"多元 OLS 回归（n={ols['n']}, p={ols['df_model']}）解释方差 R²={ols['r2']:.4f}（调整 R²={ols['adj_r2']:.4f}），其中 `{top_f['feature']}` 贡献最显著（t={top_f['t_stat']}, p={top_f['p_value']:.4g}），兼具统计与工程/科研预测意义。",
                    })
            elif qtype == "correlation":
                yc = str(q.get("y_col") or q.get("target_col"))
                preds = [str(c) for c in (q.get("predictor_cols") or ([q.get("x_col")] if q.get("x_col") else [])) if c and c != yc]
                clist = []
                for xc in preds[:20]:
                    xs, ys = [], []
                    for r in records:
                        vx, vy = _to_float(r.get(xc)), _to_float(r.get(yc))
                        if vx is not None and vy is not None:
                            xs.append(vx); ys.append(vy)
                    if len(xs) >= 3:
                        clist.append(_corr_pair(xs, ys, xc, yc))
                valid_c = [c for c in clist if c.get("pearson_r") is not None]
                best = max(valid_c, key=lambda c: abs(float(c["pearson_r"]))) if valid_c else {}
                q_results.append({
                    "id": qid, "text": qtext, "type": qtype, "status": "ok",
                    "y_col": yc, "correlations": clist,
                    "method": "pearson_spearman_ols",
                    "key_metrics": best,
                    "effect_size": {"pearson_r": best.get("pearson_r"), "ols_r2": best.get("ols_r2"), "spearman_rho": best.get("spearman_rho")},
                    "ci95": best.get("pearson_ci95"),
                    "interpretation": (
                        f"共检验 {len(valid_c)} 个预测变量；最强相关为 `{best.get('x_col')}` vs `{yc}`"
                        f"（r={best.get('pearson_r')}, p={best.get('pearson_p'):.4g}, 95% CI={best.get('pearson_ci95')}, Spearman rho={best.get('spearman_rho')}），需区分相关统计显著与实际预测力（R²={best.get('ols_r2')}）。"
                        if best else "有效数值配对样本不足或方差为零，无法计算相关性。"
                    ),
                })
            elif qtype == "chi_square":
                ca, cb = str(q.get("x_col") or q.get("group_col")), str(q.get("y_col") or q.get("target_col"))
                cs = _chi_square_test(records, ca, cb)
                q_results.append({
                    "id": qid, "text": qtext, "type": qtype, "status": "ok" if cs.get("status") == "ok" else "failed",
                    "method": "pearson_chi_square",
                    "key_metrics": cs,
                    "effect_size": {"cramers_v": cs.get("cramers_v"), "magnitude": cs.get("cramers_v_magnitude")},
                    "ci95": None,
                    "interpretation": f"列联表卡方检验 χ²({cs.get('df')})={cs.get('chi2')}, p={cs.get('p_value', 1.0):.4g}, Cramér's V={cs.get('cramers_v')}（{cs.get('cramers_v_magnitude')} 关联强度）。" if cs.get("status") == "ok" else str(cs.get("note")),
                })
            else:
                tc = str(q.get("target_col") or "")
                xs = [x for x in (_to_float(r.get(tc)) for r in records) if x is not None]
                if not xs:
                    q_results.append({"id": qid, "text": qtext, "type": qtype, "status": "failed", "reason": "No valid numeric values."})
                else:
                    m, sd = _mean(xs), _sd(xs)
                    se = sd / math.sqrt(len(xs))
                    q_results.append({
                        "id": qid, "text": qtext, "type": qtype, "status": "ok",
                        "method": "descriptive_summary",
                        "key_metrics": {"n": len(xs), "mean": round(m, 6), "sd": round(sd, 6)},
                        "effect_size": {"iqr": round(_quantile(sorted(xs), 0.75) - _quantile(sorted(xs), 0.25), 6)},
                        "ci95": [round(m - 1.96 * se, 6), round(m + 1.96 * se, 6)],
                        "interpretation": f"`{tc}` 有效样本 n={len(xs)}，均值 {m:.4f} ± {sd:.4f}（95% CI [{m-1.96*se:.4f}, {m+1.96*se:.4f}]）。",
                    })
        except PipelineStageError as exc:
            q_results.append({"id": qid, "text": qtext, "type": qtype, "status": "failed", "error_type": exc.error_type, "reason": exc.message})
    return q_results


def run_stage3_stats(work_dir: Path, out_dir: Path, plan_path: Optional[Path], group_col_arg: Optional[str], target_col_arg: Optional[str], seed: int) -> Dict[str, Any]:
    s1 = json.loads((work_dir / "stage1_ingest.json").read_text(encoding="utf-8"))
    s2 = json.loads((work_dir / "stage2_clean.json").read_text(encoding="utf-8"))
    if s1.get("status") != "ok" or s2.get("status") != "ok":
        raise PipelineStageError("no_input_data", "Cannot run Stage 3 without successful Stage 1 and Stage 2.")

    auto_plan = json.loads((work_dir / "auto_analysis_plan.json").read_text(encoding="utf-8"))
    active_plan = json.loads(plan_path.read_text(encoding="utf-8")) if (plan_path and plan_path.is_file()) else auto_plan
    (out_dir / "analysis_plan.json").write_text(json.dumps(active_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with Path(s2["cleaned_csv_path"]).open("r", encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f))
    dedup_records = [r for r in records if "EXACT_DUPLICATE_ROW" not in (r.get("_qc_flags") or "")]

    cols_avail = set(s1["columns"])
    g_col = group_col_arg or (active_plan.get("group_cols") or [None])[0] or (s1["categorical_columns"][0] if s1["categorical_columns"] else None)
    t_col = target_col_arg or (active_plan.get("target_cols") or [None])[0] or (s1["numeric_columns"][-1] if s1["numeric_columns"] else None)
    pred_cols = [c for c in (active_plan.get("predictor_cols") or s1["numeric_columns"]) if c != t_col][:20]

    primary = _stats_on_records(records, s1["numeric_columns"], g_col, t_col, pred_cols, seed)
    sensitivity = _stats_on_records(dedup_records, s1["numeric_columns"], g_col, t_col, pred_cols, seed) if len(dedup_records) < len(records) else None
    q_results = _answer_plan_questions(active_plan, records, cols_avail, seed)

    # Sensitivity comparison table
    sens_table: List[Dict[str, Any]] = []
    if sensitivity and t_col and t_col in primary["descriptives"]:
        full_m = primary["descriptives"][t_col]["mean"]
        ded_m = sensitivity["descriptives"].get(t_col, {}).get("mean")
        if ded_m is not None:
            sens_table.append({"metric": f"{t_col} overall mean", "full_n": len(records), "full_val": full_m, "dedup_n": len(dedup_records), "dedup_val": ded_m, "delta": round(ded_m - full_m, 6)})
        pgc, dgc = primary.get("group_comparison") or {}, sensitivity.get("group_comparison") or {}
        if pgc.get("group_means") and dgc.get("group_means"):
            for gk, gm in pgc["group_means"].items():
                dm = dgc["group_means"].get(gk, {}).get("mean")
                if dm is not None:
                    sens_table.append({"metric": f"group `{gk}` mean", "full_n": gm["n"], "full_val": gm["mean"], "dedup_n": dgc["group_means"][gk]["n"], "dedup_val": dm, "delta": round(dm - gm["mean"], 6)})
            pe, de = pgc["anova"]["eta_squared"], dgc["anova"]["eta_squared"]
            sens_table.append({"metric": "ANOVA eta^2", "full_n": len(records), "full_val": pe, "dedup_n": len(dedup_records), "dedup_val": de, "delta": round(de - pe, 6)})
        if primary.get("correlations") and sensitivity.get("correlations"):
            pc0 = max((c for c in primary["correlations"] if c.get("pearson_r") is not None), key=lambda c: abs(c["pearson_r"]), default=None)
            if pc0:
                dc0 = next((c for c in sensitivity["correlations"] if c.get("x_col") == pc0["x_col"]), None)
                if dc0 and dc0.get("pearson_r") is not None:
                    sens_table.append({"metric": f"strongest corr `{pc0['x_col']}` r", "full_n": pc0["n"], "full_val": pc0["pearson_r"], "dedup_n": dc0["n"], "dedup_val": dc0["pearson_r"], "delta": round(dc0["pearson_r"] - pc0["pearson_r"], 6)})
        if (primary.get("multi_ols") or {}).get("status") == "ok" and (sensitivity.get("multi_ols") or {}).get("status") == "ok":
            pr2, dr2 = primary["multi_ols"]["r2"], sensitivity["multi_ols"]["r2"]
            sens_table.append({"metric": "multi-OLS R^2", "full_n": primary["multi_ols"]["n"], "full_val": pr2, "dedup_n": sensitivity["multi_ols"]["n"], "dedup_val": dr2, "delta": round(dr2 - pr2, 6)})

    stage3 = {
        "stage": 3,
        "status": "ok",
        "seed": seed,
        "group_col": g_col,
        "target_col": t_col,
        "primary": primary,
        "deduplicated_sensitivity": sensitivity,
        "sensitivity_comparison": sens_table,
        "question_results": q_results,
    }
    (work_dir / "stage3_stats.json").write_text(json.dumps(stage3, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return stage3


# ---------------- STAGE 4: MULTI-FIGURE PUBLICATION VIZ ----------------
def _hex_rgb(hx: str) -> Tuple[int, int, int]:
    h = hx.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _write_png_stdlib_300dpi(png_path: Path, width: int, height: int, boxes: List[Tuple[int, int, int, int, Tuple[int, int, int]]]) -> None:
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        c = ctype + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    rows = [bytearray((255, 255, 255)) * width for _ in range(height)]
    x0, x1, y0, y1 = int(width * 0.14), int(width * 0.92), int(height * 0.14), int(height * 0.84)
    ax = bytes((31, 41, 55))
    for y in range(y0, y1 + 1):
        rows[y][x0 * 3 : (x0 + 3) * 3] = ax * 3
    for x in range(x0, x1 + 1):
        for dy in range(3):
            rows[y1 - dy][x * 3 : (x + 1) * 3] = ax
    for bx0, by0, bx1, by1, rgb in boxes:
        bx0, bx1 = max(0, min(width - 1, bx0)), max(0, min(width - 1, bx1))
        by0, by1 = max(0, min(height - 1, by0)), max(0, min(height - 1, by1))
        seg = bytes(rgb) * max(0, bx1 - bx0 + 1)
        for y in range(by0, by1 + 1):
            rows[y][bx0 * 3 : (bx1 + 1) * 3] = seg
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    phys = struct.pack(">IIB", 11811, 11811, 1)
    png_path.write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"pHYs", phys) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b""))


def _render_png_pil(png_path: Path, width: int, height: int, spec: Dict[str, Any], dpi: int) -> bool:
    if importlib.util.find_spec("PIL") is None:
        return False
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore

        img = Image.new("RGB", (width, height), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()
        ml, mr, mt, mb = 120, 60, 80, 110
        pw, ph = width - ml - mr, height - mt - mb
        draw.line([(ml, mt), (ml, mt + ph)], fill=(31, 41, 55), width=3)
        draw.line([(ml, mt + ph), (ml + pw, mt + ph)], fill=(31, 41, 55), width=3)
        draw.text((ml, 28), spec["title"][:85], fill=(17, 24, 39), font=font)
        draw.text((ml + pw // 2 - 60, height - 36), spec["x_label"][:50], fill=(31, 41, 55), font=font)
        draw.text((16, mt + ph // 2), spec["y_label"][:18], fill=(31, 41, 55), font=font)

        if spec["kind"] == "group_compare":
            gm = spec["group_means"]
            gnames = sorted(gm.keys())
            y_lo, y_hi = spec["y_lo"], spec["y_hi"]
            sy = lambda v: mt + ph - ((v - y_lo) / max(1e-9, y_hi - y_lo)) * ph
            for ti in range(5):
                yv = y_lo + ti * (y_hi - y_lo) / 4.0
                ty = sy(yv)
                draw.line([(ml, ty), (ml + pw, ty)], fill=(229, 231, 235), width=1)
                draw.text((ml - 65, ty - 6), f"{yv:.2f}", fill=(55, 65, 81), font=font)
            step = pw / max(1, len(gnames))
            for idx, k in enumerate(gnames):
                cx = ml + step * (idx + 0.5)
                col = _hex_rgb(OKABE_ITO[idx % len(OKABE_ITO)])
                ym, yt, yb = sy(gm[k]["mean"]), sy(gm[k]["mean"] + gm[k]["ci95_half"]), sy(gm[k]["mean"] - gm[k]["ci95_half"])
                draw.line([(cx, yt), (cx, yb)], fill=(31, 41, 55), width=3)
                draw.line([(cx - 10, yt), (cx + 10, yt)], fill=(31, 41, 55), width=3)
                draw.line([(cx - 10, yb), (cx + 10, yb)], fill=(31, 41, 55), width=3)
                draw.ellipse([(cx - 9, ym - 9), (cx + 9, ym + 9)], fill=col, outline=(31, 41, 55), width=2)
                draw.text((cx - 40, mt + ph + 16), f"{k} (n={gm[k]['n']})", fill=(17, 24, 39), font=font)
            draw.text((ml + pw - 220, mt + 10), "Error bars: Mean +/- 95% CI", fill=(55, 65, 81), font=font)
        else:
            xs, ys = spec["xs"], spec["ys"]
            x_lo, x_hi, y_lo, y_hi = spec["x_lo"], spec["x_hi"], spec["y_lo"], spec["y_hi"]
            sx = lambda v: ml + ((v - x_lo) / max(1e-9, x_hi - x_lo)) * pw
            sy = lambda v: mt + ph - ((v - y_lo) / max(1e-9, y_hi - y_lo)) * ph
            for ti in range(5):
                xv = x_lo + ti * (x_hi - x_lo) / 4.0
                yv = y_lo + ti * (y_hi - y_lo) / 4.0
                draw.text((sx(xv) - 18, mt + ph + 16), f"{xv:.2f}", fill=(55, 65, 81), font=font)
                draw.text((ml - 65, sy(yv) - 6), f"{yv:.2f}", fill=(55, 65, 81), font=font)
            for xv, yv in zip(xs, ys):
                px, py = sx(xv), sy(yv)
                draw.ellipse([(px - 4, py - 4), (px + 4, py + 4)], fill=_hex_rgb(OKABE_ITO[0]))
            if spec.get("fit"):
                fx, fy = spec["fit"]["x"], spec["fit"]["y"]
                draw.line([(sx(fx[0]), sy(fy[0])), (sx(fx[1]), sy(fy[1]))], fill=_hex_rgb(OKABE_ITO[1]), width=3)
        img.save(str(png_path), format="PNG", dpi=(dpi, dpi))
        return True
    except Exception:
        return False


def _render_one_figure(spec: Dict[str, Any], svg_path: Path, png_path: Path, dpi: int) -> str:
    if importlib.util.find_spec("matplotlib") is not None:
        try:
            import matplotlib  # type: ignore
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt  # type: ignore
            plt.rcParams.update({"font.size": 9.5, "svg.fonttype": "none", "pdf.fonttype": 42, "axes.spines.top": False, "axes.spines.right": False})
            fig, ax = plt.subplots(figsize=(6.8, 4.4), dpi=dpi)
            if spec["kind"] == "group_compare":
                gm = spec["group_means"]
                gnames = sorted(gm.keys())
                for idx, k in enumerate(gnames):
                    col = OKABE_ITO[idx % len(OKABE_ITO)]
                    ax.errorbar([idx], [gm[k]["mean"]], yerr=[gm[k]["ci95_half"]], fmt=MARKERS[idx % len(MARKERS)], color=col, ecolor="#1F2937", elinewidth=1.8, capsize=5, markersize=8, label=f"{k} (n={gm[k]['n']})")
                ax.set_xticks(list(range(len(gnames))))
                ax.set_xticklabels([f"{k}\n(n={gm[k]['n']})" for k in gnames])
                ax.set_title(spec["title"] + " [Mean ± 95% CI]", loc="left", fontweight="bold")
                ax.legend(frameon=False)
            else:
                ax.scatter(spec["xs"], spec["ys"], color=OKABE_ITO[0], alpha=0.65, s=26, label=f"n={len(spec['xs'])}")
                if spec.get("fit"):
                    ax.plot(spec["fit"]["x"], spec["fit"]["y"], color=OKABE_ITO[1], linewidth=2.0, label="OLS fit")
                ax.set_title(spec["title"], loc="left", fontweight="bold")
                ax.legend(frameon=False)
            ax.set_xlabel(spec["x_label"])
            ax.set_ylabel(spec["y_label"])
            ax.grid(True, linestyle="--", alpha=0.25)
            fig.tight_layout()
            fig.savefig(str(svg_path), format="svg")
            fig.savefig(str(png_path), format="png", dpi=dpi)
            plt.close(fig)
            return "matplotlib"
        except Exception:
            pass

    # Vector SVG via pure stdlib (complete axes, ticks, labels, error-bar/fit legend)
    w, h = 1200, 760
    ml, mr, mt, mb = 120, 60, 80, 110
    pw, ph = w - ml - mr, h - mt - mb
    els = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect x="0" y="0" width="100%" height="100%" fill="#FFFFFF"/>',
        f'<text x="{ml}" y="44" font-family="Arial, sans-serif" font-size="21" font-weight="bold" fill="#111827">{sax.escape(spec["title"])}</text>',
        f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ph}" stroke="#1F2937" stroke-width="2"/>',
        f'<line x1="{ml}" y1="{mt+ph}" x2="{ml+pw}" y2="{mt+ph}" stroke="#1F2937" stroke-width="2"/>',
        f'<text x="{ml + pw/2:.1f}" y="{h - 24}" text-anchor="middle" font-family="Arial, sans-serif" font-size="17" fill="#1F2937">{sax.escape(spec["x_label"])}</text>',
        f'<text x="34" y="{mt + ph/2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="17" fill="#1F2937" transform="rotate(-90 34 {mt + ph/2:.1f})">{sax.escape(spec["y_label"])}</text>',
    ]
    png_boxes: List[Tuple[int, int, int, int, Tuple[int, int, int]]] = []
    if spec["kind"] == "group_compare":
        gm = spec["group_means"]
        gnames = sorted(gm.keys())
        y_lo, y_hi = spec["y_lo"], spec["y_hi"]
        sy = lambda v: mt + ph - ((v - y_lo) / max(1e-9, y_hi - y_lo)) * ph
        for ti in range(5):
            tv = y_lo + ti * (y_hi - y_lo) / 4.0
            ty = sy(tv)
            els.append(f'<line x1="{ml}" y1="{ty:.1f}" x2="{ml+pw}" y2="{ty:.1f}" stroke="#E5E7EB" stroke-dasharray="4,4"/>')
            els.append(f'<text x="{ml-12}" y="{ty+5:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="14" fill="#374151">{tv:.2f}</text>')
        step = pw / max(1, len(gnames))
        for idx, k in enumerate(gnames):
            cx = ml + step * (idx + 0.5)
            col = OKABE_ITO[idx % len(OKABE_ITO)]
            ym, yt, yb = sy(gm[k]["mean"]), sy(gm[k]["mean"] + gm[k]["ci95_half"]), sy(gm[k]["mean"] - gm[k]["ci95_half"])
            els.append(f'<line x1="{cx:.1f}" y1="{yt:.1f}" x2="{cx:.1f}" y2="{yb:.1f}" stroke="#1F2937" stroke-width="2.5"/>')
            els.append(f'<line x1="{cx-10:.1f}" y1="{yt:.1f}" x2="{cx+10:.1f}" y2="{yt:.1f}" stroke="#1F2937" stroke-width="2.5"/>')
            els.append(f'<line x1="{cx-10:.1f}" y1="{yb:.1f}" x2="{cx+10:.1f}" y2="{yb:.1f}" stroke="#1F2937" stroke-width="2.5"/>')
            els.append(f'<circle cx="{cx:.1f}" cy="{ym:.1f}" r="9" fill="{col}" stroke="#1F2937" stroke-width="1.5"/>')
            els.append(f'<text x="{cx:.1f}" y="{mt+ph+28}" text-anchor="middle" font-family="Arial, sans-serif" font-size="15" fill="#111827">{sax.escape(k)} (n={gm[k]["n"]})</text>')
            png_boxes.append((int(cx - 18), int(yt), int(cx + 18), int(yb), _hex_rgb(col)))
        els.append(f'<text x="{ml+pw-10}" y="{mt+20}" text-anchor="end" font-family="Arial, sans-serif" font-size="14" fill="#374151">Mean ± 95% CI | Okabe-Ito colorblind-safe</text>')
    else:
        xs, ys = spec["xs"], spec["ys"]
        x_lo, x_hi, y_lo, y_hi = spec["x_lo"], spec["x_hi"], spec["y_lo"], spec["y_hi"]
        sx = lambda v: ml + ((v - x_lo) / max(1e-9, x_hi - x_lo)) * pw
        sy = lambda v: mt + ph - ((v - y_lo) / max(1e-9, y_hi - y_lo)) * ph
        for ti in range(5):
            xv, yv = x_lo + ti * (x_hi - x_lo) / 4.0, y_lo + ti * (y_hi - y_lo) / 4.0
            els.append(f'<text x="{sx(xv):.1f}" y="{mt+ph+28}" text-anchor="middle" font-family="Arial, sans-serif" font-size="14" fill="#374151">{xv:.2f}</text>')
            els.append(f'<text x="{ml-12}" y="{sy(yv)+5:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="14" fill="#374151">{yv:.2f}</text>')
        for xv, yv in zip(xs, ys):
            px, py = sx(xv), sy(yv)
            els.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{OKABE_ITO[0]}" fill-opacity="0.65"/>')
            png_boxes.append((int(px - 3), int(py - 3), int(px + 3), int(py + 3), _hex_rgb(OKABE_ITO[0])))
        if spec.get("fit"):
            fx, fy = spec["fit"]["x"], spec["fit"]["y"]
            els.append(f'<line x1="{sx(fx[0]):.1f}" y1="{sy(fy[0]):.1f}" x2="{sx(fx[1]):.1f}" y2="{sy(fy[1]):.1f}" stroke="{OKABE_ITO[1]}" stroke-width="3"/>')
        els.append(f'<text x="{ml+pw-10}" y="{mt+20}" text-anchor="end" font-family="Arial, sans-serif" font-size="14" fill="#374151">n={len(xs)} | {sax.escape(spec.get("note", "OLS fit"))}</text>')
    els.append("</svg>")
    svg_path.write_text("\n".join(els) + "\n", encoding="utf-8")

    if _render_png_pil(png_path, w, h, spec, dpi):
        return "stdlib_svg+pil_300dpi_png"
    _write_png_stdlib_300dpi(png_path, w, h, png_boxes)
    return "stdlib_svg_and_png"


def run_stage4_viz(work_dir: Path, out_dir: Path, dpi: int) -> Dict[str, Any]:
    s1 = json.loads((work_dir / "stage1_ingest.json").read_text(encoding="utf-8"))
    s2 = json.loads((work_dir / "stage2_clean.json").read_text(encoding="utf-8"))
    s3 = json.loads((work_dir / "stage3_stats.json").read_text(encoding="utf-8"))
    if s1.get("status") != "ok" or s2.get("status") != "ok" or s3.get("status") != "ok":
        raise PipelineStageError("no_input_data", "Cannot run Stage 4 because upstream stage failed.")

    with Path(s2["cleaned_csv_path"]).open("r", encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f))
    units = s1.get("column_units") or {}

    def _lbl(col: str) -> str:
        u = units.get(col)
        return f"{col} ({u})" if (u and f"({u})" not in col) else col

    figures: List[Dict[str, Any]] = []
    backend_used = "stdlib"
    ok_qs = [q for q in (s3.get("question_results") or []) if q.get("status") == "ok"]

    for q in ok_qs[:4]:
        qid = q["id"].lower()
        qt = q["type"]
        spec: Optional[Dict[str, Any]] = None
        if qt == "group_compare":
            gm = q["key_metrics"]["group_means"]
            gnames = sorted(gm.keys())
            all_y = [gm[k]["mean"] + gm[k]["ci95_half"] for k in gnames] + [gm[k]["mean"] - gm[k]["ci95_half"] for k in gnames]
            y_lo, y_hi = min(all_y), max(all_y)
            pad = max(1e-6, (y_hi - y_lo) * 0.25)
            spec = {
                "kind": "group_compare",
                "title": f"{q['id']}: {q['target_col']} by {q['group_col']} (Mean ± 95% CI)",
                "x_label": _lbl(q["group_col"]), "y_label": _lbl(q["target_col"]),
                "group_means": gm, "y_lo": y_lo - pad, "y_hi": y_hi + pad,
            }
        elif qt == "regression":
            yc = q.get("target_col")
            best = q.get("key_metrics") or {}
            coefs = best.get("coefficients") or []
            if yc and coefs:
                intercept_val = next((float(c["coef"]) for c in coefs if c["feature"] == "(Intercept)"), 0.0)
                feat_weights = [(c["feature"], float(c["coef"])) for c in coefs if c["feature"] != "(Intercept)"]
                yhats, yobs = [], []
                for r in records:
                    yv = _to_float(r.get(yc))
                    if yv is None:
                        continue
                    xvals = [_to_float(r.get(fn)) for fn, _ in feat_weights]
                    if any(v is None for v in xvals):
                        continue
                    pred_v = intercept_val + sum(float(xv) * wt for xv, (_, wt) in zip(xvals, feat_weights))
                    yhats.append(pred_v); yobs.append(yv)
                if len(yobs) >= 3:
                    lo = min(min(yhats), min(yobs))
                    hi = max(max(yhats), max(yobs))
                    pad = max(1e-6, (hi - lo) * 0.08)
                    spec = {
                        "kind": "scatter",
                        "title": f"{q['id']}: Multi-OLS Observed vs Predicted `{yc}` (n={len(yobs)})",
                        "x_label": f"Predicted {_lbl(yc)}",
                        "y_label": f"Observed {_lbl(yc)}",
                        "xs": yhats, "ys": yobs,
                        "x_lo": lo - pad, "x_hi": hi + pad, "y_lo": lo - pad, "y_hi": hi + pad,
                        "fit": {"x": [lo, hi], "y": [lo, hi]},
                        "note": f"R²={best.get('r2', 0):.3f}, adj-R²={best.get('adj_r2', 0):.3f}",
                    }
        elif qt == "correlation":
            yc = q.get("y_col") or q.get("target_col")
            best = q.get("key_metrics") or {}
            xc = best.get("x_col")
            if xc and yc:
                xs, ys = [], []
                for r in records:
                    vx, vy = _to_float(r.get(xc)), _to_float(r.get(yc))
                    if vx is not None and vy is not None:
                        xs.append(vx); ys.append(vy)
                if len(xs) >= 3:
                    x_lo, x_hi, y_lo, y_hi = min(xs), max(xs), min(ys), max(ys)
                    mx, my = _mean(xs), _mean(ys)
                    sxx = sum((x - mx) ** 2 for x in xs)
                    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
                    slp = sxy / sxx if sxx > 0 else 0.0
                    itc = my - slp * mx
                    xpad, ypad = max(1e-6, (x_hi - x_lo) * 0.08), max(1e-6, (y_hi - y_lo) * 0.1)
                    spec = {
                        "kind": "scatter",
                        "title": f"{q['id']}: {yc} vs {xc} (n={len(xs)})",
                        "x_label": _lbl(xc), "y_label": _lbl(yc),
                        "xs": xs, "ys": ys,
                        "x_lo": x_lo - xpad, "x_hi": x_hi + xpad, "y_lo": y_lo - ypad, "y_hi": y_hi + ypad,
                        "fit": {"x": [x_lo, x_hi], "y": [slp * x_lo + itc, slp * x_hi + itc]},
                        "note": f"r={best.get('pearson_r', 0):.3f}, R²={best.get('ols_r2', 0):.3f}",
                    }
        if spec is None:
            continue
        svg_f = out_dir / f"figure_{qid}_{qt}.svg"
        png_f = out_dir / f"figure_{qid}_{qt}.png"
        backend_used = _render_one_figure(spec, svg_f, png_f, dpi)
        figures.append({
            "question_id": q["id"],
            "chart_type": spec["kind"],
            "title": spec["title"],
            "svg_file": svg_f.name,
            "png_file": png_f.name,
            "svg_path": str(svg_f),
            "png_path": str(png_f),
            "backend": backend_used,
            "plotted_aggregates": spec.get("group_means") or {"n": len(spec.get("xs", [])), "x_col": spec.get("x_label"), "y_col": spec.get("y_label")},
        })

    # Copy first figure to canonical figure_main.svg / figure_main.png
    if figures:
        shutil.copyfile(figures[0]["svg_path"], out_dir / "figure_main.svg")
        shutil.copyfile(figures[0]["png_path"], out_dir / "figure_main.png")

    cap_lines = [f"# Figure Captions & Accessibility Manifest (`{s1['case_id']}`)", ""]
    for i, fg in enumerate(figures, 1):
        cap_lines.append(f"- **Figure {i} (`{fg['png_file']}` / `{fg['svg_file']}`)**: {fg['title']}. Palette: Okabe-Ito colorblind-safe. Backend: `{fg['backend']}`.")
    if not figures:
        cap_lines.append("- No plottable numeric/group relationships available for this case.")
    (out_dir / "figure_captions.md").write_text("\n".join(cap_lines) + "\n", encoding="utf-8")

    stage4 = {
        "stage": 4,
        "status": "ok",
        "backend": backend_used,
        "palette": "Okabe-Ito colorblind-safe",
        "dpi": dpi,
        "figures": figures,
        "svg_path": str(out_dir / "figure_main.svg") if figures else None,
        "png_path": str(out_dir / "figure_main.png") if figures else None,
        "plotted_summary": figures[0]["plotted_aggregates"] if figures else {},
    }
    (work_dir / "stage4_viz.json").write_text(json.dumps(stage4, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return stage4


# ---------------- STAGE 5: BACKFILLED REPORT & CONTRACT PACKAGING ----------------
def _read_stage(work_dir: Path, fname: str) -> Dict[str, Any]:
    p = work_dir / fname
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {"status": "missing"}


def run_stage5_report(work_dir: Path, out_dir: Path, repro_cmd: str) -> Dict[str, Any]:
    s1 = _read_stage(work_dir, "stage1_ingest.json")
    s2 = _read_stage(work_dir, "stage2_clean.json")
    s3 = _read_stage(work_dir, "stage3_stats.json")
    s4 = _read_stage(work_dir, "stage4_viz.json")

    stages_ok = all(st.get("status") == "ok" for st in (s1, s2, s3, s4))
    final_status = "success" if stages_ok else "partial"

    manifest: List[Dict[str, Any]] = []

    def reg_val(label: str, stage_file: str, json_path: str, val: Any) -> str:
        rendered = str(val)
        manifest.append({"label": label, "stage_file": stage_file, "json_path": json_path, "value": val, "rendered": rendered})
        return rendered

    case_id = str(s1.get("case_id") or "")
    lines = [
        f"# Multistep Scientific Data Analysis Report (`{case_id}`)",
        f"- Pipeline Final Status: **`{final_status}`**",
        "",
        "## 1. 任务与数据源（SHA-256、字段映射与跨来源对账）",
    ]
    if s1.get("status") == "ok":
        cs = s1["chosen_source"]
        lines.append(f"- 主数据源: `{cs['source_id']}` (`{cs['kind']}`, encoding=`{cs['encoding']}`, SHA-256=`{cs['sha256']}`)")
        if s1.get("dictionary_sources"):
            lines.append(f"- 识别到数据字典/说明源: {[d['file'] for d in s1['dictionary_sources']]}")
        if s1.get("cross_source_reconciliation"):
            for rc in s1["cross_source_reconciliation"]:
                lines.append(f"- 跨来源对账 `{rc['other_source']}`: 状态 **`{rc['status']}`**（行数差 `{rc['row_delta']}`，映射字段数 `{len(rc['field_mapping'])}`）")
        else:
            lines.append("- 跨来源对账: 无同构副表或仅单一数据表。")
    else:
        lines.append(f"- **Stage 1 异常**: `error_type={s1.get('error_type')}` — {s1.get('error')}（建议：{s1.get('recoverable_hint')}）")

    lines.extend(["", "## 2. 清洗与质量控制"])
    if s2.get("status") == "ok":
        r_raw = reg_val("rows_raw", "stage2_clean.json", "rows_raw", s2["rows_raw"])
        r_cln = reg_val("rows_cleaned", "stage2_clean.json", "rows_cleaned", s2["rows_cleaned"])
        r_dup = reg_val("exact_duplicate_rows_flagged", "stage2_clean.json", "exact_duplicate_rows_flagged", s2["exact_duplicate_rows_flagged"])
        lines.extend([
            f"- `rows_raw`: {r_raw}",
            f"- `rows_cleaned`: {r_cln}",
            f"- `exact_duplicate_rows_flagged`: {r_dup}",
            f"- `missing_events`: {s2['missing_events']} | `below_lod_events`: {s2['below_lod_events']} | `sentinel_events`: {s2['sentinel_events']} | `imputation_applied`: `{s2['imputation_applied']}`",
            f"- IQR 离群标记计数（仅标记不删行）: `{s2.get('outlier_flags_by_column')}`",
        ])
    else:
        lines.append(f"- Stage 2 未完成: {s2.get('error', s2.get('status'))}")

    lines.extend(["", "## 3. 描述统计表"])
    t_col = s3.get("target_col")
    desc = (s3.get("primary") or {}).get("descriptives") or {}
    if desc:
        if t_col and t_col in desc:
            t_mean = reg_val("target_mean", "stage3_stats.json", f"primary.descriptives.{t_col}.mean", desc[t_col]["mean"])
            t_sd = reg_val("target_sd", "stage3_stats.json", f"primary.descriptives.{t_col}.sd", desc[t_col]["sd"])
            lines.append(f"- 主目标列 `{t_col}`: `target_n`: {desc[t_col]['n']} | `target_mean`: {t_mean} | `target_sd`: {t_sd}")
        lines.extend([
            "| Variable | n | Missing | Mean ± SD | Median [IQR] | 95% CI | IQR Outliers |",
            "|---|---:|---:|---|---:|---|---:|",
        ])
        for vn, dv in desc.items():
            lines.append(f"| `{vn}` | {dv['n']} | {dv['n_missing']} | {dv['mean']:.4f} ± {dv['sd']:.4f} | {dv['median']:.4f} [{dv['iqr']:.4f}] | [{dv['ci95_mean'][0]:.4f}, {dv['ci95_mean'][1]:.4f}] | {dv['iqr_outliers']} |")
    else:
        lines.append("- 无可用描述统计（上游数据不足或阶段失败）。")

    lines.extend(["", "## 4. 任务问题逐条回答"])
    q_results = s3.get("question_results") or []
    for qr in q_results:
        lines.append(f"### {qr['id']}（`{qr['type']}` — 状态：`{qr['status']}`）")
        lines.append(f"- 问题：{qr['text']}")
        if qr["status"] != "ok":
            lines.append(f"- 说明：{qr.get('reason', '未执行')}")
            continue
        lines.append(f"- 方法选择与依据：`{qr.get('method')}`（{qr.get('routing_reason', '匹配变量类型')}）")
        lines.append(f"- 效应量与 95% CI：`{qr.get('effect_size')}` | 95% CI：`{qr.get('ci95')}`")
        if qr["type"] == "group_compare":
            an = qr["key_metrics"]["anova"]
            r_eta = reg_val(f"{qr['id']}_eta2", "stage3_stats.json", "primary.group_comparison.anova.eta_squared", an["eta_squared"]) if qr.get("group_col") == s3.get("group_col") else str(an["eta_squared"])
            lines.append(f"- Omnibus：ANOVA F({an['df1']},{an['df2']})={an['f_stat']}, p={an['p_value']:.4g}, eta^2={r_eta}；Kruskal-Wallis H={qr['key_metrics']['kruskal_wallis']['h_stat']}, p={qr['key_metrics']['kruskal_wallis']['p_value']:.4g}")
            lines.append("- 事后两两检验（Holm-Bonferroni / BH-FDR）：")
            for ph in qr["key_metrics"].get("post_hoc_top") or []:
                lines.append(f"  - `{ph['pair']}`: diff={ph['mean_diff']}, Hedges' g={ph['hedges_g']}, p_holm={ph['p_holm']:.4g}, p_bh={ph['p_bh_fdr']:.4g}, boot_CI={ph['ci95_bootstrap']}")
        elif qr["type"] == "regression":
            ols = qr["key_metrics"]
            r_r2 = reg_val("multi_ols_r2", "stage3_stats.json", "primary.multi_ols.r2", ols["r2"])
            lines.append(f"- 多元 OLS：n={ols['n']}, R²={r_r2}, Adjusted R²={ols['adj_r2']}, RMSE={ols['rmse']}")
            if ols.get("coefficients"):
                lines.extend(["| Feature | Coef | SE | t | p | 95% CI |", "|---|---:|---:|---:|---:|---|"])
                for cr in ols["coefficients"]:
                    lines.append(f"| `{cr['feature']}` | {cr['coef']} | {cr['se']} | {cr['t_stat']} | {cr['p_value']:.4g} | {cr['ci95']} |")
        elif qr["type"] == "correlation":
            km = qr.get("key_metrics") or {}
            lines.append(f"- 最强双变量相关：`{km.get('x_col')}` r={km.get('pearson_r')} (p={km.get('pearson_p')}), Spearman rho={km.get('spearman_rho')}, R²={km.get('ols_r2')}")
            clist = qr.get("correlations") or []
            if clist:
                lines.extend(["| Predictor | n | Pearson r (95% CI) | Pearson p | Spearman rho | OLS R² |", "|---|---:|---|---:|---:|---:|"])
                for c in clist:
                    if c.get("pearson_r") is not None:
                        lines.append(f"| `{c['x_col']}` | {c['n']} | {c['pearson_r']} {c.get('pearson_ci95')} | {c['pearson_p']:.4g} | {c['spearman_rho']} | {c['ols_r2']} |")
                    else:
                        lines.append(f"| `{c['x_col']}` | {c.get('n')} | N/A (zero variance) | N/A | N/A | N/A |")
        lines.append(f"- **解读**：{qr.get('interpretation')}")

    lines.extend(["", "## 5. 精确重复敏感性对比表"])
    stab = s3.get("sensitivity_comparison") or []
    if stab:
        lines.extend(["| Metric | Full (n) | Full Value | Dedup (n) | Dedup Value | Delta |", "|---|---:|---:|---:|---:|---:|"])
        for row in stab:
            lines.append(f"| {row['metric']} | {row['full_n']} | {row['full_val']} | {row['dedup_n']} | {row['dedup_val']} | {row['delta']} |")
    else:
        lines.append("- 源数据无精确重复行或仅单一子集。")

    lines.extend(["", "## 6. 图表清单"])
    figs = s4.get("figures") or []
    if figs:
        for fg in figs:
            lines.append(f"- `{fg['svg_file']}` + `{fg['png_file']}` (`{fg['backend']}`): {fg['title']}")
    else:
        lines.append("- 本次未生成图表。")

    uncertainty = []
    if s2.get("status") == "ok":
        uncertainty.append(f"Exact duplicate rows ({s2['exact_duplicate_rows_flagged']}) preserved in cleaned_dataset.csv and isolated in cleaned_dataset_dedup.csv with side-by-side sensitivity comparison.")
    for st_name, st_obj in (("stage1", s1), ("stage2", s2), ("stage3", s3), ("stage4", s4)):
        if st_obj.get("status") != "ok":
            uncertainty.append(f"{st_name} did not complete normally: {st_obj.get('error_type')} - {st_obj.get('error')}")
    uncertainty.append("Observational/snapshot data supports associative inference only, not causal claims without randomized design.")

    lines.extend([
        "", "## 7. 局限与需人工确认事项",
        "- " + "\n- ".join(uncertainty),
        "", "## 8. 复现命令",
        f"```bash\n{repro_cmd}\n```",
    ])
    (out_dir / "analysis_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_dir / "backfill_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "reproduce.sh").write_text(f"#!/usr/bin/env bash\nset -euo pipefail\n{repro_cmd}\n", encoding="utf-8")

    backfilled_metrics = {
        "rows_raw": s2.get("rows_raw"),
        "rows_cleaned": s2.get("rows_cleaned"),
        "exact_duplicate_rows_flagged": s2.get("exact_duplicate_rows_flagged"),
        "target_col": t_col,
        "target_n": desc.get(t_col, {}).get("n") if (t_col and t_col in desc) else None,
        "target_mean": desc.get(t_col, {}).get("mean") if (t_col and t_col in desc) else None,
        "target_sd": desc.get(t_col, {}).get("sd") if (t_col and t_col in desc) else None,
    }
    stage_ckpts = [f"stage{i}_{n}.json" for i, n in [(1, "ingest"), (2, "clean"), (3, "stats"), (4, "viz"), (5, "report_audit")] if (work_dir / f"stage{i}_{n}.json").is_file() or i == 5]

    fig_files = [fg["png_file"] for fg in figs] + [fg["svg_file"] for fg in figs]
    result_obj: Dict[str, Any] = {
        "case_id": case_id,
        "status": final_status,
        "cleaned_dataset_path": "cleaned_dataset.csv" if s2.get("status") == "ok" else None,
        "cleaned_dataset_dedup_path": "cleaned_dataset_dedup.csv" if s2.get("status") == "ok" else None,
        "figure_svg_path": "figure_main.svg" if figs else None,
        "figure_png_path": "figure_main.png" if figs else None,
        "figure_paths": fig_files,
        "analysis_report_path": "analysis_report.md",
        "backfill_manifest_path": "backfill_manifest.json",
        "reproduce_script_path": "reproduce.sh",
        "backfilled_metrics": backfilled_metrics,
        "question_results": q_results,
        "cross_source_reconciliation": s1.get("cross_source_reconciliation") or [],
        "stage_checkpoints": stage_ckpts,
        "statistical_summary": s3.get("primary") or {},
        "sensitivity_comparison": s3.get("sensitivity_comparison") or [],
        "deduplicated_sensitivity": s3.get("deduplicated_sensitivity"),
        "sources": [{"file": s1["chosen_source"]["file"], "sha256": s1["chosen_source"]["sha256"], "table": s1["chosen_source"].get("table")}] if s1.get("status") == "ok" else [],
        "uncertainty": uncertainty,
        "change_records": [f"Executed 5-stage plan-driven pipeline (status={final_status}, seed={s3.get('seed', 42)})."],
    }

    # Semantic contract field mapping
    mapping: Dict[str, str] = {}
    low_conf: List[str] = []
    for ck in s1.get("output_contract_keys") or []:
        if ck in result_obj:
            mapping[ck] = "native_field"
            continue
        low = ck.lower()
        if any(k in low for k in ("clean", "qc", "table", "dataset")):
            result_obj[ck] = result_obj["cleaned_dataset_path"]
            mapping[ck] = "semantic:cleaned_dataset_path"
        elif any(k in low for k in ("fig", "plot", "chart", "viz", "svg", "png")):
            result_obj[ck] = fig_files
            mapping[ck] = "semantic:figure_paths"
        elif any(k in low for k in ("report", "interpret", "summary_md")):
            result_obj[ck] = "analysis_report.md"
            mapping[ck] = "semantic:analysis_report_path"
        elif any(k in low for k in ("stat", "test", "result", "answer", "question", "model", "regress", "corr")):
            result_obj[ck] = q_results or result_obj["statistical_summary"]
            mapping[ck] = "semantic:question_results"
        elif any(k in low for k in ("code", "script", "repro")):
            result_obj[ck] = "reproduce.sh"
            mapping[ck] = "semantic:reproduce_script_path"
        elif any(k in low for k in ("log", "checkpoint", "audit", "stage")):
            result_obj[ck] = stage_ckpts
            mapping[ck] = "semantic:stage_checkpoints"
        else:
            result_obj[ck] = backfilled_metrics
            mapping[ck] = "fallback:backfilled_metrics"
            low_conf.append(ck)

    result_obj["contract_field_mapping"] = mapping
    result_obj["low_confidence_fields"] = low_conf
    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    stage5 = {
        "stage": 5,
        "status": "ok",
        "pipeline_status": final_status,
        "report_path": str(out_dir / "analysis_report.md"),
        "result_json_path": str(out_dir / "result.json"),
        "backfill_manifest_count": len(manifest),
        "backfilled_metrics": backfilled_metrics,
        "python_version": sys.version.split()[0],
    }
    (work_dir / "stage5_report_audit.json").write_text(json.dumps(stage5, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return stage5


def _write_failed_stage(work_dir: Path, stage_no: int, fname: str, exc: Exception) -> None:
    if isinstance(exc, PipelineStageError):
        etype, msg, hint = exc.error_type, exc.message, exc.hint
    elif isinstance(exc, (sqlite3.DatabaseError, sqlite3.OperationalError)):
        etype, msg, hint = "database_connection_failed", str(exc), "Verify SQLite file is valid and readable."
    elif isinstance(exc, PermissionError):
        etype, msg, hint = "permission_denied", str(exc), "Check read/write permissions on input/work/output paths."
    elif isinstance(exc, UnicodeDecodeError):
        etype, msg, hint = "encoding_error", str(exc), "Check CSV/TSV character encoding."
    else:
        etype, msg, hint = "type_mismatch", str(exc), "Inspect data types and schema against task.md."
    payload = {"stage": stage_no, "status": "failed", "error_type": etype, "error": msg, "recoverable_hint": hint}
    (work_dir / fname).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run or resume plan-driven 5-stage scientific data analysis pipeline (v2).")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work/pipeline")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--plan", default=None, help="Optional analysis_plan.json path")
    parser.add_argument("--resume-from", type=int, default=1, choices=[1, 2, 3, 4, 5])
    parser.add_argument("--stop-after", type=int, default=5, choices=[1, 2, 3, 4, 5])
    parser.add_argument("--table", default=None)
    parser.add_argument("--group-col", default=None)
    parser.add_argument("--target-col", default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()

    work_dir, out_dir = Path(args.work_dir), Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    plan_p = Path(args.plan) if args.plan else None

    if args.resume_from <= 1:
        try:
            run_stage1_ingest(Path(args.input_dir), work_dir, args.table, plan_p, args.group_col, args.target_col)
        except Exception as exc:
            _write_failed_stage(work_dir, 1, "stage1_ingest.json", exc)
    if args.stop_after <= 1:
        print(json.dumps({"stopped_after": 1, "status": _read_stage(work_dir, "stage1_ingest.json").get("status")}, ensure_ascii=False))
        return 0

    if args.resume_from <= 2:
        try:
            run_stage2_clean(work_dir, out_dir)
        except Exception as exc:
            _write_failed_stage(work_dir, 2, "stage2_clean.json", exc)
    if args.stop_after <= 2:
        print(json.dumps({"stopped_after": 2, "status": _read_stage(work_dir, "stage2_clean.json").get("status")}, ensure_ascii=False))
        return 0

    if args.resume_from <= 3:
        try:
            run_stage3_stats(work_dir, out_dir, plan_p, args.group_col, args.target_col, args.seed)
        except Exception as exc:
            _write_failed_stage(work_dir, 3, "stage3_stats.json", exc)
    if args.stop_after <= 3:
        print(json.dumps({"stopped_after": 3, "status": _read_stage(work_dir, "stage3_stats.json").get("status")}, ensure_ascii=False))
        return 0

    if args.resume_from <= 4:
        try:
            run_stage4_viz(work_dir, out_dir, args.dpi)
        except Exception as exc:
            _write_failed_stage(work_dir, 4, "stage4_viz.json", exc)
    if args.stop_after <= 4:
        print(json.dumps({"stopped_after": 4, "status": _read_stage(work_dir, "stage4_viz.json").get("status")}, ensure_ascii=False))
        return 0

    repro_cmd = " ".join(shlex.quote(a) for a in ([sys.executable] + sys.argv))
    try:
        s5 = run_stage5_report(work_dir, out_dir, repro_cmd)
    except Exception as exc:
        _write_failed_stage(work_dir, 5, "stage5_report_audit.json", exc)
        # Ensure minimal result.json exists even under catastrophic failure
        (out_dir / "result.json").write_text(json.dumps({"case_id": "", "status": "partial", "sources": [], "uncertainty": [str(exc)]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "partial", "error": str(exc)}, ensure_ascii=False))
        return 0

    print(json.dumps({"completed_from_stage": args.resume_from, "status": s5["pipeline_status"], "backfilled_metrics": s5["backfilled_metrics"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
