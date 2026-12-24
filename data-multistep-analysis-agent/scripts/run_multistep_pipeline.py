#!/usr/bin/env python3
"""
run_multistep_pipeline.py (v3) — Fast-start, plan-driven, fault-isolated 5-stage
scientific data analysis pipeline for data-multistep-analysis-agent (agent-6aefb2fd):
  Stage 1: Multi-source ingest (SQLite tables + CSV/TSV encodings + pure-stdlib .xlsx),
           ID/dictionary/unit extraction, SQL audit logging, cross-source reconciliation
           (numeric sums + categorical parity), and auto_analysis_plan generation
  Stage 2: Priority-ordered audited cleaning & QC (zero silent imputation, footnote/unit
           parsing, sentinel/LOD/IQR/MAD-outlier tags, dedup & outlier-trimmed snapshots)
  Stage 3: Exact t-CI assumption-checked stats (Shapiro/JB + Brown-Forsythe routing,
           one-way/Welch ANOVA + omega^2, Kruskal-Wallis, Holm/BH-FDR, multi-feature
           screening, <=20-col correlations + Spearman + Fisher CI, multiple OLS with
           model F/std_beta/VIF/p_BH, chi-square/2x2 Fisher+OR, 3-way sensitivity)
  Stage 4: Multi-figure Okabe-Ito publication SVG + 300-DPI PNG (2-panel matplotlib
           with jittered raw points, Observed-vs-Predicted + std-beta forest, scatter +
           CI band + r forest; pure-stdlib SVG + PIL/stdlib PNG fallback) + chart rationale
  Stage 5: Expanded backfilled Markdown report, list-path backfill_manifest.json,
           sql_audit_log.sql, reproduce.sh, and semantic Harbor result.json packaging
           (strictly finite JSON, zero NaN/Infinity tokens)

Supports --plan, --stop-after <1..5>, --resume-from <1..5> (auto-switching source when
plan source changed), --sync-result, and stage/question fault isolation.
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
import xml.etree.ElementTree as ET
import xml.sax.saxutils as sax
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


MISSING_STRS = {"", "na", "n/a", "null", "none", "nan", "-", "--", "missing", "未测", "缺失"}
SENTINEL_STRS = {"-999", "-9999", "9999", "99999", "-888"}
LOD_RE = re.compile(r"^(?:<\s*[\d.]+(?:e[+-]?\d+)?|<\s*lod|<\s*loq|nd|bdl|blq|n\.d\.|未检出)$", re.IGNORECASE)
DICT_NAME_RE = re.compile(r"(?:dict|codebook|schema|meta|readme)", re.IGNORECASE)
ID_NAME_RE = re.compile(r"^(?:id|row_?id|sample_?id|record_?id|index|unnamed:?\s*0|seq|no\.?)$", re.IGNORECASE)
ID_SUB_RE = re.compile(r"(?:^|_)(?:id|idx|index|seq|no)(?:$|_)", re.IGNORECASE)
TARGET_HINT_RE = re.compile(r"(?:strength|target|outcome|response|yield|score|compressive|price|label)", re.IGNORECASE)
CAT_KEYWORDS = (
    "class", "species", "group", "type", "cultivar", "category", "label",
    "treatment", "grade", "target", "variety", "origin", "cluster",
    "strata", "cohort", "batch", "arm",
)
UNIT_PAREN_RE = re.compile(r"\(([^()]+)\)")
FOOTNOTE_RE = re.compile(r"[*†‡§]+$")
TRAIL_UNIT_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s+[A-Za-zµμΩ℃°%/\^0-9·\-]{1,12}$")
CELL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")
OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
MARKERS = ["o", "s", "^", "D", "v", "P"]
HAS_SCIPY = importlib.util.find_spec("scipy") is not None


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


def _sanitize_json(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json(v) for v in obj]
    if isinstance(obj, tuple):
        return [_sanitize_json(v) for v in obj]
    return obj


def _write_json(path: Path, obj: Any, indent: Optional[int] = 2) -> None:
    clean = _sanitize_json(obj)
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=indent, allow_nan=False) + "\n", encoding="utf-8")


def _fmt_num(v: Any, spec: str = ".4g") -> str:
    if v is None:
        return "N/A"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        if not math.isfinite(float(v)):
            return "N/A"
        return format(float(v), spec)
    return str(v)


def _fmt_ci(ci: Any, spec: str = ".4f") -> str:
    if not isinstance(ci, (list, tuple)) or len(ci) != 2:
        return "N/A"
    return f"[{_fmt_num(ci[0], spec)}, {_fmt_num(ci[1], spec)}]"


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


def _extract_contract_schema(case_data: Dict[str, Any]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        props = oc.get("properties") or oc.get("fields")
        if isinstance(props, dict):
            for k, v in props.items():
                if isinstance(v, dict) and isinstance(v.get("type"), str):
                    out[k] = v["type"].lower()
    return out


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
    s = FOOTNOTE_RE.sub("", s).strip()
    s = s.replace(",", "")
    if s.lower() in MISSING_STRS or s.lower() in SENTINEL_STRS or LOD_RE.match(s):
        return None
    m_unit = TRAIL_UNIT_RE.match(s)
    if m_unit:
        s = m_unit.group(1)
    try:
        x = float(s)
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


def _col_letters_to_idx(letters: str) -> int:
    idx = 0
    for ch in letters.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _read_xlsx_sheets(xlsx_path: Path) -> List[Tuple[str, List[str], List[List[str]]]]:
    sheets: List[Tuple[str, List[str], List[List[str]]]] = []
    with zipfile.ZipFile(str(xlsx_path), "r") as zf:
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root:
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = [el.text or "" for el in si.iter() if (el.tag.endswith("}t") or el.tag == "t")]
                    shared.append("".join(parts))

        rid_to_target: Dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rels_root:
                rid = rel.attrib.get("Id")
                tgt = rel.attrib.get("Target", "")
                if rid and tgt:
                    tgt_clean = tgt.lstrip("/")
                    if not tgt_clean.startswith("xl/"):
                        tgt_clean = "xl/" + tgt_clean
                    rid_to_target[rid] = tgt_clean

        sheet_specs: List[Tuple[str, str]] = []
        if "xl/workbook.xml" in names:
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            for el in wb_root.iter():
                if el.tag.endswith("}sheet") or el.tag == "sheet":
                    sname = el.attrib.get("name", f"Sheet{len(sheet_specs) + 1}")
                    rid = ""
                    for ak, av in el.attrib.items():
                        if ak.endswith("}id") or ak == "r:id":
                            rid = av
                            break
                    tgt = rid_to_target.get(rid, f"xl/worksheets/sheet{len(sheet_specs) + 1}.xml")
                    sheet_specs.append((sname, tgt))
        if not sheet_specs:
            for nm in sorted(names):
                if nm.startswith("xl/worksheets/sheet") and nm.endswith(".xml"):
                    sheet_specs.append((Path(nm).stem, nm))

        for sname, tgt in sheet_specs:
            if tgt not in names:
                continue
            ws_root = ET.fromstring(zf.read(tgt))
            row_dicts: List[Dict[int, str]] = []
            max_col = -1
            for row_el in ws_root.iter():
                if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                    continue
                rmap: Dict[int, str] = {}
                cur_c = 0
                for c_el in row_el:
                    if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                        continue
                    ref = c_el.attrib.get("r", "")
                    m = CELL_REF_RE.match(ref)
                    if m:
                        cidx = _col_letters_to_idx(m.group(1))
                        cur_c = cidx + 1
                    else:
                        cidx = cur_c
                        cur_c += 1
                    ctype = c_el.attrib.get("t", "")
                    val_str = ""
                    if ctype == "inlineStr":
                        val_str = "".join(el.text or "" for el in c_el.iter() if el.tag.endswith("}t") or el.tag == "t")
                    else:
                        v_el = next((ch for ch in c_el if ch.tag.endswith("}v") or ch.tag == "v"), None)
                        if v_el is not None and v_el.text is not None:
                            raw_t = v_el.text
                            if ctype == "s":
                                try:
                                    val_str = shared[int(raw_t)]
                                except (ValueError, IndexError):
                                    val_str = raw_t
                            elif ctype == "b":
                                val_str = "TRUE" if raw_t == "1" else "FALSE"
                            else:
                                val_str = raw_t
                    if val_str != "":
                        rmap[cidx] = val_str.strip()
                        max_col = max(max_col, cidx)
                if any(v != "" for v in rmap.values()):
                    row_dicts.append(rmap)
            if not row_dicts or max_col < 0:
                sheets.append((sname, [], []))
                continue
            ncols = max_col + 1
            header = [row_dicts[0].get(i, f"col_{i + 1}").strip() or f"col_{i + 1}" for i in range(ncols)]
            # Trim completely empty trailing header columns if no data uses them
            while ncols > 0 and header[ncols - 1].startswith("col_") and all(ncols - 1 not in rd for rd in row_dicts[1:]):
                ncols -= 1
            header = header[:ncols]
            rows = [[rd.get(i, "") for i in range(ncols)] for rd in row_dicts[1:]]
            sheets.append((sname, header, rows))
    return sheets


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
    if HAS_SCIPY:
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
    if HAS_SCIPY:
        try:
            from scipy import stats as sp_stats  # type: ignore
            return float(2.0 * sp_stats.t.sf(abs(t_stat), max(1.0, df)))
        except Exception:
            pass
    a, d = abs(t_stat), max(1.0, df)
    z = a * (1.0 - 1.0 / (4.0 * d)) / math.sqrt(1.0 + (a * a) / (2.0 * d))
    return max(0.0, min(1.0, 2.0 * _norm_sf(z)))


def _t_ppf_975(df: float) -> float:
    d = max(1.0, float(df))
    if HAS_SCIPY:
        try:
            from scipy import stats as sp_stats  # type: ignore
            return float(sp_stats.t.ppf(0.975, d))
        except Exception:
            pass
    lo, hi = 1.9, 13.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if _t_p(mid, d) > 0.05:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _f_p(f_stat: float, df1: float, df2: float) -> float:
    if f_stat <= 0.0:
        return 1.0
    if not math.isfinite(f_stat):
        return 0.0
    if HAS_SCIPY:
        try:
            from scipy import stats as sp_stats  # type: ignore
            return float(sp_stats.f.sf(f_stat, max(1.0, df1), max(1.0, df2)))
        except Exception:
            pass
    a1, a2 = 2.0 / (9.0 * max(1.0, df1)), 2.0 / (9.0 * max(1.0, df2))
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
    if metric in ("eta_squared", "omega_squared", "eps_squared", "r2", "ols_r2"):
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
        clow = c.strip().lower()
        raw_vals = [r[idx].strip() if idx < len(r) else "" for r in rows]
        non_null = [v for v in raw_vals if v.lower() not in MISSING_STRS]
        null_counts[c] = len(rows) - len(non_null)
        nums = [x for x in (_to_float(v) for v in non_null) if x is not None]
        distinct = sorted(set(non_null))
        is_num = len(non_null) > 0 and (len(nums) / len(non_null) >= 0.80)

        # ID column detection (excluded from numeric & categorical analyses)
        is_seq_id = False
        if is_num and len(nums) == len(rows) and len(rows) >= 10 and ID_SUB_RE.search(clow):
            ints = [int(round(x)) for x in nums]
            if all(abs(x - round(x)) < 1e-9 for x in nums):
                if ints == list(range(len(rows))) or ints == list(range(1, len(rows) + 1)):
                    is_seq_id = True
        is_id = bool(ID_NAME_RE.match(clow)) or is_seq_id
        if is_id:
            roles[c] = "id"
            continue

        is_cat_kw = (clow == "y") or any(k in clow for k in CAT_KEYWORDS)
        is_cat = (not is_num and 2 <= len(distinct) <= 12) or (
            is_num
            and 2 <= len(distinct) <= 10
            and all(abs(x - round(x)) < 1e-9 for x in nums)
            and is_cat_kw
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


def _pick_default_target(num_cols: List[str]) -> Optional[str]:
    if not num_cols:
        return None
    for c in num_cols:
        if TARGET_HINT_RE.search(c):
            return c
    return num_cols[-1]


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


# ---------------- STAGE 1: MULTI-SOURCE INGEST ----------------
def run_stage1_ingest(
    input_dir: Path,
    work_dir: Path,
    table_arg: Optional[str],
    plan_path: Optional[Path],
    group_col_arg: Optional[str],
    target_col_arg: Optional[str],
) -> Dict[str, Any]:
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
    sql_queries: List[str] = []
    raw_rows_cache: Dict[str, Tuple[List[str], List[List[str]]]] = {}

    db_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".db", ".sqlite", ".sqlite3"})
    csv_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".csv", ".tsv"})
    xlsx_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".xlsx")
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
            q_tables = "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
            sql_queries.append(f"-- [{rel}]\n{q_tables}")
            cur.execute(q_tables)
            tnames = [r[0] for r in cur.fetchall()]
            for tname in tnames:
                qt = _quote_ident(tname)
                q_info = f"PRAGMA table_info({qt});"
                q_cnt = f"SELECT COUNT(*) FROM {qt};"
                q_all = f"SELECT * FROM {qt};"
                sql_queries.extend([q_info, q_cnt, q_all])
                cur.execute(q_info)
                cols = [r[1] for r in cur.fetchall()]
                cur.execute(q_cnt)
                _ = cur.fetchone()
                cur.execute(q_all)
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

    for xf in xlsx_files:
        rel = str(xf.relative_to(input_dir)).replace("\\", "/")
        try:
            for sname, cols, rows in _read_xlsx_sheets(xf):
                sid = f"{rel}::{sname}"
                is_dict = bool(DICT_NAME_RE.search(sname) or DICT_NAME_RE.search(xf.name))
                num_c, cat_c, roles, null_c = _infer_roles(cols, rows)
                norm_cols = [_norm_col(c) for c in cols]
                units = {c: _extract_unit(c) for c in cols if _extract_unit(c)}
                meta = {
                    "source_id": sid,
                    "kind": "xlsx",
                    "file": rel,
                    "table": sname,
                    "path": str(xf.resolve()),
                    "sha256": raw_checksums.get(rel, ""),
                    "encoding": "xlsx-ooxml-utf8",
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
            source_errors.append({"file": rel, "error_type": "encoding_error", "error": f"XLSX parse failed: {exc}"})

    if not all_sources:
        if source_errors:
            err0 = source_errors[0]
            raise PipelineStageError(err0["error_type"], f"Failed to load data sources: {err0['error']}", "Verify database file integrity or file encoding.")
        raise PipelineStageError("no_input_data", "No SQLite tables, CSV/TSV, or XLSX data sources found in input directory.")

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
        chosen = max(non_empty, key=lambda s: (s["row_count"], 1 if s["kind"] == "sqlite" else (0.5 if s["kind"] == "xlsx" else 0)))

    cols, rows = raw_rows_cache[chosen["source_id"]]

    # Cross-source reconciliation (overlap >= 0.75 of min column count, numeric sums + categorical parity)
    reconciliations: List[Dict[str, Any]] = []
    prim_norm_map = {_norm_col(c): c for c in cols}
    prim_norms = set(prim_norm_map.keys())
    for other in non_empty:
        if other["source_id"] == chosen["source_id"]:
            continue
        other_cols, other_rows = raw_rows_cache[other["source_id"]]
        oth_norm_map = {_norm_col(c): c for c in other_cols}
        oth_norms = set(oth_norm_map.keys())
        overlap = prim_norms & oth_norms
        ratio = len(overlap) / max(1, min(len(prim_norms), len(oth_norms)))
        if ratio >= 0.75:
            fmap = {prim_norm_map[n]: oth_norm_map[n] for n in sorted(overlap)}
            prim_only = sorted(prim_norm_map[n] for n in (prim_norms - oth_norms))
            oth_only = sorted(oth_norm_map[n] for n in (oth_norms - prim_norms))
            row_delta = len(other_rows) - len(rows)
            p_idx = {c: i for i, c in enumerate(cols)}
            o_idx = {c: i for i, c in enumerate(other_cols)}
            sum_diffs: Dict[str, Any] = {}
            cat_parity: Dict[str, Any] = {}
            all_match = True
            for pc, oc in fmap.items():
                if pc in chosen["numeric_columns"]:
                    sp = sum(v for v in (_to_float(r[p_idx[pc]]) for r in rows) if v is not None)
                    so = sum(v for v in (_to_float(r[o_idx[oc]]) for r in other_rows) if v is not None)
                    rel_d = abs(so - sp) / max(1.0, abs(sp), abs(so))
                    sum_diffs[pc] = {"primary_sum": round(sp, 6), "other_sum": round(so, 6), "rel_diff": round(rel_d, 8)}
                    if rel_d > 1e-6:
                        all_match = False
                elif pc in chosen["categorical_columns"]:
                    cp: Dict[str, int] = {}
                    co: Dict[str, int] = {}
                    for r in rows:
                        kv = r[p_idx[pc]].strip()
                        cp[kv] = cp.get(kv, 0) + 1
                    for r in other_rows:
                        kv = r[o_idx[oc]].strip()
                        co[kv] = co.get(kv, 0) + 1
                    match = (cp == co)
                    cat_parity[pc] = {"primary_counts": cp, "other_counts": co, "match": match}
                    if not match:
                        all_match = False
            reconciliations.append({
                "other_source": other["source_id"],
                "overlap_ratio": round(ratio, 4),
                "field_mapping": fmap,
                "primary_only_cols": prim_only,
                "other_only_cols": oth_only,
                "row_count_primary": len(rows),
                "row_count_other": len(other_rows),
                "row_delta": row_delta,
                "numeric_sum_checks": sum_diffs,
                "categorical_parity": cat_parity,
                "status": "consistent" if (row_delta == 0 and all_match and not prim_only and not oth_only) else "mismatch",
            })

    # Choose default group / target columns
    hints = {k: case_data[k] for k in ("group_col", "target_col", "outcome_col", "x_col", "table", "title") if k in case_data}
    g_cols = [group_col_arg] if (group_col_arg and group_col_arg in cols) else (
        [hints["group_col"]] if (hints.get("group_col") in cols) else list(chosen["categorical_columns"])
    )
    t_cand = target_col_arg or hints.get("target_col") or hints.get("outcome_col")
    if t_cand and t_cand in cols:
        t_cols = [t_cand]
    else:
        dt = _pick_default_target(chosen["numeric_columns"])
        t_cols = [dt] if dt else []
    pred_cols = [c for c in chosen["numeric_columns"] if c not in t_cols]

    # Execute & log real SQL group-summary verification query when primary source is SQLite
    if chosen["kind"] == "sqlite" and g_cols and t_cols:
        try:
            conn = sqlite3.connect(f"file:{chosen['path']}?mode=ro", uri=True)
            cur = conn.cursor()
            q_grp = f"SELECT {_quote_ident(g_cols[0])}, COUNT(*), AVG({_quote_ident(t_cols[0])}) FROM {_quote_ident(chosen['table'])} GROUP BY {_quote_ident(g_cols[0])};"
            cur.execute(q_grp)
            _ = cur.fetchall()
            sql_queries.append(f"-- Group summary verification on primary source\n{q_grp}")
            conn.close()
        except Exception:
            pass

    questions: List[Dict[str, Any]] = []
    qid = 1
    for gc in g_cols[:2]:
        for tc in t_cols[:2]:
            questions.append({
                "id": f"Q{qid}",
                "text": f"Compare `{tc}` across `{gc}` groups with assumption checks, omnibus & pairwise post-hoc tests, effect size, and exact t-95% CI.",
                "type": "group_compare",
                "group_col": gc,
                "target_col": tc,
            })
            qid += 1
    if len(pred_cols) >= 2 and t_cols:
        questions.append({
            "id": f"Q{qid}",
            "text": f"Fit multiple linear regression predicting `{t_cols[0]}` from {len(pred_cols[:20])} numeric predictors and report F-test, R², adjusted R², std beta, p_BH, and VIF.",
            "type": "regression",
            "target_col": t_cols[0],
            "predictor_cols": pred_cols[:20],
        })
        qid += 1
    if len(pred_cols) >= 1 and t_cols:
        questions.append({
            "id": f"Q{qid}",
            "text": f"Evaluate bivariate correlations (Pearson r, Fisher 95% CI, Spearman rho, OLS R²) between predictors and `{t_cols[0]}`.",
            "type": "correlation",
            "x_col": pred_cols[0],
            "y_col": t_cols[0],
            "predictor_cols": pred_cols[:20],
        })
        qid += 1
    if not questions and chosen["numeric_columns"]:
        questions.append({
            "id": f"Q{qid}",
            "text": f"Summarize descriptive distribution and IQR/MAD outliers for numeric variables ({chosen['numeric_columns'][:6]}).",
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
    _write_json(work_dir / "auto_analysis_plan.json", auto_plan)

    stage1 = {
        "stage": 1,
        "status": "ok",
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "output_contract_keys": _extract_contract_keys(case_data),
        "output_contract_schema": _extract_contract_schema(case_data),
        "raw_checksums": raw_checksums,
        "chosen_source": chosen,
        "all_sources": [{k: v for k, v in s.items() if k != "excerpt"} for s in all_sources],
        "dictionary_sources": dictionary_sources,
        "source_errors": source_errors,
        "sql_queries": sql_queries,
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
    _write_json(work_dir / "stage1_ingest.json", stage1)
    _write_json(work_dir / "staged_rows.json", {"columns": cols, "rows": rows}, indent=None)

    digest_lines = [
        f"# Stage 1 Ingest & Multi-Source Alignment Digest (`{stage1['case_id']}`)",
        f"- Primary Source: `{chosen['source_id']}` (`{chosen['kind']}`, enc=`{chosen['encoding']}`, rows=`{len(rows)}`, exact_dups=`{chosen['exact_duplicate_rows']}`)",
        f"- Default Target: `{t_cols[0] if t_cols else '-'}` | Default Group: `{g_cols[0] if g_cols else '-'}`",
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

    # Compute IQR and MAD bounds per numeric column (flag-only, never delete raw)
    iqr_bounds: Dict[str, Tuple[float, float]] = {}
    mad_stats: Dict[str, Tuple[float, float]] = {}
    for idx, c in enumerate(cols):
        if c not in num_set:
            continue
        vals = sorted(x for x in (_to_float(r[idx] if idx < len(r) else "") for r in rows) if x is not None)
        if len(vals) >= 4:
            q25, med, q75 = _quantile(vals, 0.25), _quantile(vals, 0.5), _quantile(vals, 0.75)
            iqr = q75 - q25
            if iqr > 0:
                iqr_bounds[c] = (q25 - 1.5 * iqr, q75 + 1.5 * iqr)
            abs_devs = sorted(abs(x - med) for x in vals)
            mad = _quantile(abs_devs, 0.5)
            if mad > 0:
                mad_stats[c] = (med, mad)

    cleaning_rules = [
        {"priority": 1, "rule_id": "R1_WHITESPACE_BOM", "action": "strip_bom_collapse_whitespace", "description": "Strip UTF-8 BOM and collapse repeated internal whitespace without altering semantic tokens."},
        {"priority": 2, "rule_id": "R2_MISSING_TOKENS", "action": "preserve_empty_flag_MISSING", "tokens": sorted(MISSING_STRS), "description": "Convert explicit missing tokens to empty string and tag <col>:MISSING; zero silent imputation."},
        {"priority": 3, "rule_id": "R3_BELOW_LOD", "action": "preserve_empty_flag_BELOW_LOD", "pattern": LOD_RE.pattern, "description": "Separate detection-limit tokens (<LOD, ND, BDL) from true zero and tag <col>:BELOW_LOD(...)."},
        {"priority": 4, "rule_id": "R4_SENTINEL_CODES", "action": "preserve_empty_flag_SENTINEL", "tokens": sorted(SENTINEL_STRS), "description": "Exclude placeholder sentinel codes (-999, 9999) from numeric stats and tag <col>:SENTINEL(...)."},
        {"priority": 5, "rule_id": "R5_NUMERIC_FOOTNOTE_UNIT", "action": "strip_commas_footnotes_trailing_units", "description": "Parse thousands commas, footnote markers (*, †, ‡, §), and simple trailing unit suffixes preceded by whitespace."},
        {"priority": 6, "rule_id": "R6_OUTLIER_FLAGGING", "action": "flag_only_no_deletion", "methods": ["Tukey 1.5*IQR", "Modified Z-score |0.6745*(x-med)/MAD| > 3.5"], "description": "Tag OUTLIER_IQR(<col>) and OUTLIER_MAD(<col>); keep rows intact in cleaned_dataset.csv and isolate in cleaned_dataset_no_outliers.csv."},
        {"priority": 7, "rule_id": "R7_EXACT_DUPLICATES", "action": "flag_only_dual_snapshot", "description": "Tag EXACT_DUPLICATE_ROW; preserve full rows in cleaned_dataset.csv and deduplicated rows in cleaned_dataset_dedup.csv for sensitivity comparison."},
    ]

    cleaned_rows: List[Dict[str, str]] = []
    dedup_rows: List[Dict[str, str]] = []
    no_outlier_rows: List[Dict[str, str]] = []
    missing_events = sentinel_events = lod_events = 0
    outlier_iqr_by_col: Dict[str, int] = {c: 0 for c in s1["numeric_columns"]}
    outlier_mad_by_col: Dict[str, int] = {c: 0 for c in s1["numeric_columns"]}
    seen_sigs: Set[Tuple[str, ...]] = set()
    exact_dups = 0
    rows_with_iqr_outlier = 0

    for r in rows:
        rec: Dict[str, str] = {}
        flags: List[str] = []
        has_iqr_out = False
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
                    else:
                        if c in iqr_bounds and (fv < iqr_bounds[c][0] or fv > iqr_bounds[c][1]):
                            outlier_iqr_by_col[c] += 1
                            flags.append(f"OUTLIER_IQR({c})")
                            has_iqr_out = True
                        if c in mad_stats:
                            med_c, mad_c = mad_stats[c]
                            if abs(0.6745 * (fv - med_c) / mad_c) > 3.5:
                                outlier_mad_by_col[c] += 1
                                flags.append(f"OUTLIER_MAD({c})")
            else:
                rec[c] = val
        sig = tuple(rec[c] for c in cols)
        is_dup = sig in seen_sigs
        if is_dup:
            exact_dups += 1
            flags.append("EXACT_DUPLICATE_ROW")
        else:
            seen_sigs.add(sig)
        if has_iqr_out:
            rows_with_iqr_outlier += 1
        rec["_qc_flags"] = "; ".join(flags) if flags else "OK"
        cleaned_rows.append(rec)
        if not is_dup:
            dedup_rows.append(rec)
        if not has_iqr_out:
            no_outlier_rows.append(rec)

    fieldnames = cols + ["_qc_flags"]
    cleaned_csv = out_dir / "cleaned_dataset.csv"
    with cleaned_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(cleaned_rows)

    dedup_csv = out_dir / "cleaned_dataset_dedup.csv"
    with dedup_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(dedup_rows)

    no_out_csv = out_dir / "cleaned_dataset_no_outliers.csv"
    with no_out_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(no_outlier_rows)

    rules_json = out_dir / "cleaning_rules.json"
    _write_json(rules_json, {"rules": cleaning_rules, "imputation_applied": False, "rows_raw": len(rows), "rows_cleaned": len(cleaned_rows)})

    missing_by_col = {c: sum(1 for r in cleaned_rows if r[c] == "") for c in cols}
    stage2 = {
        "stage": 2,
        "status": "ok",
        "cleaned_csv_path": str(cleaned_csv),
        "dedup_csv_path": str(dedup_csv),
        "no_outliers_csv_path": str(no_out_csv),
        "cleaning_rules_path": str(rules_json),
        "cleaning_rules": cleaning_rules,
        "rows_raw": len(rows),
        "rows_cleaned": len(cleaned_rows),
        "rows_dedup": len(dedup_rows),
        "rows_no_outliers": len(no_outlier_rows),
        "rows_with_iqr_outlier": rows_with_iqr_outlier,
        "exact_duplicate_rows_flagged": exact_dups,
        "missing_events": missing_events,
        "sentinel_events": sentinel_events,
        "below_lod_events": lod_events,
        "imputation_applied": False,
        "missing_by_column": missing_by_col,
        "outlier_flags_by_column": outlier_iqr_by_col,
        "outlier_mad_flags_by_column": outlier_mad_by_col,
    }
    _write_json(work_dir / "stage2_clean.json", stage2)
    return stage2


# ---------------- STAGE 3: STATISTICAL ENGINE ----------------
def _brown_forsythe(groups: List[Sequence[float]]) -> Dict[str, Any]:
    valid = [g for g in groups if len(g) >= 2]
    if len(valid) < 2:
        return {"method": "insufficient_groups", "p_value": None, "equal_var_plausible": False}
    if HAS_SCIPY:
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


def _welch_anova(glists: List[Sequence[float]]) -> Dict[str, Any]:
    k = len(glists)
    if k < 2 or any(len(g) < 2 for g in glists):
        return {"status": "underdetermined", "f_stat": None, "df1": None, "df2": None, "p_value": None}
    ns = [len(g) for g in glists]
    ms = [_mean(g) for g in glists]
    vs = [_var(g) for g in glists]
    if any(v <= 0.0 for v in vs):
        return {"status": "zero_variance_group", "f_stat": None, "df1": k - 1, "df2": None, "p_value": None}
    ws = [n / v for n, v in zip(ns, vs)]
    w_sum = sum(ws)
    x_bar_w = sum(w * m for w, m in zip(ws, ms)) / w_sum
    num = sum(w * (m - x_bar_w) ** 2 for w, m in zip(ws, ms)) / (k - 1)
    lam = (3.0 / (k * k - 1.0)) * sum(((1.0 - w / w_sum) ** 2) / (n - 1) for w, n in zip(ws, ns))
    den = 1.0 + (2.0 * (k - 2.0) / 3.0) * lam
    f_stat = num / max(1e-15, den)
    df1 = float(k - 1)
    df2 = (1.0 / lam) if lam > 1e-15 else float(sum(ns) - k)
    pv = _f_p(f_stat, df1, df2)
    return {"status": "ok", "f_stat": round(f_stat, 6), "df1": int(k - 1), "df2": round(df2, 4), "p_value": float(pv)}


def _normality_check(xs: Sequence[float]) -> Dict[str, Any]:
    n = len(xs)
    if n < 3:
        return {"method": "insufficient_n", "n": n, "p_value": None, "normal_plausible": False}
    sd = _sd(xs)
    if sd == 0.0:
        return {"method": "zero_variance", "n": n, "p_value": 0.0, "normal_plausible": False}
    if HAS_SCIPY and n <= 5000:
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

    n_tot = sum(len(g) for g in glists)
    grand = sum(sum(g) for g in glists) / max(1, n_tot)
    ssb = sum(len(g) * (_mean(g) - grand) ** 2 for g in glists)
    ssw = sum(sum((x - _mean(g)) ** 2 for x in g) for g in glists)
    sst = ssb + ssw
    k = len(gnames)
    df1, df2 = k - 1, max(1, n_tot - k)
    msw = ssw / df2
    f_stat = (ssb / df1) / msw if msw > 0 else (None if ssb > 0 else 0.0)
    p_anova = _f_p(f_stat, df1, df2) if f_stat is not None else 0.0
    eta2 = (ssb / sst) if sst > 0 else 0.0
    omega2 = max(0.0, (ssb - df1 * msw) / (sst + msw)) if (sst + msw) > 0 else 0.0
    w_anova = _welch_anova(glists) if k >= 3 else {"status": "not_applicable"}

    if k == 2:
        rec_test = "welch_t_test" if (all_normal and all_n5 and not all_zero_var) else "mann_whitney_u"
    else:
        if all_normal and all_n5 and not all_zero_var:
            if eq_var:
                rec_test = "oneway_anova"
            elif w_anova.get("status") == "ok":
                rec_test = "welch_anova"
            else:
                rec_test = "kruskal_wallis"
        else:
            rec_test = "kruskal_wallis"
    routing_reason = f"all_normal={all_normal}, equal_var={eq_var}, all_group_n>=5={all_n5}, all_zero_var={all_zero_var}"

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
    eps2 = max(0.0, (h_stat - k + 1) / max(1.0, float(n_tot - k)))

    pairs: List[Dict[str, Any]] = []
    raw_ps: List[float] = []
    mwu_ps: List[float] = []
    rng = random.Random(seed)
    for i in range(k):
        for j in range(i + 1, k):
            a, b = glists[i], glists[j]
            diff = _mean(a) - _mean(b)
            va, vb = _var(a), _var(b)
            se = math.sqrt(va / len(a) + vb / len(b))
            t_s = diff / se if se > 0 else (0.0 if diff == 0 else None)
            df_w = (
                ((va / len(a) + vb / len(b)) ** 2)
                / max(1e-12, ((va / len(a)) ** 2) / max(1, len(a) - 1) + ((vb / len(b)) ** 2) / max(1, len(b) - 1))
                if se > 0
                else max(1, len(a) + len(b) - 2)
            )
            t_crit = _t_ppf_975(df_w)
            pv = _t_p(t_s, df_w) if t_s is not None else 0.0
            sp = math.sqrt(((len(a) - 1) * va + (len(b) - 1) * vb) / max(1, len(a) + len(b) - 2))
            g_eff = (diff / sp) * (1.0 - 3.0 / max(1.0, 4.0 * (len(a) + len(b)) - 9.0)) if sp > 0 else None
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
                "welch_t": round(t_s, 6) if t_s is not None else None,
                "welch_df": round(df_w, 4),
                "t_crit_975": round(t_crit, 4),
                "ci95_analytic": [round(diff - t_crit * se, 6), round(diff + t_crit * se, 6)],
                "ci95_bootstrap": [round(_quantile(boots, 0.025), 6), round(_quantile(boots, 0.975), 6)],
                "hedges_g": round(g_eff, 6) if g_eff is not None else None,
                "hedges_g_magnitude": _effect_label("hedges_g", g_eff),
                "cliffs_delta": round(cliffs, 6),
                "p_raw": float(pv),
                "mwu_p_raw": float(p_mwu),
            })
            raw_ps.append(float(pv))
            mwu_ps.append(float(p_mwu))
    holm, bh = _holm_bh(raw_ps)
    mwu_holm, mwu_bh = _holm_bh(mwu_ps)
    for idx_p, item in enumerate(pairs):
        item["p_holm"] = round(holm[idx_p], 8)
        item["p_bh_fdr"] = round(bh[idx_p], 8)
        item["mwu_p_holm"] = round(mwu_holm[idx_p], 8)
        item["mwu_p_bh_fdr"] = round(mwu_bh[idx_p], 8)

    group_means = {
        gk: {
            "n": len(grouped[gk]),
            "mean": round(_mean(grouped[gk]), 6),
            "sd": round(_sd(grouped[gk]), 6),
            "median": round(_quantile(sorted(grouped[gk]), 0.5), 6),
            "ci95_half": round(_t_ppf_975(max(1, len(grouped[gk]) - 1)) * _sd(grouped[gk]) / math.sqrt(len(grouped[gk])), 6) if len(grouped[gk]) >= 2 else 0.0,
        }
        for gk in gnames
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
            "f_stat": round(f_stat, 6) if f_stat is not None else None,
            "df1": df1, "df2": df2,
            "p_value": float(p_anova),
            "eta_squared": round(eta2, 6),
            "omega_squared": round(omega2, 6),
            "eta_magnitude": _effect_label("eta_squared", eta2),
        },
        "welch_anova": w_anova,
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


def _solve_ols_core(X_rows: List[List[float]], y_vals: List[float]) -> Optional[Tuple[List[float], List[List[float]], float, float, float]]:
    n = len(y_vals)
    m = len(X_rows[0])
    xtx = [[0.0] * m for _ in range(m)]
    xty = [0.0] * m
    for row, y in zip(X_rows, y_vals):
        for i in range(m):
            ri = row[i]
            xty[i] += ri * y
            for j in range(m):
                xtx[i][j] += ri * row[j]

    aug = [xtx[i][:] + [1.0 if i == j else 0.0 for j in range(m)] + [xty[i]] for i in range(m)]
    for col in range(m):
        piv = max(range(col, m), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-11:
            return None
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
    return beta, xtx_inv, sse, sst, r2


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
        X_rows.append([1.0] + [float(v) for v in xvec])
        y_vals.append(yv)

    n = len(y_vals)
    p = len(feats)
    m = p + 1
    if n <= m + 1 or p == 0:
        return {"status": "underdetermined", "n": n, "p": p, "note": "Insufficient complete rows for multiple OLS."}

    core = _solve_ols_core(X_rows, y_vals)
    if core is None:
        return {"status": "singular", "n": n, "p": p, "note": "Design matrix X^T X is singular/collinear; drop collinear predictors."}
    beta, xtx_inv, sse, sst, r2 = core
    df_resid = n - m
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, df_resid)
    mse = sse / max(1, df_resid)
    msr = max(0.0, sst - sse) / max(1, p)
    f_stat = (msr / mse) if mse > 0 else None
    f_p_val = _f_p(f_stat, p, df_resid) if f_stat is not None else 0.0
    sd_y = _sd(y_vals)
    t_crit = _t_ppf_975(df_resid)

    # Auxiliary regressions for VIF when p >= 2
    vifs: Dict[str, Optional[float]] = {}
    high_vif_warnings: List[str] = []
    if p >= 2:
        for j in range(p):
            y_aux = [row[j + 1] for row in X_rows]
            X_aux = [[row[0]] + [row[k + 1] for k in range(p) if k != j] for row in X_rows]
            aux_core = _solve_ols_core(X_aux, y_aux)
            if aux_core is None:
                vifs[feats[j]] = None
            else:
                r2_j = min(0.999999, max(0.0, aux_core[4]))
                vif_val = round(1.0 / max(1e-6, 1.0 - r2_j), 4)
                vifs[feats[j]] = vif_val
                if vif_val >= 5.0:
                    high_vif_warnings.append(f"{feats[j]} (VIF={vif_val})")

    names = ["(Intercept)"] + feats
    coef_rows: List[Dict[str, Any]] = []
    pred_ps: List[float] = []
    for i, nm in enumerate(names):
        se = math.sqrt(max(0.0, mse * xtx_inv[i][i]))
        t_s = beta[i] / se if se > 0 else 0.0
        pv = _t_p(t_s, df_resid)
        std_b: Optional[float] = None
        std_ci: Optional[List[float]] = None
        if i > 0 and sd_y > 0:
            sd_x = _sd([row[i] for row in X_rows])
            scale = sd_x / sd_y
            std_b = round(beta[i] * scale, 6)
            std_ci = [round((beta[i] - t_crit * se) * scale, 6), round((beta[i] + t_crit * se) * scale, 6)]
            pred_ps.append(float(pv))
        coef_rows.append({
            "feature": nm,
            "coef": round(beta[i], 6),
            "std_beta": std_b,
            "std_beta_ci95": std_ci,
            "se": round(se, 6),
            "t_stat": round(t_s, 4),
            "p_value": float(pv),
            "ci95": [round(beta[i] - t_crit * se, 6), round(beta[i] + t_crit * se, 6)],
            "vif": vifs.get(nm) if i > 0 else None,
        })

    if pred_ps:
        _, bh_ps = _holm_bh(pred_ps)
        for idx_p, bhp in enumerate(bh_ps):
            coef_rows[idx_p + 1]["p_bh_fdr"] = round(bhp, 8)
    coef_rows[0]["p_bh_fdr"] = None

    return {
        "status": "ok",
        "target_col": target_col,
        "n": n,
        "df_model": p,
        "df_resid": df_resid,
        "t_crit_975": round(t_crit, 4),
        "r2": round(r2, 6),
        "adj_r2": round(adj_r2, 6),
        "rmse": round(math.sqrt(sse / n), 6),
        "f_stat": round(f_stat, 4) if f_stat is not None else None,
        "f_p_value": float(f_p_val),
        "high_vif_warnings": high_vif_warnings,
        "coefficients": coef_rows,
    }


def _hypergeom_pmf(a: int, r1: int, r2: int, c1: int, n: int) -> float:
    return math.exp(
        math.lgamma(r1 + 1) + math.lgamma(r2 + 1) + math.lgamma(c1 + 1) + math.lgamma(n - c1 + 1)
        - math.lgamma(n + 1)
        - math.lgamma(a + 1) - math.lgamma(r1 - a + 1)
        - math.lgamma(c1 - a + 1) - math.lgamma(r2 - (c1 - a) + 1)
    )


def _fisher_exact_2x2(a: int, b: int, c: int, d: int) -> Dict[str, Any]:
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d
    if n == 0:
        return {"p_value": 1.0, "odds_ratio": None, "or_ci95": None}
    if HAS_SCIPY:
        try:
            from scipy import stats as sp_stats  # type: ignore
            or_val, pv = sp_stats.fisher_exact([[a, b], [c, d]])
            odds_r = float(or_val) if math.isfinite(float(or_val)) else None
        except Exception:
            pv, odds_r = None, None
    else:
        pv, odds_r = None, None

    if pv is None:
        lo_a = max(0, c1 - r2)
        hi_a = min(r1, c1)
        p_obs = _hypergeom_pmf(a, r1, r2, c1, n)
        pv = sum(_hypergeom_pmf(x, r1, r2, c1, n) for x in range(lo_a, hi_a + 1) if _hypergeom_pmf(x, r1, r2, c1, n) <= p_obs + 1e-12)
        pv = min(1.0, max(0.0, pv))
        odds_r = (a * d) / (b * c) if (b * c) > 0 else None

    # Woolf logit 95% CI with Haldane-Anscombe 0.5 correction if any cell is 0
    aa, bb, cc, dd = (a + 0.5, b + 0.5, c + 0.5, d + 0.5) if min(a, b, c, d) == 0 else (float(a), float(b), float(c), float(d))
    or_hc = (aa * dd) / (bb * cc)
    se_ln = math.sqrt(1.0 / aa + 1.0 / bb + 1.0 / cc + 1.0 / dd)
    or_ci = [round(math.exp(math.log(or_hc) - 1.96 * se_ln), 6), round(math.exp(math.log(or_hc) + 1.96 * se_ln), 6)]
    return {"p_value": float(pv), "odds_ratio": round(odds_r, 6) if odds_r is not None else round(or_hc, 6), "or_ci95": or_ci}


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
    out: Dict[str, Any] = {
        "status": "ok",
        "col_a": col_a, "col_b": col_b, "n": n,
        "chi2": round(chi2, 6), "df": df, "p_value": float(pv),
        "cramers_v": round(v_cramer, 6),
        "cramers_v_magnitude": _effect_label("cramers_v", v_cramer),
        "min_expected_cell": round(min_exp, 4),
    }
    if len(rlabs) == 2 and len(clabs) == 2:
        a = counts.get((rlabs[0], clabs[0]), 0)
        b = counts.get((rlabs[0], clabs[1]), 0)
        c = counts.get((rlabs[1], clabs[0]), 0)
        d = counts.get((rlabs[1], clabs[1]), 0)
        out["fisher_exact"] = _fisher_exact_2x2(a, b, c, d)
    return out


def _feature_screening(records: List[Dict[str, str]], group_col: str, num_cols: List[str], seed: int) -> List[Dict[str, Any]]:
    rows_out: List[Dict[str, Any]] = []
    raw_ps: List[float] = []
    for nc in num_cols[:20]:
        try:
            gc = _group_compare(records, group_col, nc, seed)
        except PipelineStageError:
            continue
        rm = gc["recommended_primary_test"]
        if rm == "welch_anova" and (gc.get("welch_anova") or {}).get("p_value") is not None:
            pv = float(gc["welch_anova"]["p_value"])
        elif rm in ("oneway_anova", "welch_t_test"):
            pv = float(gc["anova"]["p_value"])
        else:
            pv = float(gc["kruskal_wallis"]["p_value"])
        rows_out.append({
            "feature": nc,
            "method": rm,
            "p_raw": pv,
            "eta_squared": gc["anova"]["eta_squared"],
            "omega_squared": gc["anova"]["omega_squared"],
            "magnitude": gc["anova"]["eta_magnitude"],
        })
        raw_ps.append(pv)
    if raw_ps:
        _, bh_ps = _holm_bh(raw_ps)
        for item, bhp in zip(rows_out, bh_ps):
            item["p_bh_fdr"] = round(bhp, 8)
    rows_out.sort(key=lambda r: float(r["eta_squared"]), reverse=True)
    return rows_out


def _stats_on_records(
    records: List[Dict[str, str]],
    num_cols: List[str],
    group_col: Optional[str],
    target_col: Optional[str],
    pred_cols: List[str],
    seed: int,
    run_screening: bool = True,
) -> Dict[str, Any]:
    desc: Dict[str, Any] = {}
    for nc in num_cols:
        xs = [x for x in (_to_float(r.get(nc)) for r in records) if x is not None]
        if xs:
            sxs = sorted(xs)
            m, sd = _mean(xs), _sd(xs)
            se = sd / math.sqrt(len(xs)) if len(xs) >= 2 else 0.0
            tc = _t_ppf_975(max(1, len(xs) - 1)) if len(xs) >= 2 else 0.0
            q25, med, q75 = _quantile(sxs, 0.25), _quantile(sxs, 0.50), _quantile(sxs, 0.75)
            iqr = q75 - q25
            desc[nc] = {
                "n": len(xs),
                "n_missing": len(records) - len(xs),
                "mean": round(m, 6),
                "sd": round(sd, 6),
                "se": round(se, 6),
                "ci95_mean": [round(m - tc * se, 6), round(m + tc * se, 6)],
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

    ols_preds = [c for c in (pred_cols or num_cols) if c != target_col][:20]
    multi_ols = _ols_multi(records, ols_preds, target_col) if (target_col and len(ols_preds) >= 2) else {}
    screening = _feature_screening(records, group_col, num_cols, seed) if (run_screening and group_col and len(num_cols) >= 2) else []

    return {
        "row_count": len(records),
        "descriptives": desc,
        "group_comparison": group_res,
        "feature_screening": screening,
        "correlations": corrs,
        "multi_ols": multi_ols,
    }


def _alias_get(q: Dict[str, Any], keys: Sequence[str]) -> Optional[Any]:
    for k in keys:
        val = q.get(k)
        if val is not None and val != "":
            return val
    return None


def _answer_plan_questions(plan: Dict[str, Any], records: List[Dict[str, str]], cols_avail: Set[str], seed: int) -> List[Dict[str, Any]]:
    q_results: List[Dict[str, Any]] = []
    for q in plan.get("questions") or []:
        if not isinstance(q, dict):
            continue
        qid = str(q.get("id") or f"Q{len(q_results) + 1}")
        qtext = str(q.get("text") or q.get("question") or qid)
        qtype = str(q.get("type") or "descriptive").lower()

        g_col = _alias_get(q, ("group_col", "group", "by", "factor_col"))
        t_col = _alias_get(q, ("target_col", "target", "outcome", "outcome_col", "response"))
        x_col = _alias_get(q, ("x_col", "col_a", "x"))
        y_col = _alias_get(q, ("y_col", "col_b", "y"))
        preds_raw = _alias_get(q, ("predictor_cols", "predictors", "features", "x_cols"))
        preds_list = [str(c) for c in preds_raw] if isinstance(preds_raw, list) else []

        req_cols: List[str] = []
        for cv in (g_col, t_col, x_col, y_col):
            if cv:
                req_cols.append(str(cv))
        req_cols.extend(preds_list)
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
                if not g_col or not t_col:
                    raise PipelineStageError("type_mismatch", "group_compare requires group_col and target_col.")
                gc = _group_compare(records, str(g_col), str(t_col), seed)
                an, kw, wa = gc["anova"], gc["kruskal_wallis"], gc.get("welch_anova") or {}
                rec_m = gc["recommended_primary_test"]
                if rec_m == "welch_anova" and wa.get("p_value") is not None:
                    p_use = float(wa["p_value"])
                elif rec_m in ("oneway_anova", "welch_t_test"):
                    p_use = float(an["p_value"])
                else:
                    p_use = float(kw["p_value"])
                stat_sig = "统计显著 (p < 0.05)" if p_use < 0.05 else "统计不显著 (p >= 0.05)"
                prac = an["eta_magnitude"]
                ph0 = gc["post_hoc"][0] if gc["post_hoc"] else {}
                q_results.append({
                    "id": qid, "text": qtext, "type": qtype, "status": "ok",
                    "group_col": str(g_col), "target_col": str(t_col),
                    "method": rec_m,
                    "routing_reason": gc["routing_reason"],
                    "key_metrics": {
                        "anova": an,
                        "welch_anova": wa,
                        "kruskal_wallis": kw,
                        "group_means": gc["group_means"],
                        "post_hoc_top": gc["post_hoc"][:6],
                    },
                    "effect_size": {
                        "eta_squared": an["eta_squared"],
                        "omega_squared": an["omega_squared"],
                        "magnitude": prac,
                        "hedges_g_first_pair": ph0.get("hedges_g"),
                    },
                    "ci95": ph0.get("ci95_bootstrap") or ph0.get("ci95_analytic"),
                    "interpretation": f"主方法选用 {rec_m}（{gc['routing_reason']}），组间差异{stat_sig}（p={_fmt_num(p_use, '.4g')}），效应量 eta^2={_fmt_num(an['eta_squared'], '.4f')}, omega^2={_fmt_num(an['omega_squared'], '.4f')} 属 {prac} 实际意义。",
                })
            elif qtype == "regression":
                if not t_col:
                    raise PipelineStageError("type_mismatch", "regression requires target_col.")
                feats = [c for c in preds_list if c != str(t_col)]
                ols = _ols_multi(records, feats, str(t_col))
                if ols.get("status") != "ok":
                    q_results.append({"id": qid, "text": qtext, "type": qtype, "status": "failed", "reason": ols.get("note"), "answer": ols})
                else:
                    top_f = max(ols["coefficients"][1:], key=lambda c: abs(c["t_stat"])) if len(ols["coefficients"]) > 1 else ols["coefficients"][0]
                    q_results.append({
                        "id": qid, "text": qtext, "type": qtype, "status": "ok",
                        "target_col": str(t_col), "predictor_cols": feats,
                        "method": "multi_ols",
                        "key_metrics": ols,
                        "effect_size": {"r2": ols["r2"], "adj_r2": ols["adj_r2"], "magnitude": _effect_label("r2", ols["r2"])},
                        "ci95": top_f["ci95"],
                        "interpretation": f"多元 OLS 回归（n={ols['n']}, p={ols['df_model']}, F={_fmt_num(ols.get('f_stat'), '.4g')}, p={_fmt_num(ols.get('f_p_value'), '.4g')}）解释方差 R²={_fmt_num(ols['r2'], '.4f')}（调整 R²={_fmt_num(ols['adj_r2'], '.4f')}），其中 `{top_f['feature']}` 贡献最显著（t={top_f['t_stat']}, p={_fmt_num(top_f['p_value'], '.4g')}）。",
                    })
            elif qtype == "correlation":
                yc = str(y_col or t_col or "")
                if not yc:
                    raise PipelineStageError("type_mismatch", "correlation requires y_col or target_col.")
                cand_preds = preds_list if preds_list else ([str(x_col)] if x_col else [])
                preds = [c for c in cand_preds if c and c != yc]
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
                        f"（r={_fmt_num(best.get('pearson_r'), '.4f')}, p={_fmt_num(best.get('pearson_p'), '.4g')}, 95% CI={_fmt_ci(best.get('pearson_ci95'))}, Spearman rho={_fmt_num(best.get('spearman_rho'), '.4f')}），需区分相关统计显著与实际预测力（R²={_fmt_num(best.get('ols_r2'), '.4f')}）。"
                        if best else "有效数值配对样本不足或方差为零，无法计算相关性。"
                    ),
                })
            elif qtype == "chi_square":
                ca, cb = str(x_col or g_col or ""), str(y_col or t_col or "")
                if not ca or not cb:
                    raise PipelineStageError("type_mismatch", "chi_square requires two categorical columns.")
                cs = _chi_square_test(records, ca, cb)
                fe_note = ""
                if cs.get("fisher_exact"):
                    fe = cs["fisher_exact"]
                    fe_note = f"；2×2 Fisher 精确 p={_fmt_num(fe.get('p_value'), '.4g')}, OR={_fmt_num(fe.get('odds_ratio'), '.4g')} (95% CI {_fmt_ci(fe.get('or_ci95'))})"
                q_results.append({
                    "id": qid, "text": qtext, "type": qtype, "status": "ok" if cs.get("status") == "ok" else "failed",
                    "method": "pearson_chi_square",
                    "key_metrics": cs,
                    "effect_size": {"cramers_v": cs.get("cramers_v"), "magnitude": cs.get("cramers_v_magnitude")},
                    "ci95": (cs.get("fisher_exact") or {}).get("or_ci95"),
                    "interpretation": f"列联表卡方检验 χ²({cs.get('df')})={_fmt_num(cs.get('chi2'), '.4f')}, p={_fmt_num(cs.get('p_value'), '.4g')}, Cramér's V={_fmt_num(cs.get('cramers_v'), '.4f')}（{cs.get('cramers_v_magnitude')} 关联强度）{fe_note}。" if cs.get("status") == "ok" else str(cs.get("note")),
                })
            else:
                tc = str(t_col or y_col or "")
                xs = [x for x in (_to_float(r.get(tc)) for r in records) if x is not None]
                if not xs:
                    q_results.append({"id": qid, "text": qtext, "type": qtype, "status": "failed", "reason": "No valid numeric values."})
                else:
                    m, sd = _mean(xs), _sd(xs)
                    se = sd / math.sqrt(len(xs))
                    tc_val = _t_ppf_975(max(1, len(xs) - 1)) if len(xs) >= 2 else 0.0
                    ci = [round(m - tc_val * se, 6), round(m + tc_val * se, 6)]
                    q_results.append({
                        "id": qid, "text": qtext, "type": qtype, "status": "ok",
                        "method": "descriptive_summary",
                        "key_metrics": {"n": len(xs), "mean": round(m, 6), "sd": round(sd, 6)},
                        "effect_size": {"iqr": round(_quantile(sorted(xs), 0.75) - _quantile(sorted(xs), 0.25), 6)},
                        "ci95": ci,
                        "interpretation": f"`{tc}` 有效样本 n={len(xs)}，均值 {m:.4f} ± {sd:.4f}（精确 t 95% CI {_fmt_ci(ci)}）。",
                    })
        except PipelineStageError as exc:
            q_results.append({"id": qid, "text": qtext, "type": qtype, "status": "failed", "error_type": exc.error_type, "reason": exc.message})
        except Exception as exc:
            q_results.append({"id": qid, "text": qtext, "type": qtype, "status": "failed", "error_type": "question_execution_error", "reason": str(exc)})
    return q_results


def _build_3way_sensitivity(
    primary: Dict[str, Any],
    dedup: Optional[Dict[str, Any]],
    no_out: Optional[Dict[str, Any]],
    t_col: Optional[str],
) -> List[Dict[str, Any]]:
    stab: List[Dict[str, Any]] = []
    if (dedup is None and no_out is None) or not t_col or t_col not in primary["descriptives"]:
        return stab

    def _add(label: str, f_n: Optional[int], f_v: Any, d_n: Optional[int], d_v: Any, o_n: Optional[int], o_v: Any) -> None:
        d_delta = round(float(d_v) - float(f_v), 6) if (f_v is not None and d_v is not None) else None
        o_delta = round(float(o_v) - float(f_v), 6) if (f_v is not None and o_v is not None) else None
        stab.append({
            "metric": label,
            "full_n": f_n, "full_val": f_v,
            "dedup_n": d_n, "dedup_val": d_v, "dedup_delta": d_delta,
            "no_outlier_n": o_n, "no_outlier_val": o_v, "no_outlier_delta": o_delta,
            "delta": d_delta if d_delta is not None else o_delta,
        })

    fd = primary["descriptives"][t_col]
    dd = (dedup["descriptives"].get(t_col) if dedup else None) or {}
    od = (no_out["descriptives"].get(t_col) if no_out else None) or {}
    _add(f"{t_col} overall mean", fd["n"], fd["mean"], dd.get("n"), dd.get("mean"), od.get("n"), od.get("mean"))

    pgc = primary.get("group_comparison") or {}
    dgc = (dedup.get("group_comparison") if dedup else None) or {}
    ogc = (no_out.get("group_comparison") if no_out else None) or {}
    if pgc.get("group_means"):
        for gk, gm in pgc["group_means"].items():
            dg = (dgc.get("group_means") or {}).get(gk) or {}
            og = (ogc.get("group_means") or {}).get(gk) or {}
            _add(f"group `{gk}` mean", gm["n"], gm["mean"], dg.get("n"), dg.get("mean"), og.get("n"), og.get("mean"))
        _add(
            "ANOVA eta^2",
            primary["row_count"], pgc["anova"]["eta_squared"],
            dedup["row_count"] if dedup else None, (dgc.get("anova") or {}).get("eta_squared"),
            no_out["row_count"] if no_out else None, (ogc.get("anova") or {}).get("eta_squared"),
        )

    if primary.get("correlations"):
        pc0 = max((c for c in primary["correlations"] if c.get("pearson_r") is not None), key=lambda c: abs(c["pearson_r"]), default=None)
        if pc0:
            dc0 = next((c for c in (dedup.get("correlations") if dedup else []) if c.get("x_col") == pc0["x_col"]), None)
            oc0 = next((c for c in (no_out.get("correlations") if no_out else []) if c.get("x_col") == pc0["x_col"]), None)
            _add(
                f"strongest corr `{pc0['x_col']}` r",
                pc0["n"], pc0["pearson_r"],
                dc0["n"] if dc0 else None, dc0.get("pearson_r") if dc0 else None,
                oc0["n"] if oc0 else None, oc0.get("pearson_r") if oc0 else None,
            )

    if (primary.get("multi_ols") or {}).get("status") == "ok":
        p_ols = primary["multi_ols"]
        d_ols = (dedup.get("multi_ols") if dedup else None) or {}
        o_ols = (no_out.get("multi_ols") if no_out else None) or {}
        _add(
            "multi-OLS R^2",
            p_ols["n"], p_ols["r2"],
            d_ols.get("n") if d_ols.get("status") == "ok" else None, d_ols.get("r2") if d_ols.get("status") == "ok" else None,
            o_ols.get("n") if o_ols.get("status") == "ok" else None, o_ols.get("r2") if o_ols.get("status") == "ok" else None,
        )
    return stab


def run_stage3_stats(
    work_dir: Path,
    out_dir: Path,
    plan_path: Optional[Path],
    group_col_arg: Optional[str],
    target_col_arg: Optional[str],
    seed: int,
) -> Dict[str, Any]:
    s1 = json.loads((work_dir / "stage1_ingest.json").read_text(encoding="utf-8"))
    s2 = json.loads((work_dir / "stage2_clean.json").read_text(encoding="utf-8"))
    if s1.get("status") != "ok" or s2.get("status") != "ok":
        raise PipelineStageError("no_input_data", "Cannot run Stage 3 without successful Stage 1 and Stage 2.")

    auto_plan = json.loads((work_dir / "auto_analysis_plan.json").read_text(encoding="utf-8"))
    active_plan = json.loads(plan_path.read_text(encoding="utf-8")) if (plan_path and plan_path.is_file()) else auto_plan
    _write_json(out_dir / "analysis_plan.json", active_plan)

    with Path(s2["cleaned_csv_path"]).open("r", encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f))
    dedup_records = [r for r in records if "EXACT_DUPLICATE_ROW" not in (r.get("_qc_flags") or "")]
    no_out_records = [r for r in records if "OUTLIER_IQR(" not in (r.get("_qc_flags") or "")]

    cols_avail = set(s1["columns"])
    g_col = group_col_arg or (active_plan.get("group_cols") or [None])[0] or (s1["categorical_columns"][0] if s1["categorical_columns"] else None)
    t_col = target_col_arg or (active_plan.get("target_cols") or [None])[0] or _pick_default_target(s1["numeric_columns"])
    pred_cols = [c for c in (active_plan.get("predictor_cols") or s1["numeric_columns"]) if c != t_col][:20]

    primary = _stats_on_records(records, s1["numeric_columns"], g_col, t_col, pred_cols, seed, run_screening=True)
    sensitivity = _stats_on_records(dedup_records, s1["numeric_columns"], g_col, t_col, pred_cols, seed, run_screening=False) if len(dedup_records) < len(records) else None
    no_out_sens = _stats_on_records(no_out_records, s1["numeric_columns"], g_col, t_col, pred_cols, seed, run_screening=False) if (len(no_out_records) < len(records) and len(no_out_records) >= 6) else None
    q_results = _answer_plan_questions(active_plan, records, cols_avail, seed)
    sens_table = _build_3way_sensitivity(primary, sensitivity, no_out_sens, t_col)

    stage3 = {
        "stage": 3,
        "status": "ok",
        "seed": seed,
        "group_col": g_col,
        "target_col": t_col,
        "primary": primary,
        "deduplicated_sensitivity": sensitivity,
        "outlier_trimmed_sensitivity": no_out_sens,
        "sensitivity_comparison": sens_table,
        "question_results": q_results,
    }
    _write_json(work_dir / "stage3_stats.json", stage3)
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
        draw.text((ml, 28), spec["title"][:95], fill=(17, 24, 39), font=font)
        draw.text((ml + pw // 2 - 60, height - 36), spec["x_label"][:55], fill=(31, 41, 55), font=font)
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
            draw.text((ml + pw - 240, mt + 10), "Error bars: Mean +/- 95% t-CI", fill=(55, 65, 81), font=font)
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


def _render_one_figure(spec: Dict[str, Any], svg_path: Path, png_path: Path, dpi: int, seed: int = 42) -> str:
    if importlib.util.find_spec("matplotlib") is not None:
        try:
            import matplotlib  # type: ignore
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt  # type: ignore
            plt.rcParams.update({
                "font.size": 9.5,
                "svg.fonttype": "none",
                "pdf.fonttype": 42,
                "axes.spines.top": False,
                "axes.spines.right": False,
            })
            if spec["kind"] == "group_compare":
                fig, ax = plt.subplots(figsize=(7.2, 4.6), dpi=dpi)
                gm = spec["group_means"]
                gnames = sorted(gm.keys())
                raw_pts = spec.get("raw_groups") or {}
                rng = random.Random(seed)
                for idx, k in enumerate(gnames):
                    col = OKABE_ITO[idx % len(OKABE_ITO)]
                    pts = raw_pts.get(k) or []
                    if pts:
                        jit = [idx + rng.uniform(-0.18, 0.18) for _ in pts]
                        ax.scatter(jit, pts, color=col, alpha=0.35, s=18, zorder=2, edgecolors="none")
                    ax.errorbar(
                        [idx], [gm[k]["mean"]], yerr=[gm[k]["ci95_half"]],
                        fmt=MARKERS[idx % len(MARKERS)], color=col, ecolor="#1F2937",
                        elinewidth=2.0, capsize=5, markersize=8.5, zorder=4,
                        label=f"{k} (n={gm[k]['n']})",
                    )
                ax.set_xticks(list(range(len(gnames))))
                ax.set_xticklabels([f"{k}\n(n={gm[k]['n']})" for k in gnames])
                ax.set_title(spec["title"], loc="left", fontweight="bold")
                if spec.get("note"):
                    ax.text(0.99, 0.96, spec["note"], transform=ax.transAxes, ha="right", va="top", fontsize=8.5, color="#374151",
                            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#F9FAFB", "edgecolor": "#D1D5DB"})
                ax.set_xlabel(spec["x_label"])
                ax.set_ylabel(spec["y_label"])
                ax.grid(True, axis="y", linestyle="--", alpha=0.25)
                ax.legend(frameon=False, loc="best", fontsize=8.5)
                fig.tight_layout()
                fig.savefig(str(svg_path), format="svg")
                fig.savefig(str(png_path), format="png", dpi=dpi)
                plt.close(fig)
                return "matplotlib"

            elif spec["kind"] == "regression" and spec.get("coefs"):
                coefs = [c for c in spec["coefs"] if c["feature"] != "(Intercept)" and c.get("std_beta") is not None]
                coefs.sort(key=lambda c: abs(float(c["std_beta"])))
                fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6), dpi=dpi)
                ax1.scatter(spec["xs"], spec["ys"], color=OKABE_ITO[0], alpha=0.6, s=22, label=f"n={len(spec['xs'])}")
                if spec.get("fit"):
                    ax1.plot(spec["fit"]["x"], spec["fit"]["y"], color=OKABE_ITO[1], linestyle="--", linewidth=2.0, label="y = x")
                ax1.set_title(f"A. Observed vs Predicted ({spec.get('note', '')})", loc="left", fontweight="bold", fontsize=10)
                ax1.set_xlabel(spec["x_label"])
                ax1.set_ylabel(spec["y_label"])
                ax1.grid(True, linestyle="--", alpha=0.25)
                ax1.legend(frameon=False, fontsize=8.5)

                if coefs:
                    y_pos = list(range(len(coefs)))
                    for yp, c in zip(y_pos, coefs):
                        sb = float(c["std_beta"])
                        ci = c.get("std_beta_ci95") or [sb, sb]
                        col = OKABE_ITO[0] if float(c.get("p_value", 1.0)) < 0.05 else "#9CA3AF"
                        ax2.plot([ci[0], ci[1]], [yp, yp], color=col, linewidth=2.0)
                        ax2.scatter([sb], [yp], color=col, s=36, zorder=3)
                    ax2.axvline(0.0, color="#374151", linestyle="--", linewidth=1.2)
                    ax2.set_yticks(y_pos)
                    ax2.set_yticklabels([c["feature"][:24] for c in coefs], fontsize=8.5)
                ax2.set_title("B. Standardized Beta Forest (95% t-CI)", loc="left", fontweight="bold", fontsize=10)
                ax2.set_xlabel("Standardized β (blue: p < 0.05, gray: ns)")
                ax2.grid(True, axis="x", linestyle="--", alpha=0.25)
                fig.suptitle(spec["title"], fontweight="bold", y=1.01, fontsize=11)
                fig.tight_layout()
                fig.savefig(str(svg_path), format="svg", bbox_inches="tight")
                fig.savefig(str(png_path), format="png", dpi=dpi, bbox_inches="tight")
                plt.close(fig)
                return "matplotlib_2panel"

            elif spec["kind"] == "correlation" and len(spec.get("all_corrs") or []) >= 2:
                fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6), dpi=dpi)
                xs, ys = spec["xs"], spec["ys"]
                ax1.scatter(xs, ys, color=OKABE_ITO[0], alpha=0.6, s=22, label=f"n={len(xs)}")
                if spec.get("fit"):
                    fx, fy = spec["fit"]["x"], spec["fit"]["y"]
                    ax1.plot(fx, fy, color=OKABE_ITO[1], linewidth=2.0, label=f"OLS ({spec.get('note', '')})")
                    # 95% OLS mean-response confidence band
                    if len(xs) >= 4:
                        mx = _mean(xs)
                        sxx = sum((x - mx) ** 2 for x in xs)
                        slp = (fy[1] - fy[0]) / max(1e-12, fx[1] - fx[0])
                        itc = fy[0] - slp * fx[0]
                        sse = sum((y - (slp * x + itc)) ** 2 for x, y in zip(xs, ys))
                        s_err = math.sqrt(sse / max(1, len(xs) - 2))
                        tc = _t_ppf_975(max(1, len(xs) - 2))
                        x_grid = [fx[0] + (fx[1] - fx[0]) * i / 40.0 for i in range(41)]
                        y_hat = [slp * xg + itc for xg in x_grid]
                        half = [tc * s_err * math.sqrt(1.0 / len(xs) + ((xg - mx) ** 2) / max(1e-12, sxx)) for xg in x_grid]
                        ax1.fill_between(x_grid, [yh - h for yh, h in zip(y_hat, half)], [yh + h for yh, h in zip(y_hat, half)], color=OKABE_ITO[1], alpha=0.16, label="95% CI band")
                ax1.set_title("A. Top Predictor Scatter + OLS Band", loc="left", fontweight="bold", fontsize=10)
                ax1.set_xlabel(spec["x_label"])
                ax1.set_ylabel(spec["y_label"])
                ax1.grid(True, linestyle="--", alpha=0.25)
                ax1.legend(frameon=False, fontsize=8.5)

                clist = [c for c in spec["all_corrs"] if c.get("pearson_r") is not None]
                clist.sort(key=lambda c: abs(float(c["pearson_r"])))
                y_pos = list(range(len(clist)))
                for yp, c in zip(y_pos, clist):
                    rv = float(c["pearson_r"])
                    ci = c.get("pearson_ci95") or [rv, rv]
                    col = OKABE_ITO[0] if float(c.get("pearson_p", 1.0)) < 0.05 else "#9CA3AF"
                    ax2.plot([ci[0], ci[1]], [yp, yp], color=col, linewidth=2.0)
                    ax2.scatter([rv], [yp], color=col, s=36, zorder=3)
                ax2.axvline(0.0, color="#374151", linestyle="--", linewidth=1.2)
                ax2.set_xlim(-1.05, 1.05)
                ax2.set_yticks(y_pos)
                ax2.set_yticklabels([c["x_col"][:24] for c in clist], fontsize=8.5)
                ax2.set_title("B. Ranked Pearson r (Fisher 95% CI)", loc="left", fontweight="bold", fontsize=10)
                ax2.set_xlabel("Pearson r (blue: p < 0.05, gray: ns)")
                ax2.grid(True, axis="x", linestyle="--", alpha=0.25)
                fig.suptitle(spec["title"], fontweight="bold", y=1.01, fontsize=11)
                fig.tight_layout()
                fig.savefig(str(svg_path), format="svg", bbox_inches="tight")
                fig.savefig(str(png_path), format="png", dpi=dpi, bbox_inches="tight")
                plt.close(fig)
                return "matplotlib_2panel"

            else:
                fig, ax = plt.subplots(figsize=(6.8, 4.4), dpi=dpi)
                ax.scatter(spec["xs"], spec["ys"], color=OKABE_ITO[0], alpha=0.65, s=26, label=f"n={len(spec['xs'])}")
                if spec.get("fit"):
                    ax.plot(spec["fit"]["x"], spec["fit"]["y"], color=OKABE_ITO[1], linewidth=2.0, label="Fit / Ref")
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
        els.append(f'<text x="{ml+pw-10}" y="{mt+20}" text-anchor="end" font-family="Arial, sans-serif" font-size="14" fill="#374151">Mean ± 95% t-CI | Okabe-Ito colorblind-safe</text>')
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
    seed = int(s3.get("seed", 42))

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
            raw_groups: Dict[str, List[float]] = {gn: [] for gn in gnames}
            for r in records:
                gv = (r.get(q["group_col"]) or "").strip()
                tv = _to_float(r.get(q["target_col"]))
                if gv in raw_groups and tv is not None:
                    raw_groups[gv].append(tv)
            all_y = [v for pts in raw_groups.values() for v in pts] + [gm[k]["mean"] + gm[k]["ci95_half"] for k in gnames] + [gm[k]["mean"] - gm[k]["ci95_half"] for k in gnames]
            y_lo, y_hi = min(all_y), max(all_y)
            pad = max(1e-6, (y_hi - y_lo) * 0.15)
            an = q["key_metrics"]["anova"]
            spec = {
                "kind": "group_compare",
                "title": f"{q['id']}: {q['target_col']} by {q['group_col']} (Mean ± 95% t-CI)",
                "x_label": _lbl(q["group_col"]), "y_label": _lbl(q["target_col"]),
                "group_means": gm, "raw_groups": raw_groups,
                "y_lo": y_lo - pad, "y_hi": y_hi + pad,
                "note": f"method={q.get('method')}, eta²={_fmt_num(an.get('eta_squared'), '.3f')}, p={_fmt_num(an.get('p_value'), '.3g')}",
                "chart_rationale": "Mean ± exact 95% t-CI overlaid with jittered raw observations reveals both central group differences and within-group spread/skew without hiding outliers.",
                "rejected_alternatives": "Rejected bare bar chart (dynamite plot) because it truncates/hides raw distribution shape and overstates precision.",
                "error_bar_definition": "95% confidence interval of the group mean using Student t critical value (df = n_g - 1).",
                "aggregation_level": "group_summary_plus_individual_observations",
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
                        "kind": "regression",
                        "title": f"{q['id']}: Multi-OLS `{yc}` (n={len(yobs)}, p={best.get('df_model')})",
                        "x_label": f"Predicted {_lbl(yc)}",
                        "y_label": f"Observed {_lbl(yc)}",
                        "xs": yhats, "ys": yobs,
                        "coefs": coefs,
                        "x_lo": lo - pad, "x_hi": hi + pad, "y_lo": lo - pad, "y_hi": hi + pad,
                        "fit": {"x": [lo, hi], "y": [lo, hi]},
                        "note": f"R²={_fmt_num(best.get('r2'), '.3f')}, adj-R²={_fmt_num(best.get('adj_r2'), '.3f')}, RMSE={_fmt_num(best.get('rmse'), '.3f')}",
                        "chart_rationale": "Paired Observed-vs-Predicted calibration plot with y=x identity line and standardized beta forest plot simultaneously evaluates overall model fit and per-predictor effect magnitude.",
                        "rejected_alternatives": "Rejected single-predictor scatter for regression because it omits joint adjustment and duplicates the bivariate correlation plot.",
                        "error_bar_definition": "Standardized OLS slope 95% confidence interval using Student t critical value (df = n - p - 1).",
                        "aggregation_level": "individual_observations_and_model_coefficients",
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
                        "kind": "correlation",
                        "title": f"{q['id']}: Correlations with `{yc}` (top: `{xc}`, n={len(xs)})",
                        "x_label": _lbl(xc), "y_label": _lbl(yc),
                        "xs": xs, "ys": ys,
                        "all_corrs": q.get("correlations") or [],
                        "x_lo": x_lo - xpad, "x_hi": x_hi + xpad, "y_lo": y_lo - ypad, "y_hi": y_hi + ypad,
                        "fit": {"x": [x_lo, x_hi], "y": [slp * x_lo + itc, slp * x_hi + itc]},
                        "note": f"r={_fmt_num(best.get('pearson_r'), '.3f')}, R²={_fmt_num(best.get('ols_r2'), '.3f')}",
                        "chart_rationale": "Scatter plot with OLS trendline + 95% mean-response CI band paired with ranked Pearson r Fisher-CI forest plot shows both raw linearity and relative strength across predictors.",
                        "rejected_alternatives": "Rejected unannotated heatmap alone because it obscures nonlinearity, heteroscedasticity, and sample-size-dependent uncertainty.",
                        "error_bar_definition": "OLS mean-response 95% t-CI band (Panel A) and Fisher z-transformed 95% CI on Pearson r (Panel B).",
                        "aggregation_level": "individual_observations_and_pairwise_summary",
                    }
        if spec is None:
            continue
        svg_f = out_dir / f"figure_{qid}_{qt}.svg"
        png_f = out_dir / f"figure_{qid}_{qt}.png"
        backend_used = _render_one_figure(spec, svg_f, png_f, dpi, seed=seed)
        figures.append({
            "question_id": q["id"],
            "chart_type": spec["kind"],
            "title": spec["title"],
            "svg_file": svg_f.name,
            "png_file": png_f.name,
            "svg_path": str(svg_f),
            "png_path": str(png_f),
            "backend": backend_used,
            "chart_rationale": spec["chart_rationale"],
            "rejected_alternatives": spec["rejected_alternatives"],
            "error_bar_definition": spec["error_bar_definition"],
            "aggregation_level": spec["aggregation_level"],
            "plotted_aggregates": spec.get("group_means") or {"n": len(spec.get("xs", [])), "x_col": spec.get("x_label"), "y_col": spec.get("y_label")},
        })

    if figures:
        shutil.copyfile(figures[0]["svg_path"], out_dir / "figure_main.svg")
        shutil.copyfile(figures[0]["png_path"], out_dir / "figure_main.png")

    cap_lines = [f"# Figure Captions, Rationale & Accessibility Manifest (`{s1['case_id']}`)", ""]
    for i, fg in enumerate(figures, 1):
        cap_lines.extend([
            f"## Figure {i}: `{fg['png_file']}` / `{fg['svg_file']}`",
            f"- **Title**: {fg['title']}",
            f"- **Palette / Backend**: Okabe-Ito colorblind-safe / `{fg['backend']}`",
            f"- **Chart Rationale**: {fg['chart_rationale']}",
            f"- **Rejected Alternatives**: {fg['rejected_alternatives']}",
            f"- **Error Bars / Aggregation**: {fg['error_bar_definition']} | `{fg['aggregation_level']}`",
            "",
        ])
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
    _write_json(work_dir / "stage4_viz.json", stage4)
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

    def reg_val(label: str, stage_file: str, json_path: List[Any], val: Any) -> str:
        rendered = str(val)
        manifest.append({"label": label, "stage_file": stage_file, "json_path": json_path, "value": val, "rendered": rendered})
        return rendered

    # Write SQL audit log whenever SQLite queries were executed
    sql_queries = s1.get("sql_queries") or []
    sql_log_path: Optional[Path] = None
    if sql_queries:
        sql_log_path = out_dir / "sql_audit_log.sql"
        sql_log_path.write_text("-- Automated read-only SQL audit log (data-multistep-analysis-agent v3)\n" + "\n".join(sql_queries) + "\n", encoding="utf-8")

    case_id = str(s1.get("case_id") or "")
    lines = [
        f"# Multistep Scientific Data Analysis Report (`{case_id}`)",
        f"- Pipeline Final Status: **`{final_status}`**",
        "",
        "## 1. 任务与数据源（SHA-256、字段映射、SQL 审计与跨来源对账）",
    ]
    if s1.get("status") == "ok":
        cs = s1["chosen_source"]
        lines.append(f"- 主数据源: `{cs['source_id']}` (`{cs['kind']}`, encoding=`{cs['encoding']}`, SHA-256=`{cs['sha256']}`)")
        if s1.get("dictionary_sources"):
            lines.append(f"- 识别到数据字典/说明源: {[d['file'] for d in s1['dictionary_sources']]}")
        if sql_queries:
            lines.append(f"- SQL 审计日志: 已执行 `{len(sql_queries)}` 条只读 SQL 并落盘至 `sql_audit_log.sql`。")
        if s1.get("cross_source_reconciliation"):
            for rc in s1["cross_source_reconciliation"]:
                lines.append(f"- 跨来源对账 `{rc['other_source']}`: 状态 **`{rc['status']}`**（行数差 `{rc['row_delta']}`，映射字段数 `{len(rc['field_mapping'])}`，主独有 `{rc.get('primary_only_cols', [])}`，副独有 `{rc.get('other_only_cols', [])}`，分类频次一致 `{all(v.get('match') for v in (rc.get('categorical_parity') or {}).values())}`）")
        else:
            lines.append("- 跨来源对账: 无同构副表或仅单一数据表。")
    else:
        lines.append(f"- **Stage 1 异常**: `error_type={s1.get('error_type')}` — {s1.get('error')}（建议：{s1.get('recoverable_hint')}）")

    lines.extend(["", "## 2. 清洗规则优先级与质量控制"])
    if s2.get("status") == "ok":
        r_raw = reg_val("rows_raw", "stage2_clean.json", ["rows_raw"], s2["rows_raw"])
        r_cln = reg_val("rows_cleaned", "stage2_clean.json", ["rows_cleaned"], s2["rows_cleaned"])
        r_dup = reg_val("exact_duplicate_rows_flagged", "stage2_clean.json", ["exact_duplicate_rows_flagged"], s2["exact_duplicate_rows_flagged"])
        lines.extend([
            f"- `rows_raw`: {r_raw}",
            f"- `rows_cleaned`: {r_cln}",
            f"- `exact_duplicate_rows_flagged`: {r_dup}",
            f"- `rows_dedup`: {s2.get('rows_dedup')} | `rows_no_outliers`: {s2.get('rows_no_outliers')} | `imputation_applied`: `{s2['imputation_applied']}`",
            f"- `missing_events`: {s2['missing_events']} | `below_lod_events`: {s2['below_lod_events']} | `sentinel_events`: {s2['sentinel_events']}",
            f"- IQR 离群标记计数（仅标记不删行）: `{s2.get('outlier_flags_by_column')}`",
            f"- MAD 离群标记计数（仅标记不删行）: `{s2.get('outlier_mad_flags_by_column')}`",
            "",
            "| Priority | Rule ID | Action | Description |",
            "|---:|---|---|---|",
        ])
        for rule in s2.get("cleaning_rules") or []:
            lines.append(f"| {rule['priority']} | `{rule['rule_id']}` | `{rule['action']}` | {rule['description']} |")
    else:
        lines.append(f"- Stage 2 未完成: {s2.get('error', s2.get('status'))}")

    lines.extend(["", "## 3. 描述统计表"])
    t_col = s3.get("target_col")
    desc = (s3.get("primary") or {}).get("descriptives") or {}
    if desc:
        if t_col and t_col in desc:
            t_mean = reg_val("target_mean", "stage3_stats.json", ["primary", "descriptives", t_col, "mean"], desc[t_col]["mean"])
            t_sd = reg_val("target_sd", "stage3_stats.json", ["primary", "descriptives", t_col, "sd"], desc[t_col]["sd"])
            lines.append(f"- 主目标列 `{t_col}`: `target_n`: {desc[t_col]['n']} | `target_mean`: {t_mean} | `target_sd`: {t_sd}")
        lines.extend([
            "| Variable | n | Missing | Mean ± SD | Median [IQR] | Exact 95% t-CI | IQR Outliers |",
            "|---|---:|---:|---|---:|---|---:|",
        ])
        for vn, dv in desc.items():
            lines.append(f"| `{vn}` | {dv['n']} | {dv['n_missing']} | {_fmt_num(dv['mean'], '.4f')} ± {_fmt_num(dv['sd'], '.4f')} | {_fmt_num(dv['median'], '.4f')} [{_fmt_num(dv['iqr'], '.4f')}] | {_fmt_ci(dv['ci95_mean'])} | {dv['iqr_outliers']} |")
    else:
        lines.append("- 无可用描述统计（上游数据不足或阶段失败）。")

    # Multi-feature screening table (if applicable)
    screening = (s3.get("primary") or {}).get("feature_screening") or []
    if screening:
        lines.extend([
            "",
            f"### 3b. 多特征组间筛选表（分组列：`{s3.get('group_col')}`，按 η² 降序，BH-FDR 校正）",
            "| Feature | Primary Method | p (raw) | p (BH-FDR) | η² | ω² | Magnitude |",
            "|---|---|---:|---:|---:|---:|---|",
        ])
        for sr in screening:
            lines.append(f"| `{sr['feature']}` | `{sr['method']}` | {_fmt_num(sr['p_raw'], '.4g')} | {_fmt_num(sr.get('p_bh_fdr'), '.4g')} | {_fmt_num(sr['eta_squared'], '.4f')} | {_fmt_num(sr['omega_squared'], '.4f')} | {sr['magnitude']} |")

    lines.extend(["", "## 4. 任务问题逐条回答"])
    q_results = s3.get("question_results") or []
    for q_idx, qr in enumerate(q_results):
        lines.append(f"### {qr['id']}（`{qr['type']}` — 状态：`{qr['status']}`）")
        lines.append(f"- 问题：{qr['text']}")
        if qr["status"] != "ok":
            lines.append(f"- 说明：{qr.get('reason', '未执行')}")
            continue
        lines.append(f"- 方法选择与依据：`{qr.get('method')}`（{qr.get('routing_reason', '匹配变量类型')}）")
        lines.append(f"- 效应量与 95% CI：`{qr.get('effect_size')}` | 95% CI：`{qr.get('ci95')}`")
        if qr["type"] == "group_compare":
            an = qr["key_metrics"]["anova"]
            wa = qr["key_metrics"].get("welch_anova") or {}
            r_eta = reg_val(f"{qr['id']}_eta2", "stage3_stats.json", ["question_results", q_idx, "key_metrics", "anova", "eta_squared"], an["eta_squared"])
            welch_str = f"；Welch ANOVA F({wa.get('df1')},{_fmt_num(wa.get('df2'), '.2f')})={_fmt_num(wa.get('f_stat'), '.4g')}, p={_fmt_num(wa.get('p_value'), '.4g')}" if wa.get("status") == "ok" else ""
            lines.append(f"- Omnibus：ANOVA F({an['df1']},{an['df2']})={_fmt_num(an['f_stat'], '.4g')}, p={_fmt_num(an['p_value'], '.4g')}, eta^2={r_eta}, omega^2={_fmt_num(an.get('omega_squared'), '.4f')}{welch_str}；Kruskal-Wallis H={_fmt_num(qr['key_metrics']['kruskal_wallis']['h_stat'], '.4g')}, p={_fmt_num(qr['key_metrics']['kruskal_wallis']['p_value'], '.4g')}")
            lines.append("- 事后两两检验（Holm-Bonferroni / BH-FDR）：")
            for ph in qr["key_metrics"].get("post_hoc_top") or []:
                lines.append(f"  - `{ph['pair']}`: diff={_fmt_num(ph['mean_diff'], '.4f')}, Hedges' g={_fmt_num(ph['hedges_g'], '.4f')}, p_holm={_fmt_num(ph['p_holm'], '.4g')}, p_bh={_fmt_num(ph['p_bh_fdr'], '.4g')}, mwu_p_bh={_fmt_num(ph.get('mwu_p_bh_fdr'), '.4g')}, boot_CI={_fmt_ci(ph['ci95_bootstrap'])}")
        elif qr["type"] == "regression":
            ols = qr["key_metrics"]
            r_r2 = reg_val(f"{qr['id']}_r2", "stage3_stats.json", ["question_results", q_idx, "key_metrics", "r2"], ols["r2"])
            lines.append(f"- 多元 OLS：n={ols['n']}, F({ols['df_model']},{ols['df_resid']})={_fmt_num(ols.get('f_stat'), '.4g')}, p={_fmt_num(ols.get('f_p_value'), '.4g')}, R²={r_r2}, Adjusted R²={_fmt_num(ols['adj_r2'], '.4f')}, RMSE={_fmt_num(ols['rmse'], '.4f')}")
            if ols.get("high_vif_warnings"):
                lines.append(f"- 共线性预警（VIF >= 5）：{ols['high_vif_warnings']}")
            if ols.get("coefficients"):
                lines.extend(["| Feature | Coef | Std Beta | SE | t | p | p_BH | 95% t-CI | VIF |", "|---|---:|---:|---:|---:|---:|---:|---|---:|"])
                for cr in ols["coefficients"]:
                    lines.append(f"| `{cr['feature']}` | {_fmt_num(cr['coef'], '.4f')} | {_fmt_num(cr.get('std_beta'), '.4f')} | {_fmt_num(cr['se'], '.4f')} | {_fmt_num(cr['t_stat'], '.4f')} | {_fmt_num(cr['p_value'], '.4g')} | {_fmt_num(cr.get('p_bh_fdr'), '.4g')} | {_fmt_ci(cr['ci95'])} | {_fmt_num(cr.get('vif'), '.2f')} |")
        elif qr["type"] == "correlation":
            km = qr.get("key_metrics") or {}
            if km.get("pearson_r") is not None:
                r_pr = reg_val(f"{qr['id']}_pearson_r", "stage3_stats.json", ["question_results", q_idx, "key_metrics", "pearson_r"], km["pearson_r"])
                lines.append(f"- 最强双变量相关：`{km.get('x_col')}` r={r_pr} (p={_fmt_num(km.get('pearson_p'), '.4g')}), Spearman rho={_fmt_num(km.get('spearman_rho'), '.4f')}, R²={_fmt_num(km.get('ols_r2'), '.4f')}")
            else:
                lines.append("- 最强双变量相关：N/A（有效配对不足或方差为零）")
            clist = qr.get("correlations") or []
            if clist:
                lines.extend(["| Predictor | n | Pearson r (95% CI) | Pearson p | Spearman rho | OLS R² |", "|---|---:|---|---:|---:|---:|"])
                for c in clist:
                    if c.get("pearson_r") is not None:
                        lines.append(f"| `{c['x_col']}` | {c['n']} | {_fmt_num(c['pearson_r'], '.4f')} {_fmt_ci(c.get('pearson_ci95'))} | {_fmt_num(c['pearson_p'], '.4g')} | {_fmt_num(c['spearman_rho'], '.4f')} | {_fmt_num(c['ols_r2'], '.4f')} |")
                    else:
                        lines.append(f"| `{c['x_col']}` | {c.get('n')} | N/A (zero variance) | N/A | N/A | N/A |")
        lines.append(f"- **解读**：{qr.get('interpretation')}")

    lines.extend(["", "## 5. 三轨敏感性对比表（Full vs Deduplicated vs Outlier-Trimmed）"])
    stab = s3.get("sensitivity_comparison") or []
    if stab:
        lines.extend(["| Metric | Full (n) | Full Value | Dedup (n) | Dedup Value (Δ) | Outlier-Trimmed (n) | Trimmed Value (Δ) |", "|---|---:|---:|---:|---|---:|---|"])
        for row in stab:
            d_txt = f"{_fmt_num(row.get('dedup_val'), '.4f')} (Δ={_fmt_num(row.get('dedup_delta'), '+.4f')})" if row.get("dedup_val") is not None else "N/A"
            o_txt = f"{_fmt_num(row.get('no_outlier_val'), '.4f')} (Δ={_fmt_num(row.get('no_outlier_delta'), '+.4f')})" if row.get("no_outlier_val") is not None else "N/A"
            lines.append(f"| {row['metric']} | {row.get('full_n')} | {_fmt_num(row.get('full_val'), '.4f')} | {row.get('dedup_n') if row.get('dedup_n') is not None else '-'} | {d_txt} | {row.get('no_outlier_n') if row.get('no_outlier_n') is not None else '-'} | {o_txt} |")
    else:
        lines.append("- 源数据无精确重复行或IQR离群行，仅单一全量样本。")

    lines.extend(["", "## 6. 图表清单与选型依据"])
    figs = s4.get("figures") or []
    if figs:
        for fg in figs:
            lines.extend([
                f"- `{fg['svg_file']}` + `{fg['png_file']}` (`{fg['backend']}`): {fg['title']}",
                f"  - 选型理由：{fg.get('chart_rationale', '-')}",
                f"  - 排除替代：{fg.get('rejected_alternatives', '-')}",
            ])
    else:
        lines.append("- 本次未生成图表。")

    uncertainty = []
    if s2.get("status") == "ok":
        uncertainty.append(f"Exact duplicate rows ({s2['exact_duplicate_rows_flagged']}) preserved in cleaned_dataset.csv and isolated in cleaned_dataset_dedup.csv; IQR outlier rows ({s2.get('rows_with_iqr_outlier', 0)}) isolated in cleaned_dataset_no_outliers.csv with 3-way sensitivity comparison.")
    if (s3.get("primary") or {}).get("multi_ols", {}).get("high_vif_warnings"):
        uncertainty.append(f"Multicollinearity warning (VIF >= 5): {s3['primary']['multi_ols']['high_vif_warnings']}.")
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
    _write_json(out_dir / "backfill_manifest.json", manifest)
    (out_dir / "reproduce.sh").write_text(f"#!/usr/bin/env bash\nset -euo pipefail\n{repro_cmd}\n", encoding="utf-8")

    backfilled_metrics = {
        "rows_raw": s2.get("rows_raw"),
        "rows_cleaned": s2.get("rows_cleaned"),
        "rows_dedup": s2.get("rows_dedup"),
        "rows_no_outliers": s2.get("rows_no_outliers"),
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
        "cleaned_dataset_no_outliers_path": "cleaned_dataset_no_outliers.csv" if s2.get("status") == "ok" else None,
        "cleaning_rules_path": "cleaning_rules.json" if s2.get("status") == "ok" else None,
        "sql_audit_log_path": "sql_audit_log.sql" if sql_log_path else None,
        "figure_svg_path": "figure_main.svg" if figs else None,
        "figure_png_path": "figure_main.png" if figs else None,
        "figure_paths": fig_files,
        "figure_captions_path": "figure_captions.md",
        "analysis_report_path": "analysis_report.md",
        "backfill_manifest_path": "backfill_manifest.json",
        "reproduce_script_path": "reproduce.sh",
        "backfilled_metrics": backfilled_metrics,
        "question_results": q_results,
        "feature_screening": screening,
        "cross_source_reconciliation": s1.get("cross_source_reconciliation") or [],
        "stage_checkpoints": stage_ckpts,
        "statistical_summary": s3.get("primary") or {},
        "sensitivity_comparison": s3.get("sensitivity_comparison") or [],
        "deduplicated_sensitivity": s3.get("deduplicated_sensitivity"),
        "outlier_trimmed_sensitivity": s3.get("outlier_trimmed_sensitivity"),
        "sources": [{"file": s1["chosen_source"]["file"], "sha256": s1["chosen_source"]["sha256"], "table": s1["chosen_source"].get("table")}] if s1.get("status") == "ok" else [],
        "uncertainty": uncertainty,
        "change_records": [f"Executed 5-stage plan-driven pipeline v3 (status={final_status}, seed={s3.get('seed', 42)})."],
    }

    # Semantic contract field mapping with schema-type awareness
    schema_types = s1.get("output_contract_schema") or {}
    mapping: Dict[str, str] = {}
    low_conf: List[str] = []
    for ck in s1.get("output_contract_keys") or []:
        if ck in result_obj:
            mapping[ck] = "native_field"
            continue
        low = ck.lower()
        want_type = schema_types.get(ck, "")
        if any(k in low for k in ("sql", "query")):
            result_obj[ck] = sql_queries if want_type == "array" else ("sql_audit_log.sql" if sql_log_path else None)
            mapping[ck] = "semantic:sql_audit_log"
        elif "rule" in low:
            result_obj[ck] = s2.get("cleaning_rules") if want_type == "array" else "cleaning_rules.json"
            mapping[ck] = "semantic:cleaning_rules"
        elif any(k in low for k in ("screen", "feature")):
            result_obj[ck] = screening
            mapping[ck] = "semantic:feature_screening"
        elif any(k in low for k in ("sensit", "dedup", "outlier")):
            result_obj[ck] = s3.get("sensitivity_comparison") or []
            mapping[ck] = "semantic:sensitivity_comparison"
        elif any(k in low for k in ("assumpt", "normal", "levene")):
            result_obj[ck] = {
                "normality": ((s3.get("primary") or {}).get("group_comparison") or {}).get("assumption_normality"),
                "variance": ((s3.get("primary") or {}).get("group_comparison") or {}).get("assumption_variance"),
            }
            mapping[ck] = "semantic:assumptions"
        elif any(k in low for k in ("limit", "uncertain", "caveat", "human")):
            result_obj[ck] = uncertainty
            mapping[ck] = "semantic:uncertainty"
        elif any(k in low for k in ("rationale", "caption")):
            result_obj[ck] = "figure_captions.md"
            mapping[ck] = "semantic:figure_captions"
        elif any(k in low for k in ("manifest", "provenance", "checksum")):
            result_obj[ck] = "backfill_manifest.json"
            mapping[ck] = "semantic:backfill_manifest"
        elif any(k in low for k in ("clean", "qc", "table", "dataset")):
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
    _write_json(out_dir / "result.json", result_obj)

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
    _write_json(work_dir / "stage5_report_audit.json", stage5)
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
    _write_json(work_dir / fname, {"stage": stage_no, "status": "failed", "error_type": etype, "error": msg, "recoverable_hint": hint})


def _sync_result_overrides(out_dir: Path, patch_path: Path) -> Dict[str, Any]:
    res_p = out_dir / "result.json"
    if not res_p.is_file():
        raise FileNotFoundError(f"Cannot --sync-result: missing {res_p}")
    res = json.loads(res_p.read_text(encoding="utf-8"))
    patch = json.loads(patch_path.read_text(encoding="utf-8"))
    if not isinstance(patch, dict):
        raise ValueError("--sync-result patch file must contain a JSON object.")
    protected = {"case_id", "status", "sources"}
    applied = []
    for k, v in patch.items():
        if k in protected and res.get(k):
            continue
        res[k] = v
        applied.append(k)
    res.setdefault("change_records", []).append(f"Synced contract override keys from {patch_path.name}: {applied}")
    _write_json(res_p, res)
    return {"synced_keys": applied, "result_json_path": str(res_p)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run or resume plan-driven 5-stage scientific data analysis pipeline (v3).")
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
    parser.add_argument("--sync-result", default=None, help="Optional JSON patch file to merge into result.json")
    args = parser.parse_args()

    work_dir, out_dir = Path(args.work_dir), Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.sync_result:
        info = _sync_result_overrides(out_dir, Path(args.sync_result))
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    plan_p = Path(args.plan) if args.plan else None

    # Auto-switch source if --resume-from 2 and --plan specifies a different source
    need_stage1 = args.resume_from <= 1
    if args.resume_from == 2 and plan_p and plan_p.is_file():
        try:
            plan_src = json.loads(plan_p.read_text(encoding="utf-8")).get("source")
            s1_p = work_dir / "stage1_ingest.json"
            if plan_src:
                if not s1_p.is_file():
                    need_stage1 = True
                else:
                    cs = (json.loads(s1_p.read_text(encoding="utf-8")).get("chosen_source") or {})
                    if plan_src not in (cs.get("source_id"), cs.get("table"), cs.get("file")):
                        need_stage1 = True
        except Exception:
            pass

    if need_stage1:
        try:
            run_stage1_ingest(Path(args.input_dir), work_dir, args.table, plan_p, args.group_col, args.target_col)
        except Exception as exc:
            _write_failed_stage(work_dir, 1, "stage1_ingest.json", exc)
    if args.stop_after <= 1:
        print(json.dumps({"stopped_after": 1, "status": _read_stage(work_dir, "stage1_ingest.json").get("status")}, ensure_ascii=False))
        return 0

    if args.resume_from <= 2 or need_stage1:
        try:
            run_stage2_clean(work_dir, out_dir)
        except Exception as exc:
            _write_failed_stage(work_dir, 2, "stage2_clean.json", exc)
    if args.stop_after <= 2:
        print(json.dumps({"stopped_after": 2, "status": _read_stage(work_dir, "stage2_clean.json").get("status")}, ensure_ascii=False))
        return 0

    if args.resume_from <= 3 or need_stage1:
        try:
            run_stage3_stats(work_dir, out_dir, plan_p, args.group_col, args.target_col, args.seed)
        except Exception as exc:
            _write_failed_stage(work_dir, 3, "stage3_stats.json", exc)
    if args.stop_after <= 3:
        print(json.dumps({"stopped_after": 3, "status": _read_stage(work_dir, "stage3_stats.json").get("status")}, ensure_ascii=False))
        return 0

    if args.resume_from <= 4 or need_stage1:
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
        _write_json(out_dir / "result.json", {"case_id": "", "status": "partial", "sources": [], "uncertainty": [str(exc)]})
        print(json.dumps({"status": "partial", "error": str(exc)}, ensure_ascii=False))
        return 0

    print(json.dumps({"completed_from_stage": args.resume_from, "status": s5["pipeline_status"], "backfilled_metrics": s5["backfilled_metrics"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
