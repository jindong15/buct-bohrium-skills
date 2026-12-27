#!/usr/bin/env python3
"""
run_multistep_pipeline.py (v5) — Fast, checkpointed 5-stage scientific data analysis
pipeline for data-multistep-analysis-agent (agent-6aefb2fd):
  Stage 1: Ingest & schema alignment (SQLite + CSV/TSV + pure-stdlib XLSX, dictionary
           separation, ID exclusion, integer-coded class detection, parity check, SQL log)
  Stage 2: Audited cleaning & QC (zero silent imputation, sentinel/LOD separation,
           cleaned_dataset.csv + cleaned_dataset_dedup.csv + cleaning_rules.json + IQR/MAD)
  Stage 3: Exact Student-t / Welch ANOVA / Kruskal-Wallis / multi-feature screening (eta^2)
           + multivariable OLS (VIF, residual normality, Breusch-Pagan, Cook's D, HC3 SEs)
           + 3-track sensitivity (Full / Deduplicated / Outlier-Trimmed)
  Stage 4: Publication 2-panel (a + b) Okabe-Ito vector SVG + 300 DPI PNG (+ PDF if mpl)
           + chart_rationale + reproduce.sh
  Stage 5: Complete Markdown tables, merge-safe strict-finite result.json, and list-path
           backfill_manifest.json (safe for dotted column names like sepal.length).
Supports --resume-from <1..5> for fault-tolerant recovery.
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
import sqlite3
import statistics
import struct
import sys
import xml.etree.ElementTree as ET
import xml.sax.saxutils as sax
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


MISSING_STRS = {"", "na", "n/a", "null", "none", "nan", "-", "--", "missing"}
SENTINEL_STRS = {"-999", "-9999", "9999", "99999"}
LOD_RE = re.compile(r"^(?:<\s*[\d.]+|<\s*lod|<\s*loq|nd|bdl|blq|未检出)$", re.IGNORECASE)
REF_NAME_RE = re.compile(r"(dict|dictionary|meta|schema|codebook|rule|readme|provenance|note)", re.I)
REF_HDR_KEYS = {"column_name", "field_name", "field", "variable", "description", "unit", "data_type", "role"}
ID_NAME_RE = re.compile(r"^(?:id|row_id|index|idx|sample_id|record_id|obs_id|unnamed:?_?\d*)$", re.I)
CLASS_KWS = ("class", "species", "group", "type", "cultivar", "category", "label", "treatment", "target", "origin", "variety")
OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
MARKERS = ["o", "s", "^", "D", "v", "P"]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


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
        return 0.0
    if n == 1:
        return sxs[0]
    pos = q * (n - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return sxs[lo] * (1.0 - (pos - lo)) + sxs[hi] * (pos - lo)


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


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


def _chi2_sf(x: float, df: int) -> float:
    if x <= 0.0:
        return 1.0
    if df == 1:
        return 2.0 * _norm_sf(math.sqrt(x))
    if df == 2:
        return math.exp(-0.5 * x)
    z = ((x / df) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df))) / math.sqrt(2.0 / (9.0 * df))
    return max(0.0, min(1.0, _norm_sf(z)))


def _t_p(t_stat: float, df: float) -> float:
    if df <= 0.0 or not math.isfinite(t_stat):
        return 1.0
    return max(0.0, min(1.0, _betai(0.5 * df, 0.5, df / (df + t_stat * t_stat))))


def _t_ppf_975(df: float) -> float:
    if df <= 0.0:
        return 1.96
    lo, hi = 1.95996, 15.0 if df >= 2 else 65.0
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if _t_p(mid, df) > 0.05:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _f_p(f_stat: float, df1: float, df2: float) -> float:
    if f_stat <= 0.0 or df1 <= 0.0 or df2 <= 0.0:
        return 1.0
    return max(0.0, min(1.0, _betai(0.5 * df2, 0.5 * df1, df2 / (df2 + df1 * f_stat))))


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


def _invert_matrix(mat: List[List[float]]) -> Optional[List[List[float]]]:
    n = len(mat)
    aug = [list(mat[i]) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-12:
            return None
        aug[col], aug[piv] = aug[piv], aug[col]
        dv = aug[col][col]
        aug[col] = [v / dv for v in aug[col]]
        for r in range(n):
            if r != col and aug[r][col] != 0.0:
                f = aug[r][col]
                aug[r] = [aug[r][j] - f * aug[col][j] for j in range(2 * n)]
    return [row[n:] for row in aug]


def _classify_role(name: str, columns: List[str]) -> str:
    if REF_NAME_RE.search(Path(name).name.lower()):
        return "reference"
    norm = {re.sub(r"[\s\-]+", "_", c.strip().lower()) for c in columns if c.strip()}
    return "reference" if len(norm & REF_HDR_KEYS) >= 2 else "data"


def _read_xlsx_stdlib(path: Path) -> Tuple[List[str], List[List[str]]]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = ["".join(si.itertext()) for si in sr.findall(f"{ns}si")]
        sfiles = sorted((n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)), key=lambda s: int(re.findall(r"\d+", s)[-1]))
        if not sfiles:
            return [], []
        root = ET.fromstring(zf.read(sfiles[0]))
        grid: List[List[str]] = []
        max_c = 0
        for row_el in root.findall(f".//{ns}row"):
            rmap: Dict[int, str] = {}
            nxt = 0
            for c_el in row_el.findall(f"{ns}c"):
                m = re.match(r"^([A-Za-z]+)", c_el.attrib.get("r", ""))
                if m:
                    ci = 0
                    for ch in m.group(1).upper():
                        ci = ci * 26 + (ord(ch) - 64)
                    ci -= 1
                else:
                    ci = nxt
                nxt = ci + 1
                ct = c_el.attrib.get("t", "")
                if ct == "inlineStr":
                    ie = c_el.find(f"{ns}is")
                    val = "".join(ie.itertext()) if ie is not None else ""
                else:
                    ve = c_el.find(f"{ns}v")
                    rv = ve.text if (ve is not None and ve.text is not None) else ""
                    val = shared[int(rv)] if (ct == "s" and rv.isdigit() and int(rv) < len(shared)) else rv
                rmap[ci] = val.strip()
                max_c = max(max_c, ci + 1)
            if any(v for v in rmap.values()):
                grid.append([rmap.get(i, "") for i in range(max_c)])
        if not grid:
            return [], []
        cols = [h.strip() for h in grid[0]]
        while cols and not cols[-1]:
            cols.pop()
        w = len(cols)
        return cols, [(r + [""] * max(0, w - len(r)))[:w] for r in grid[1:]]


def _write_png_300dpi(png_path: Path, width: int, height: int, boxes: List[Tuple[int, int, int, int, Tuple[int, int, int]]]) -> None:
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        c = ctype + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    rows = [bytearray((255, 255, 255)) * width for _ in range(height)]
    ax = bytes((31, 41, 55))
    for x0p, x1p in ((0.08, 0.46), (0.56, 0.94)):
        x0, x1, y0, y1 = int(width * x0p), int(width * x1p), int(height * 0.14), int(height * 0.84)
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


def _hex_rgb(hx: str) -> Tuple[int, int, int]:
    h = hx.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


# ---------------- STAGE 1: INGEST ----------------
def run_stage1_ingest(input_dir: Path, work_dir: Path, out_dir: Path, table_arg: Optional[str]) -> Dict[str, Any]:
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    raw_checksums = {str(p.relative_to(input_dir)): _sha256(p) for p in sorted(input_dir.rglob("*")) if p.is_file()}

    db_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".db", ".sqlite", ".sqlite3"})
    csv_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".csv", ".tsv"})
    xlsx_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".xlsx")

    chosen_source: Optional[Dict[str, Any]] = None
    cols: List[str] = []
    rows: List[List[str]] = []
    sql_log: List[str] = []

    if db_files:
        db = db_files[0]
        conn = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
        cur = conn.cursor()
        q1 = "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        cur.execute(q1)
        tnames = [r[0] for r in cur.fetchall()]
        sql_log.append(q1)
        data_cands: List[Tuple[int, str, List[str], List[List[str]]]] = []
        for tn in tnames:
            cur.execute(f'PRAGMA table_info("{tn}");')
            tc = [r[1] for r in cur.fetchall()]
            if _classify_role(tn, tc) == "data":
                cur.execute(f'SELECT COUNT(*) FROM "{tn}";')
                cnt = int(cur.fetchone()[0])
                data_cands.append((cnt, tn, tc, []))
        if table_arg and table_arg in tnames:
            tname = table_arg
        elif data_cands:
            tname = max(data_cands, key=lambda x: x[0])[1]
        else:
            tname = tnames[0]
        q2 = f'PRAGMA table_info("{tname}");'
        q3 = f'SELECT * FROM "{tname}";'
        cur.execute(q2); cols = [r[1] for r in cur.fetchall()]
        cur.execute(q3); rows = [["" if v is None else str(v) for v in r] for r in cur.fetchall()]
        conn.close()
        sql_log.extend([q2, q3])
        rel = str(db.relative_to(input_dir))
        chosen_source = {"kind": "sqlite", "file": rel, "path": str(db.resolve()), "sha256": raw_checksums[rel], "table": tname, "all_tables": tnames}
        (out_dir / "sql_audit_log.sql").write_text("\n".join(sql_log) + "\n", encoding="utf-8")
    elif csv_files:
        data_csvs = []
        for cf in csv_files:
            raw = cf.read_bytes().decode("utf-8-sig", errors="replace")
            delim = "\t" if cf.suffix.lower() == ".tsv" else ","
            try:
                delim = csv.Sniffer().sniff("\n".join(raw.splitlines()[:10]), delimiters=",;\t|").delimiter
            except Exception:
                pass
            parsed = [r for r in csv.reader(io.StringIO(raw), delimiter=delim) if any(c.strip() for c in r)]
            c_hdr = [h.strip() for h in parsed[0]] if parsed else []
            data_csvs.append((0 if _classify_role(cf.name, c_hdr) == "data" else 1, -len(parsed), cf, delim, c_hdr, parsed))
        data_csvs.sort(key=lambda x: (x[0], x[1]))
        _, _, cf, delim, cols, parsed = data_csvs[0]
        rows = [(r + [""] * max(0, len(cols) - len(r)))[:len(cols)] for r in parsed[1:]]
        rel = str(cf.relative_to(input_dir))
        chosen_source = {"kind": "delimited", "file": rel, "path": str(cf.resolve()), "sha256": raw_checksums[rel], "delimiter": delim}
    elif xlsx_files:
        xf = xlsx_files[0]
        cols, rows = _read_xlsx_stdlib(xf)
        rel = str(xf.relative_to(input_dir))
        chosen_source = {"kind": "xlsx", "file": rel, "path": str(xf.resolve()), "sha256": raw_checksums[rel]}
    else:
        raise ValueError("No SQLite, CSV/TSV, or XLSX input file found.")

    # Cross-check snapshot parity when both SQLite and CSV exist
    parity = None
    if db_files and csv_files:
        try:
            cf0 = csv_files[0]
            raw0 = cf0.read_bytes().decode("utf-8-sig", errors="replace")
            c_rows = [r for r in csv.reader(io.StringIO(raw0)) if any(x.strip() for x in r)]
            c_hdr = [h.strip().lower() for h in c_rows[0]] if c_rows else []
            d_hdr = [c.lower() for c in cols]
            parity = {
                "sqlite_rows": len(rows), "csv_file": str(cf0.relative_to(input_dir)), "csv_rows": max(0, len(c_rows) - 1),
                "row_count_match": len(rows) == max(0, len(c_rows) - 1),
                "column_jaccard": round(len(set(d_hdr) & set(c_hdr)) / max(1, len(set(d_hdr) | set(c_hdr))), 4),
            }
        except Exception:
            parity = None

    num_cols, cat_cols, id_cols = [], [], []
    n_rows = len(rows)
    for idx, c in enumerate(cols):
        vals = [r[idx].strip() for r in rows if r[idx].strip() and r[idx].strip().lower() not in MISSING_STRS]
        nums = [x for x in (_to_float(v) for v in vals) if x is not None]
        distinct = sorted(set(vals))
        is_num = len(vals) > 0 and (len(nums) / len(vals) >= 0.80)
        is_id = bool(ID_NAME_RE.match(c.strip())) or (
            n_rows >= 10 and len(nums) == n_rows and all(abs(x - round(x)) < 1e-9 for x in nums)
            and ([int(round(x)) for x in nums] in (list(range(1, n_rows + 1)), list(range(0, n_rows))))
        )
        if is_id:
            id_cols.append(c)
            continue
        cl = c.strip().lower()
        is_int_class = (
            is_num and 2 <= len(distinct) <= 10 and all(abs(x - round(x)) < 1e-9 for x in nums)
            and (cl == "y" or any(k in cl for k in CLASS_KWS))
        )
        if (not is_num and 2 <= len(distinct) <= 12) or is_int_class:
            cat_cols.append(c)
        elif is_num:
            num_cols.append(c)

    stage1 = {
        "stage": 1,
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "output_contract_keys": _extract_contract_keys(case_data),
        "raw_checksums": raw_checksums,
        "chosen_source": chosen_source,
        "snapshot_parity": parity,
        "columns": cols,
        "id_columns_excluded": id_cols,
        "numeric_columns": num_cols,
        "categorical_columns": cat_cols,
        "rows_raw": len(rows),
        "case_hints": {k: case_data[k] for k in ("group_col", "target_col", "outcome_col", "x_col", "table", "title") if k in case_data},
    }
    _write_json(work_dir / "stage1_ingest.json", stage1)
    _write_json(work_dir / "staged_rows.json", {"columns": cols, "rows": rows})
    return stage1


# ---------------- STAGE 2: CLEAN ----------------
def run_stage2_clean(work_dir: Path, out_dir: Path) -> Dict[str, Any]:
    s1 = json.loads((work_dir / "stage1_ingest.json").read_text(encoding="utf-8"))
    staged = json.loads((work_dir / "staged_rows.json").read_text(encoding="utf-8"))
    cols, rows = staged["columns"], staged["rows"]
    num_set = set(s1["numeric_columns"])

    cleaned_rows: List[Dict[str, str]] = []
    dedup_rows: List[Dict[str, str]] = []
    missing_events = sentinel_events = lod_events = exact_dups = 0
    seen_sigs: Set[Tuple[str, ...]] = set()

    for r in rows:
        rec: Dict[str, str] = {}
        flags: List[str] = []
        for idx, c in enumerate(cols):
            val = re.sub(r"\s+", " ", r[idx].replace("\ufeff", "")).strip()
            low = val.lower()
            if c in num_set:
                if low in MISSING_STRS:
                    rec[c] = ""; missing_events += 1; flags.append(f"{c}:MISSING")
                elif LOD_RE.match(val):
                    rec[c] = ""; lod_events += 1; flags.append(f"{c}:BELOW_LOD({val})")
                elif low in SENTINEL_STRS:
                    rec[c] = ""; sentinel_events += 1; flags.append(f"{c}:SENTINEL({val})")
                else:
                    fv = _to_float(val)
                    rec[c] = f"{fv:.10g}" if fv is not None else ""
                    if fv is None:
                        flags.append(f"{c}:INVALID_NUM({val})")
            else:
                rec[c] = val
        sig = tuple(rec[c] for c in cols)
        is_dup = sig in seen_sigs
        if is_dup:
            exact_dups += 1; flags.append("EXACT_DUPLICATE_ROW")
        else:
            seen_sigs.add(sig)
        rec["_qc_flags"] = "; ".join(flags) if flags else "OK"
        cleaned_rows.append(rec)
        if not is_dup:
            dedup_rows.append(rec)

    cleaned_csv = out_dir / "cleaned_dataset.csv"
    dedup_csv = out_dir / "cleaned_dataset_dedup.csv"
    for p, rlist in ((cleaned_csv, cleaned_rows), (dedup_csv, dedup_rows)):
        with p.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols + ["_qc_flags"])
            w.writeheader()
            w.writerows(rlist)

    # Outlier counts (IQR & MAD)
    outlier_summary: Dict[str, Dict[str, int]] = {}
    for nc in s1["numeric_columns"]:
        xs = sorted(x for x in (_to_float(r.get(nc)) for r in cleaned_rows) if x is not None)
        if len(xs) >= 4:
            q1, q3 = _quantile(xs, 0.25), _quantile(xs, 0.75)
            iqr = q3 - q1
            med = statistics.median(xs)
            mad = statistics.median([abs(x - med) for x in xs])
            n_iqr = sum(1 for x in xs if iqr > 0 and (x < q1 - 1.5 * iqr or x > q3 + 1.5 * iqr))
            n_mad = sum(1 for x in xs if mad > 0 and abs(0.67448975 * (x - med) / mad) > 3.5)
            outlier_summary[nc] = {"iqr_outliers": n_iqr, "mad_outliers": n_mad}

    rules = {
        "encoding": "utf-8 (BOM stripped, whitespace collapsed)",
        "imputation_applied": False,
        "missing_tokens": sorted(MISSING_STRS),
        "sentinel_tokens": sorted(SENTINEL_STRS),
        "below_lod_handling": "Set numeric cell to blank and record BELOW_LOD flag verbatim",
        "duplicate_policy": "Keep all rows flagged in cleaned_dataset.csv; export deduplicated view to cleaned_dataset_dedup.csv for sensitivity",
        "rows_raw": len(rows), "rows_cleaned": len(cleaned_rows), "rows_dedup": len(dedup_rows),
        "exact_duplicates_flagged": exact_dups,
    }
    _write_json(out_dir / "cleaning_rules.json", rules)
    stage2 = {
        "stage": 2,
        "cleaned_csv_path": str(cleaned_csv),
        "dedup_csv_path": str(dedup_csv),
        "rows_raw": len(rows), "rows_cleaned": len(cleaned_rows), "rows_dedup": len(dedup_rows),
        "exact_duplicate_rows_flagged": exact_dups,
        "missing_events": missing_events, "sentinel_events": sentinel_events, "below_lod_events": lod_events,
        "imputation_applied": False,
        "outlier_summary": outlier_summary,
        "missing_by_column": {c: sum(1 for r in cleaned_rows if r[c] == "") for c in cols},
    }
    _write_json(work_dir / "stage2_clean.json", stage2)
    return stage2


# ---------------- STAGE 3: STATS ----------------
def _normality_jb(xs: Sequence[float]) -> Dict[str, Any]:
    if len(xs) < 4 or _sd(xs) <= 0:
        return {"n": len(xs), "p_value": None, "normal_plausible": False}
    m, sp = _mean(xs), math.sqrt(max(1e-12, _var(xs, 0)))
    sk = (sum((x - m) ** 3 for x in xs) / len(xs)) / (sp ** 3)
    ku = (sum((x - m) ** 4 for x in xs) / len(xs)) / (sp ** 4) - 3.0
    jb = (len(xs) / 6.0) * (sk * sk + 0.25 * ku * ku)
    pv = _chi2_sf(jb, 2)
    return {"n": len(xs), "jb_stat": round(jb, 4), "p_value": round(pv, 6), "normal_plausible": pv >= 0.05}


def _welch_anova(glists: List[List[float]]) -> Dict[str, Any]:
    gs = [g for g in glists if len(g) >= 2]
    k = len(gs)
    if k < 2:
        return {"f_stat": None, "p_value": None}
    ns, ms, vs = [len(g) for g in gs], [_mean(g) for g in gs], [max(_var(g), 1e-12) for g in gs]
    ws = [n / v for n, v in zip(ns, vs)]
    wsum = sum(ws)
    xb = sum(w * m for w, m in zip(ws, ms)) / wsum
    num = sum(w * (m - xb) ** 2 for w, m in zip(ws, ms)) / (k - 1)
    lam = sum((1.0 - w / wsum) ** 2 / max(1, n - 1) for w, n in zip(ws, ns))
    f_val = num / max(1e-12, 1.0 + (2.0 * (k - 2) / (k * k - 1)) * lam)
    df2 = (k * k - 1) / max(1e-12, 3.0 * lam)
    return {"f_stat": round(f_val, 6), "df1": k - 1, "df2": round(df2, 2), "p_value": float(_f_p(f_val, k - 1, df2))}


def _fit_ols(records: List[Dict[str, str]], y_col: str, x_cols: List[str]) -> Optional[Dict[str, Any]]:
    use_x = [c for c in x_cols if c != y_col][:15]
    if len(use_x) < 2:
        return None
    Xr, yr = [], []
    for r in records:
        yv = _to_float(r.get(y_col))
        if yv is None:
            continue
        xvs = [_to_float(r.get(xc)) for xc in use_x]
        if any(v is None for v in xvs):
            continue
        Xr.append([float(v) for v in xvs if v is not None])
        yr.append(yv)
    n, p = len(yr), len(use_x)
    if n <= p + 2:
        return None
    keep = [j for j in range(p) if _sd([row[j] for row in Xr]) > 1e-12]
    if len(keep) < 2:
        return None
    use_x = [use_x[j] for j in keep]
    Xr = [[row[j] for j in keep] for row in Xr]
    p, k = len(use_x), len(use_x) + 1
    XtX = [[0.0] * k for _ in range(k)]
    Xty = [0.0] * k
    for i in range(n):
        xi = [1.0] + Xr[i]
        for a in range(k):
            Xty[a] += xi[a] * yr[i]
            for b in range(k):
                XtX[a][b] += xi[a] * xi[b]
    inv = _invert_matrix(XtX)
    if inv is None:
        return None
    beta = [sum(inv[a][b] * Xty[b] for b in range(k)) for a in range(k)]
    my, sy = _mean(yr), _sd(yr)
    yhat = [beta[0] + sum(beta[j + 1] * Xr[i][j] for j in range(p)) for i in range(n)]
    resids = [yr[i] - yhat[i] for i in range(n)]
    sse = sum(e * e for e in resids)
    sst = sum((y - my) ** 2 for y in yr)
    r2 = 1.0 - sse / max(1e-12, sst)
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - p - 1)
    mse = sse / max(1, n - p - 1)
    rmse = math.sqrt(max(0.0, sse / max(1, n)))
    f_mod = ((sst - sse) / p) / max(1e-12, mse) if sst > sse else 0.0
    p_mod = _f_p(f_mod, p, n - p - 1)
    tc = _t_ppf_975(n - p - 1)

    # HC3 + leverage + Cook's D + Breusch-Pagan
    h_diag, cooks = [], []
    meat = [[0.0] * k for _ in range(k)]
    for i in range(n):
        xi = [1.0] + Xr[i]
        hi = max(0.0, min(0.999999, sum(xi[a] * inv[a][b] * xi[b] for a in range(k) for b in range(k))))
        h_diag.append(hi)
        cooks.append((resids[i] ** 2) * hi / max(1e-12, ((1.0 - hi) ** 2) * k * max(1e-12, mse)))
        wh = (resids[i] / max(1e-6, 1.0 - hi)) ** 2
        for a in range(k):
            for b in range(k):
                meat[a][b] += wh * xi[a] * xi[b]
    tm = [[sum(inv[a][c] * meat[c][b] for c in range(k)) for b in range(k)] for a in range(k)]
    cov_hc3 = [[sum(tm[a][c] * inv[c][b] for c in range(k)) for b in range(k)] for a in range(k)]
    e2m = sum(e * e for e in resids) / max(1, n)
    bp_stat = bp_p = 0.0
    if e2m > 1e-12:
        gv = [(e * e) / e2m for e in resids]
        bpty = [sum(([1.0] + Xr[i])[a] * gv[i] for i in range(n)) for a in range(k)]
        bpb = [sum(inv[a][b] * bpty[b] for b in range(k)) for a in range(k)]
        gh = [bpb[0] + sum(bpb[j + 1] * Xr[i][j] for j in range(p)) for i in range(n)]
        gb = _mean(gv)
        bp_stat = max(0.0, 0.5 * sum((g - gb) ** 2 for g in gh))
        bp_p = _chi2_sf(bp_stat, p)

    # VIFs & Coefficients
    coeffs, raw_ps = [], []
    for j, xn in enumerate(use_x):
        oth = [m for m in range(p) if m != j]
        yj = [row[j] for row in Xr]
        ko = len(oth) + 1
        AX = [[0.0] * ko for _ in range(ko)]
        Ay = [0.0] * ko
        for i in range(n):
            xi = [1.0] + [Xr[i][m] for m in oth]
            for a in range(ko):
                Ay[a] += xi[a] * yj[i]
                for b in range(ko):
                    AX[a][b] += xi[a] * xi[b]
        ai = _invert_matrix(AX)
        vif = None
        if ai is not None:
            ab = [sum(ai[a][b] * Ay[b] for b in range(ko)) for a in range(ko)]
            myj = _mean(yj)
            asse = sum((yj[i] - (ab[0] + sum(ab[m + 1] * Xr[i][oth[m]] for m in range(len(oth))))) ** 2 for i in range(n))
            asst = sum((y - myj) ** 2 for y in yj)
            vif = round(1.0 / max(1e-6, 1.0 - max(0.0, min(0.999999, 1.0 - asse / max(1e-12, asst)))), 3)
        se_j = math.sqrt(max(0.0, mse * inv[j + 1][j + 1]))
        se_h = math.sqrt(max(0.0, cov_hc3[j + 1][j + 1]))
        bj = beta[j + 1]
        tj = bj / se_j if se_j > 0 else 0.0
        pj = _t_p(tj, n - p - 1) if se_j > 0 else 1.0
        p_h = _t_p(bj / se_h, n - p - 1) if se_h > 0 else 1.0
        std_b = bj * _sd(yj) / sy if sy > 0 else 0.0
        coeffs.append({
            "predictor": xn, "beta": round(bj, 6), "std_beta": round(std_b, 6),
            "se": round(se_j, 6), "se_hc3": round(se_h, 6), "t_stat": round(tj, 6),
            "p_value": float(pj), "p_hc3": float(p_h),
            "ci95": [round(bj - tc * se_j, 6), round(bj + tc * se_j, 6)], "vif": vif,
        })
        raw_ps.append(float(pj))
    _, bh_ps = _holm_bh(raw_ps)
    for c_it, bpv in zip(coeffs, bh_ps):
        c_it["p_bh_fdr"] = round(bpv, 8)
    return {
        "target": y_col, "predictors": use_x, "n": n, "intercept": round(beta[0], 6),
        "r2": round(r2, 6), "adj_r2": round(adj_r2, 6), "rmse": round(rmse, 6),
        "f_stat": round(f_mod, 4), "df1": p, "df2": n - p - 1, "p_model": float(p_mod),
        "y_obs": yr, "y_hat": yhat,
        "residual_diagnostics": {
            "normality": _normality_jb(resids),
            "breusch_pagan": {"lm_stat": round(bp_stat, 4), "df": p, "p_value": round(bp_p, 6), "heteroscedasticity": bp_p < 0.05},
            "max_cooks_d": round(max(cooks) if cooks else 0.0, 6),
            "high_influence_count": sum(1 for d in cooks if d > 4.0 / max(1, n)),
        },
        "coefficients": coeffs,
    }


def _stats_on_records(records: List[Dict[str, str]], num_cols: List[str], group_col: Optional[str], target_col: Optional[str], seed: int) -> Dict[str, Any]:
    desc: Dict[str, Any] = {}
    for nc in num_cols:
        xs = [x for x in (_to_float(r.get(nc)) for r in records) if x is not None]
        if xs:
            sxs = sorted(xs)
            m, sd = _mean(xs), _sd(xs)
            se = sd / math.sqrt(len(xs)) if len(xs) >= 2 else 0.0
            tc = _t_ppf_975(len(xs) - 1) if len(xs) >= 2 else 1.96
            q25, med, q75 = _quantile(sxs, 0.25), _quantile(sxs, 0.50), _quantile(sxs, 0.75)
            iqr = q75 - q25
            desc[nc] = {
                "n": len(xs), "n_missing": len(records) - len(xs),
                "mean": round(m, 6), "sd": round(sd, 6),
                "ci95_mean": [round(m - tc * se, 6), round(m + tc * se, 6)],
                "median": round(med, 6), "iqr": round(iqr, 6),
                "iqr_outliers": sum(1 for x in xs if iqr > 0 and (x < q25 - 1.5 * iqr or x > q75 + 1.5 * iqr)),
            }

    group_res: Dict[str, Any] = {}
    screen: List[Dict[str, Any]] = []
    if group_col and target_col:
        grouped: Dict[str, List[float]] = {}
        for r in records:
            gv, tv = r.get(group_col, "").strip(), _to_float(r.get(target_col))
            if gv and tv is not None:
                grouped.setdefault(gv, []).append(tv)
        gnames = sorted(grouped.keys())
        glists = [grouped[k] for k in gnames]
        if len(gnames) >= 2:
            norm = {k: _normality_jb(grouped[k]) for k in gnames}
            n_tot = sum(len(g) for g in glists)
            grand = sum(sum(g) for g in glists) / max(1, n_tot)
            ssb = sum(len(g) * (_mean(g) - grand) ** 2 for g in glists)
            ssw = sum(sum((x - _mean(g)) ** 2 for x in g) for g in glists)
            df1, df2 = len(gnames) - 1, max(1, n_tot - len(gnames))
            f_stat = ((ssb / df1) / (ssw / df2)) if ssw > 0 else 0.0
            p_anova = _f_p(f_stat, df1, df2)
            eta2 = ssb / (ssb + ssw) if (ssb + ssw) > 0 else 0.0
            msw = ssw / max(1, df2)
            omega2 = max(0.0, (ssb - df1 * msw) / max(1e-12, (ssb + ssw + msw)))
            pooled = [x for g in glists for x in g]
            rk = _ranks(pooled)
            pos, sum_t = 0, 0.0
            for g in glists:
                sum_t += (sum(rk[pos : pos + len(g)]) ** 2) / len(g)
                pos += len(g)
            h_stat = max(0.0, (12.0 / (n_tot * (n_tot + 1.0))) * sum_t - 3.0 * (n_tot + 1.0))
            p_kw = _chi2_sf(h_stat, df1)
            eps2 = max(0.0, (h_stat - df1) / max(1, n_tot - 1))
            pairs, raw_ps = [], []
            rng = random.Random(seed)
            for i in range(len(gnames)):
                for j in range(i + 1, len(gnames)):
                    a, b = glists[i], glists[j]
                    diff = _mean(a) - _mean(b)
                    va, vb = _var(a), _var(b)
                    se = math.sqrt(va / len(a) + vb / len(b))
                    df_w = ((va / len(a) + vb / len(b)) ** 2) / max(1e-12, ((va / len(a)) ** 2) / max(1, len(a) - 1) + ((vb / len(b)) ** 2) / max(1, len(b) - 1)) if se > 0 else max(1, len(a) + len(b) - 2)
                    pv = _t_p(diff / se if se > 0 else 0.0, df_w)
                    sp = math.sqrt(((len(a) - 1) * va + (len(b) - 1) * vb) / max(1, len(a) + len(b) - 2))
                    g_eff = (diff / sp) * (1.0 - 3.0 / max(1.0, 4.0 * (len(a) + len(b)) - 9.0)) if sp > 0 else None
                    boots = sorted(_mean([a[rng.randrange(len(a))] for _ in range(len(a))]) - _mean([b[rng.randrange(len(b))] for _ in range(len(b))]) for _ in range(250))
                    pairs.append({
                        "pair": f"{gnames[i]} vs {gnames[j]}", "mean_diff": round(diff, 6),
                        "ci95_bootstrap": [round(_quantile(boots, 0.025), 6), round(_quantile(boots, 0.975), 6)],
                        "hedges_g": round(g_eff, 6) if g_eff is not None else None, "p_raw": float(pv),
                    })
                    raw_ps.append(float(pv))
            holm, bh = _holm_bh(raw_ps)
            for item, hpv, bpv in zip(pairs, holm, bh):
                item["p_holm"], item["p_bh_fdr"] = round(hpv, 8), round(bpv, 8)
            group_means = {
                k: {
                    "n": len(grouped[k]), "mean": round(_mean(grouped[k]), 6), "sd": round(_sd(grouped[k]), 6),
                    "ci95_half": round((_t_ppf_975(len(grouped[k]) - 1) if len(grouped[k]) >= 2 else 1.96) * _sd(grouped[k]) / math.sqrt(len(grouped[k])), 6),
                } for k in gnames
            }
            group_res = {
                "group_col": group_col, "target_col": target_col, "group_means": group_means,
                "assumption_normality": norm,
                "anova": {"f_stat": round(f_stat, 6), "df1": df1, "df2": df2, "p_value": float(p_anova), "eta_squared": round(eta2, 6), "omega_squared": round(omega2, 6)},
                "welch_anova": _welch_anova(glists),
                "kruskal_wallis": {"h_stat": round(h_stat, 6), "df": df1, "p_value": float(p_kw), "epsilon_squared": round(eps2, 6)},
                "post_hoc": pairs,
            }
            # Multi-feature screening (top 15 numeric features sorted by eta^2)
            scr_ps = []
            for fc in num_cols[:15]:
                fg: Dict[str, List[float]] = {}
                for r in records:
                    gv, fv = r.get(group_col, "").strip(), _to_float(r.get(fc))
                    if gv and fv is not None:
                        fg.setdefault(gv, []).append(fv)
                if len(fg) >= 2:
                    fgl = [fg[k] for k in sorted(fg.keys())]
                    nt = sum(len(g) for g in fgl)
                    gm = sum(sum(g) for g in fgl) / max(1, nt)
                    sb = sum(len(g) * (_mean(g) - gm) ** 2 for g in fgl)
                    sw = sum(sum((x - _mean(g)) ** 2 for x in g) for g in fgl)
                    wa = _welch_anova(fgl)
                    pv_f = float(wa.get("p_value") if wa.get("p_value") is not None else 1.0)
                    screen.append({"feature": fc, "welch_f": wa.get("f_stat"), "p_raw": pv_f, "eta_squared": round(sb / max(1e-12, sb + sw), 6)})
                    scr_ps.append(pv_f)
            if scr_ps:
                sh, sbh = _holm_bh(scr_ps)
                for it, hpv, bpv in zip(screen, sh, sbh):
                    it["p_holm"], it["p_bh_fdr"] = round(hpv, 8), round(bpv, 8)
                screen.sort(key=lambda d: float(d["eta_squared"]), reverse=True)

    corrs = []
    if target_col:
        raw_cp = []
        preds = [nc for nc in num_cols if nc != target_col][:15]
        for nc in preds:
            xs, ys = [], []
            for r in records:
                vx, vy = _to_float(r.get(nc)), _to_float(r.get(target_col))
                if vx is not None and vy is not None:
                    xs.append(vx); ys.append(vy)
            if len(xs) >= 3:
                mx, my = _mean(xs), _mean(ys)
                sxx = sum((x - mx) ** 2 for x in xs)
                syy = sum((y - my) ** 2 for y in ys)
                sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
                if sxx > 0 and syy > 0:
                    rv = max(-0.999999, min(0.999999, sxy / math.sqrt(sxx * syy)))
                    tr = rv * math.sqrt((len(xs) - 2) / max(1e-12, 1.0 - rv * rv))
                    pr = _t_p(tr, len(xs) - 2)
                    z = math.atanh(rv)
                    sez = 1.0 / math.sqrt(max(1, len(xs) - 3))
                    ci = [round(math.tanh(z - 1.95996 * sez), 6), round(math.tanh(z + 1.95996 * sez), 6)]
                    rx, ry = _ranks(xs), _ranks(ys)
                    mrx, mry = _mean(rx), _mean(ry)
                    rho = sum((a - mrx) * (b - mry) for a, b in zip(rx, ry)) / math.sqrt(max(1e-12, sum((a - mrx) ** 2 for a in rx) * sum((b - mry) ** 2 for b in ry)))
                    corrs.append({"x_col": nc, "y_col": target_col, "n": len(xs), "pearson_r": round(rv, 6), "ci95": ci, "pearson_p": float(pr), "spearman_rho": round(rho, 6), "ols_r2": round(rv * rv, 6), "slope": round(sxy / sxx, 6), "intercept": round(my - (sxy / sxx) * mx, 6)})
                    raw_cp.append(float(pr))
        if raw_cp:
            _, bcp = _holm_bh(raw_cp)
            for it, bpv in zip(corrs, bcp):
                it["p_bh_fdr"] = round(bpv, 8)
            corrs.sort(key=lambda d: abs(d["pearson_r"]), reverse=True)

    ols_res = _fit_ols(records, target_col, [c for c in num_cols if c != target_col]) if (target_col and not group_res and len(num_cols) >= 3) else None
    return {
        "row_count": len(records), "descriptives": desc,
        "group_comparison": group_res, "multi_feature_screening": screen,
        "correlations": corrs, "multivariable_ols": ols_res,
    }


def _trim_outliers(records: List[Dict[str, str]], target_col: Optional[str]) -> List[Dict[str, str]]:
    if not target_col:
        return records
    vals = sorted(x for x in (_to_float(r.get(target_col)) for r in records) if x is not None)
    if len(vals) < 8:
        return records
    q1, q3 = _quantile(vals, 0.25), _quantile(vals, 0.75)
    iqr = q3 - q1
    if iqr <= 0:
        return records
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return [r for r in records if (_to_float(r.get(target_col)) is None) or (lo <= _to_float(r.get(target_col)) <= hi)]  # type: ignore[operator]


def run_stage3_stats(work_dir: Path, group_col_arg: Optional[str], target_col_arg: Optional[str], seed: int) -> Dict[str, Any]:
    s1 = json.loads((work_dir / "stage1_ingest.json").read_text(encoding="utf-8"))
    s2 = json.loads((work_dir / "stage2_clean.json").read_text(encoding="utf-8"))
    with Path(s2["cleaned_csv_path"]).open("r", encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f))
    hints = s1.get("case_hints") or {}
    g_col = group_col_arg or hints.get("group_col") or (s1["categorical_columns"][0] if s1["categorical_columns"] else None)
    t_col = target_col_arg or hints.get("target_col") or hints.get("outcome_col") or (s1["numeric_columns"][-1] if s1["numeric_columns"] else None)

    primary = _stats_on_records(records, s1["numeric_columns"], g_col, t_col, seed)
    dedup_records = [r for r in records if "EXACT_DUPLICATE_ROW" not in (r.get("_qc_flags") or "")]
    dedup_sens = _stats_on_records(dedup_records, s1["numeric_columns"], g_col, t_col, seed) if len(dedup_records) < len(records) else None
    trimmed_records = _trim_outliers(records, t_col)
    trim_sens = _stats_on_records(trimmed_records, s1["numeric_columns"], g_col, t_col, seed) if len(trimmed_records) < len(records) else None

    stage3 = {
        "stage": 3, "seed": seed, "group_col": g_col, "target_col": t_col,
        "primary": primary,
        "deduplicated_sensitivity": dedup_sens,
        "outlier_trimmed_sensitivity": trim_sens,
    }
    # Strip raw arrays from persisted JSON to keep artifacts lean while keeping OLS arrays for Stage 4 in separate cache
    ols = primary.get("multivariable_ols")
    if ols and "y_obs" in ols:
        _write_json(work_dir / "ols_fit_points.json", {"y_obs": ols.pop("y_obs"), "y_hat": ols.pop("y_hat")})
    for sub in (dedup_sens, trim_sens):
        if sub and sub.get("multivariable_ols"):
            sub["multivariable_ols"].pop("y_obs", None)
            sub["multivariable_ols"].pop("y_hat", None)
    _write_json(work_dir / "stage3_stats.json", stage3)
    return stage3


# ---------------- STAGE 4: VIZ ----------------
def run_stage4_viz(work_dir: Path, out_dir: Path, dpi: int) -> Dict[str, Any]:
    s1 = json.loads((work_dir / "stage1_ingest.json").read_text(encoding="utf-8"))
    s2 = json.loads((work_dir / "stage2_clean.json").read_text(encoding="utf-8"))
    s3 = json.loads((work_dir / "stage3_stats.json").read_text(encoding="utf-8"))
    with Path(s2["cleaned_csv_path"]).open("r", encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f))

    gc = s3["primary"].get("group_comparison") or {}
    ols = s3["primary"].get("multivariable_ols") or {}
    corrs = s3["primary"].get("correlations") or []
    svg_path, png_path, pdf_path = out_dir / "figure_main.svg", out_dir / "figure_main.png", out_dir / "figure_main.pdf"
    use_mpl = importlib.util.find_spec("matplotlib") is not None
    pdf_written = None

    if gc.get("group_means"):
        chart_type = "2panel_grouped_box_and_scatter"
        rationale = "Categorical groups + continuous features: Panel a (box + jitter + exact t 95% CI + n=) prevents hiding distribution behind bars; Panel b (top-2 discriminating features) shows multivariate separation."
        rejected = ["pie_chart (poor quantitative encoding)", "truncated_bar_chart (exaggerates differences)", "line_chart across unordered groups"]
        gmeans = gc["group_means"]
        gnames = sorted(gmeans.keys())
        scr = s3["primary"].get("multi_feature_screening") or []
        f1 = gc["target_col"]
        f2 = scr[1]["feature"] if len(scr) >= 2 and scr[1]["feature"] != f1 else (scr[0]["feature"] if scr and scr[0]["feature"] != f1 else f1)
        if use_mpl:
            import matplotlib; matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            plt.rcParams.update({"pdf.fonttype": 42, "svg.fonttype": "none", "axes.spines.top": False, "axes.spines.right": False})
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.0, 4.5), dpi=dpi)
            rng = random.Random(42)
            gvals = [[_to_float(r.get(f1)) for r in records if r.get(gc["group_col"], "").strip() == g and _to_float(r.get(f1)) is not None] for g in gnames]
            bp = ax1.boxplot(gvals, positions=list(range(len(gnames))), widths=0.45, patch_artist=True, showfliers=False)
            for i, p_el in enumerate(bp["boxes"]):
                p_el.set_facecolor(OKABE_ITO[i % len(OKABE_ITO)]); p_el.set_alpha(0.20)
            for i, (g, vs) in enumerate(zip(gnames, gvals)):
                col, mk = OKABE_ITO[i % len(OKABE_ITO)], MARKERS[i % len(MARKERS)]
                ax1.scatter([i + rng.uniform(-0.14, 0.14) for _ in vs], vs, color=col, alpha=0.42, s=18, marker=mk)
                ax1.errorbar([i], [gmeans[g]["mean"]], yerr=[gmeans[g]["ci95_half"]], fmt=mk, color=col, ecolor="#1F2937", elinewidth=1.8, capsize=4.5, markersize=7)
                ax2.scatter([_to_float(r.get(f1)) for r in records if r.get(gc["group_col"], "").strip() == g and _to_float(r.get(f1)) is not None and _to_float(r.get(f2)) is not None],
                            [_to_float(r.get(f2)) for r in records if r.get(gc["group_col"], "").strip() == g and _to_float(r.get(f1)) is not None and _to_float(r.get(f2)) is not None],
                            color=col, alpha=0.6, s=22, marker=mk, label=f"{g} (n={gmeans[g]['n']})")
            ax1.set_xticks(list(range(len(gnames)))); ax1.set_xticklabels([f"{g}\n(n={gmeans[g]['n']})" for g in gnames])
            ax1.set_ylabel(f1); ax1.set_title(f"a   {f1} by {gc['group_col']} (Mean ± 95% CI)", loc="left", fontweight="bold")
            ax2.set_xlabel(f1); ax2.set_ylabel(f2); ax2.set_title("b   Top-2 Discriminating Features", loc="left", fontweight="bold")
            ax2.legend(frameon=False)
            fig.tight_layout(w_pad=2.6); fig.savefig(str(svg_path)); fig.savefig(str(png_path), dpi=dpi); fig.savefig(str(pdf_path)); plt.close(fig)
            pdf_written = str(pdf_path)
        else:
            w, h = 1520, 720
            all_y = [gmeans[k]["mean"] + gmeans[k]["ci95_half"] for k in gnames] + [gmeans[k]["mean"] - gmeans[k]["ci95_half"] for k in gnames]
            yl, yh = min(all_y), max(all_y); pad = max(1e-6, (yh - yl) * 0.25); yl -= pad; yh += pad
            sy = lambda v: 90 + 510 - ((v - yl) / max(1e-9, yh - yl)) * 510
            els = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">', '<rect width="100%" height="100%" fill="#FFFFFF"/>',
                   f'<text x="110" y="48" font-family="Arial" font-size="19" font-weight="bold" fill="#111827">a   {sax.escape(f1)} by {sax.escape(gc["group_col"])} (Mean ± 95% CI)</text>',
                   '<line x1="110" y1="90" x2="110" y2="600" stroke="#1F2937" stroke-width="2"/><line x1="110" y1="600" x2="720" y2="600" stroke="#1F2937" stroke-width="2"/>',
                   '<text x="880" y="48" font-family="Arial" font-size="19" font-weight="bold" fill="#111827">b   Top-2 Feature Separation</text>',
                   '<line x1="880" y1="90" x2="880" y2="600" stroke="#1F2937" stroke-width="2"/><line x1="880" y1="600" x2="1490" y2="600" stroke="#1F2937" stroke-width="2"/>']
            boxes = []
            step = 610 / len(gnames)
            for i, k in enumerate(gnames):
                cx, col = 110 + step * (i + 0.5), OKABE_ITO[i % len(OKABE_ITO)]
                ym, yt, yb = sy(gmeans[k]["mean"]), sy(gmeans[k]["mean"] + gmeans[k]["ci95_half"]), sy(gmeans[k]["mean"] - gmeans[k]["ci95_half"])
                els.append(f'<line x1="{cx:.1f}" y1="{yt:.1f}" x2="{cx:.1f}" y2="{yb:.1f}" stroke="#1F2937" stroke-width="2.5"/>')
                els.append(f'<circle cx="{cx:.1f}" cy="{ym:.1f}" r="8" fill="{col}" stroke="#1F2937" stroke-width="1.3"/>')
                els.append(f'<text x="{cx:.1f}" y="628" text-anchor="middle" font-family="Arial" font-size="13" fill="#111827">{sax.escape(k)} (n={gmeans[k]["n"]})</text>')
                boxes.append((int(cx - 16), int(yt), int(cx + 16), int(yb), _hex_rgb(col)))
            els.append("</svg>"); svg_path.write_text("\n".join(els) + "\n", encoding="utf-8")
            _write_png_300dpi(png_path, w, h, boxes)
        plotted = gmeans
    else:
        chart_type = "2panel_obs_vs_pred_and_corr_forest"
        rationale = "Continuous multivariable outcome: Panel a (Observed vs OLS Predicted w/ y=x) evaluates overall model fit without duplicating univariate scatter; Panel b (horizontal correlation forest w/ Fisher-z 95% CIs) compares every predictor on one scale."
        rejected = ["duplicate univariate scatter plots", "binned bar chart (loses continuous spacing)"]
        pts_p = work_dir / "ols_fit_points.json"
        if pts_p.is_file():
            pobj = json.loads(pts_p.read_text(encoding="utf-8"))
            xs, ys = pobj["y_obs"], pobj["y_hat"]
            xlab, ylab, tlab = f"Observed {s3['target_col']}", f"Predicted {s3['target_col']}", f"Observed vs OLS Predicted (R²={ols.get('r2', 0):.3f}, RMSE={ols.get('rmse', 0):.2f})"
        else:
            top = corrs[0] if corrs else {}
            xc, yc = top.get("x_col") or s1["numeric_columns"][0], top.get("y_col") or s1["numeric_columns"][-1]
            xs, ys = [], []
            for r in records:
                vx, vy = _to_float(r.get(xc)), _to_float(r.get(yc))
                if vx is not None and vy is not None:
                    xs.append(vx); ys.append(vy)
            xlab, ylab, tlab = xc, yc, f"{yc} vs {xc} (r={top.get('pearson_r', 0):.3f})"
        if use_mpl:
            import matplotlib; matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            plt.rcParams.update({"pdf.fonttype": 42, "svg.fonttype": "none", "axes.spines.top": False, "axes.spines.right": False})
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.6), dpi=dpi)
            ax1.scatter(xs, ys, color=OKABE_ITO[0], alpha=0.48, s=20, edgecolors="#1F2937", linewidths=0.3, label=f"n={len(xs)}")
            lo_d, hi_d = min(min(xs), min(ys)), max(max(xs), max(ys))
            if pts_p.is_file():
                ax1.plot([lo_d, hi_d], [lo_d, hi_d], color=OKABE_ITO[1], linestyle="--", linewidth=1.8, label="y = x")
            ax1.set_xlabel(xlab); ax1.set_ylabel(ylab); ax1.set_title(f"a   {tlab}", loc="left", fontweight="bold"); ax1.legend(frameon=False)
            if corrs:
                for i, fc in enumerate(corrs):
                    col = OKABE_ITO[0] if fc["pearson_r"] >= 0 else OKABE_ITO[1]
                    ax2.plot(fc["ci95"], [i, i], color=col, linewidth=2.0)
                    ax2.scatter([fc["pearson_r"]], [i], color=col, s=48, edgecolors="#111827", linewidths=0.6)
                ax2.axvline(0.0, color="#6B7280", linestyle="--", linewidth=1.0)
                ax2.set_yticks(list(range(len(corrs)))); ax2.set_yticklabels([f"{c['x_col']} (r={c['pearson_r']:+.2f})" for c in corrs])
                ax2.set_xlim(-1.05, 1.05); ax2.set_xlabel("Pearson r (95% Fisher-z CI)")
                ax2.set_title("b   All-Predictor Correlation Forest", loc="left", fontweight="bold")
            fig.tight_layout(w_pad=2.8); fig.savefig(str(svg_path)); fig.savefig(str(png_path), dpi=dpi); fig.savefig(str(pdf_path)); plt.close(fig)
            pdf_written = str(pdf_path)
        else:
            w, h = 1520, 720
            xl, xh, yl, yh = min(xs), max(xs), min(ys), max(ys)
            sx = lambda v: 120 + ((v - xl) / max(1e-9, xh - xl)) * 590
            sy = lambda v: 590 - ((v - yl) / max(1e-9, yh - yl)) * 490
            els = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">', '<rect width="100%" height="100%" fill="#FFFFFF"/>',
                   f'<text x="110" y="48" font-family="Arial" font-size="18" font-weight="bold" fill="#111827">a   {sax.escape(tlab)} (n={len(xs)})</text>',
                   '<line x1="110" y1="90" x2="110" y2="600" stroke="#1F2937" stroke-width="2"/><line x1="110" y1="600" x2="720" y2="600" stroke="#1F2937" stroke-width="2"/>',
                   '<text x="880" y="48" font-family="Arial" font-size="18" font-weight="bold" fill="#111827">b   Predictor Correlation Forest</text>',
                   '<line x1="1185" y1="90" x2="1185" y2="600" stroke="#9CA3AF" stroke-dasharray="4,4"/>']
            boxes = []
            for xv, yv in zip(xs, ys):
                px, py = sx(xv), sy(yv)
                els.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.8" fill="{OKABE_ITO[0]}" fill-opacity="0.58"/>')
                boxes.append((int(px - 2), int(py - 2), int(px + 2), int(py + 2), _hex_rgb(OKABE_ITO[0])))
            step_y = 500 / max(1, len(corrs) + 1)
            for i, fc in enumerate(corrs):
                cy = 90 + step_y * (i + 1)
                col = OKABE_ITO[0] if fc["pearson_r"] >= 0 else OKABE_ITO[1]
                fx = lambda rv: 880 + ((rv + 1.0) / 2.0) * 610
                els.append(f'<line x1="{fx(fc["ci95"][0]):.1f}" y1="{cy:.1f}" x2="{fx(fc["ci95"][1]):.1f}" y2="{cy:.1f}" stroke="{col}" stroke-width="2.4"/>')
                els.append(f'<circle cx="{fx(fc["pearson_r"]):.1f}" cy="{cy:.1f}" r="5.5" fill="{col}" stroke="#111827" stroke-width="0.8"/>')
                els.append(f'<text x="870" y="{cy + 4:.1f}" text-anchor="end" font-family="Arial" font-size="12" fill="#111827">{sax.escape(fc["x_col"][:16])}</text>')
            els.append("</svg>"); svg_path.write_text("\n".join(els) + "\n", encoding="utf-8")
            _write_png_300dpi(png_path, w, h, boxes)
        plotted = corrs[0] if corrs else {}

    repro = (
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        f"python3 /skills/weekly-skill/scripts/run_multistep_pipeline.py --input-dir {s1['input_dir']} --work-dir {work_dir.resolve()} --out-dir {out_dir.resolve()} --seed {s3['seed']} --dpi {dpi}\n"
    )
    (out_dir / "reproduce.sh").write_text(repro, encoding="utf-8")

    stage4 = {
        "stage": 4, "chart_type": chart_type, "chart_rationale": rationale, "rejected_alternatives": rejected,
        "palette": "Okabe-Ito colorblind-safe", "backend": "matplotlib" if use_mpl else "stdlib_svg_300dpi_png",
        "svg_path": str(svg_path), "png_path": str(png_path), "pdf_path": pdf_written, "dpi": dpi,
        "plotted_summary": plotted,
    }
    _write_json(work_dir / "stage4_viz.json", stage4)
    return stage4


# ---------------- STAGE 5: REPORT BACKFILL ----------------
def run_stage5_report(work_dir: Path, out_dir: Path) -> Dict[str, Any]:
    s1 = json.loads((work_dir / "stage1_ingest.json").read_text(encoding="utf-8"))
    s2 = json.loads((work_dir / "stage2_clean.json").read_text(encoding="utf-8"))
    s3 = json.loads((work_dir / "stage3_stats.json").read_text(encoding="utf-8"))
    s4 = json.loads((work_dir / "stage4_viz.json").read_text(encoding="utf-8"))

    t_col = s3.get("target_col")
    prim = s3["primary"]
    t_desc = (prim.get("descriptives") or {}).get(t_col, {}) if t_col else {}
    gc = prim.get("group_comparison") or {}
    ols = prim.get("multivariable_ols") or {}

    backfilled_metrics = {
        "rows_raw": s2["rows_raw"],
        "rows_cleaned": s2["rows_cleaned"],
        "rows_dedup": s2["rows_dedup"],
        "exact_duplicate_rows_flagged": s2["exact_duplicate_rows_flagged"],
        "target_col": t_col,
        "target_n": t_desc.get("n"),
        "target_mean": t_desc.get("mean"),
        "target_sd": t_desc.get("sd"),
        "anova_eta_squared": (gc.get("anova") or {}).get("eta_squared") if gc else None,
        "anova_p_value": (gc.get("anova") or {}).get("p_value") if gc else None,
        "ols_r2": ols.get("r2") if ols else None,
        "ols_adj_r2": ols.get("adj_r2") if ols else None,
    }
    # List-path backfill manifest (safe for column names containing '.', e.g. 'sepal.length')
    manifest = {
        "rows_raw": {"source_file": "stage2_clean.json", "path": ["rows_raw"], "value": s2["rows_raw"]},
        "rows_cleaned": {"source_file": "stage2_clean.json", "path": ["rows_cleaned"], "value": s2["rows_cleaned"]},
        "target_mean": {"source_file": "stage3_stats.json", "path": ["primary", "descriptives", t_col, "mean"], "value": t_desc.get("mean")} if t_col else None,
        "target_sd": {"source_file": "stage3_stats.json", "path": ["primary", "descriptives", t_col, "sd"], "value": t_desc.get("sd")} if t_col else None,
    }
    _write_json(work_dir / "backfill_manifest.json", {k: v for k, v in manifest.items() if v is not None})

    lines = [
        f"# Multistep Scientific Data Analysis Report (`{s1['case_id']}`)",
        "",
        "## 1. Data Provenance, Schema & Cleaning Summary",
        f"- Source: `{s1['chosen_source']['file']}` (SHA-256: `{s1['chosen_source']['sha256']}`) | Excluded ID columns: `{s1.get('id_columns_excluded', [])}`",
        f"- Snapshot parity: `{json.dumps(s1.get('snapshot_parity'), ensure_ascii=False)}`" if s1.get("snapshot_parity") else "- Snapshot parity: single primary source",
        f"- Rows: raw=`{s2['rows_raw']}`, cleaned=`{s2['rows_cleaned']}`, dedup=`{s2['rows_dedup']}`, exact_duplicates=`{s2['exact_duplicate_rows_flagged']}`, imputation=`false`",
        f"- Missing/Sentinel/<LOD events: missing=`{s2['missing_events']}`, sentinel=`{s2['sentinel_events']}`, below_lod=`{s2['below_lod_events']}`",
        "",
        "## 2. Descriptive Statistics",
        "| Variable | n | Missing | Mean ± SD | Median [IQR] | 95% CI (Mean) | IQR Outliers |",
        "|---|---:|---:|---|---|---|---:|",
    ]
    for cname, d in (prim.get("descriptives") or {}).items():
        lines.append(f"| `{cname}` | {d['n']} | {d['n_missing']} | {d['mean']:.4f} ± {d['sd']:.4f} | {d['median']:.4f} [{d['iqr']:.4f}] | [{d['ci95_mean'][0]:.4f}, {d['ci95_mean'][1]:.4f}] | {d['iqr_outliers']} |")

    if gc:
        an, wa, kw = gc["anova"], gc.get("welch_anova") or {}, gc["kruskal_wallis"]
        lines += [
            "", f"## 3. Group Inference & Assumption Checks (`{gc['target_col']}` by `{gc['group_col']}`)",
            f"- Classical ANOVA: `F({an['df1']}, {an['df2']})={an['f_stat']}`, `p={an['p_value']:.4g}`, `eta^2={an['eta_squared']}`, `omega^2={an.get('omega_squared')}`",
            f"- Welch One-Way ANOVA: `F={wa.get('f_stat')}`, `p={wa.get('p_value')}`",
            f"- Kruskal-Wallis: `H(df={kw['df']})={kw['h_stat']}`, `p={kw['p_value']:.4g}`, `epsilon^2={kw.get('epsilon_squared')}`",
            "| Pair | Mean Diff | Bootstrap 95% CI | Hedges' g | p (Holm) | p (BH-FDR) |",
            "|---|---:|---|---:|---:|---:|",
        ]
        for pr in gc.get("post_hoc") or []:
            lines.append(f"| {pr['pair']} | {pr['mean_diff']:.4f} | {pr['ci95_bootstrap']} | {pr['hedges_g']} | {pr['p_holm']:.4g} | {pr['p_bh_fdr']:.4g} |")
        if prim.get("multi_feature_screening"):
            lines += ["", "### Multi-Feature Omnibus Screening (Sorted by eta^2)", "| Feature | Welch F | p (raw) | p (Holm) | p (BH-FDR) | eta^2 |", "|---|---:|---:|---:|---:|---:|"]
            for sf in prim["multi_feature_screening"]:
                lines.append(f"| `{sf['feature']}` | {sf['welch_f']} | {sf['p_raw']:.4g} | {sf.get('p_holm', sf['p_raw']):.4g} | {sf.get('p_bh_fdr', sf['p_raw']):.4g} | {sf['eta_squared']} |")

    if ols and ols.get("coefficients"):
        rd = ols.get("residual_diagnostics") or {}
        bp = rd.get("breusch_pagan") or {}
        lines += [
            "", f"## 4. Multivariable OLS Regression (`{ols['target']}`)",
            f"- `n={ols['n']}`, `R^2={ols['r2']}`, `adj_R^2={ols['adj_r2']}`, `RMSE={ols['rmse']}`, `F({ols['df1']}, {ols['df2']})={ols['f_stat']}`, `p_model={ols['p_model']:.4g}`",
            f"- Residual Diagnostics: normality_plausible=`{(rd.get('normality') or {}).get('normal_plausible')}`, Breusch-Pagan `LM={bp.get('lm_stat')}` (`p={bp.get('p_value')}`), max Cook's D=`{rd.get('max_cooks_d')}`, high_influence=`{rd.get('high_influence_count')}`",
            "| Predictor | beta | std_beta | SE | SE_HC3 | t | p (BH-FDR) | p (HC3) | 95% CI | VIF |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|",
        ]
        for cf in ols["coefficients"]:
            lines.append(f"| `{cf['predictor']}` | {cf['beta']} | {cf['std_beta']} | {cf['se']} | {cf['se_hc3']} | {cf['t_stat']} | {cf['p_bh_fdr']:.4g} | {cf['p_hc3']:.4g} | {cf['ci95']} | {cf['vif']} |")

    if prim.get("correlations"):
        lines += ["", "### Predictor Correlations vs Target (BH-FDR Adjusted)", "| X | Y | n | Pearson r (95% CI) | p (BH-FDR) | Spearman rho | OLS R^2 |", "|---|---|---:|---|---:|---:|---:|"]
        for c in prim["correlations"]:
            lines.append(f"| `{c['x_col']}` | `{c['y_col']}` | {c['n']} | {c['pearson_r']:.4f} {c['ci95']} | {c.get('p_bh_fdr', c['pearson_p']):.4g} | {c['spearman_rho']:.4f} | {c['ols_r2']:.4f} |")

    lines += ["", "## 5. 3-Track Sensitivity Comparison", "| Track | n | Target Mean | Primary p | Key Effect |", "|---|---:|---:|---:|---:|"]
    for lbl, sub in (("Full Sample", prim), ("Deduplicated", s3.get("deduplicated_sensitivity")), ("Outlier-Trimmed", s3.get("outlier_trimmed_sensitivity"))):
        if not sub:
            continue
        td = (sub.get("descriptives") or {}).get(t_col or "") or {}
        sg = sub.get("group_comparison") or {}
        so = sub.get("multivariable_ols") or {}
        pv = (sg.get("anova") or {}).get("p_value") if sg else so.get("p_model")
        ef = (sg.get("anova") or {}).get("eta_squared") if sg else so.get("r2")
        lines.append(f"| {lbl} | {sub['row_count']} | {td.get('mean', 'N/A')} | {f'{pv:.4g}' if pv is not None else 'N/A'} | {ef if ef is not None else 'N/A'} |")

    lines += [
        "", "## 6. Visualization, Practical Significance & Limitations",
        f"- Chart: `{s4['chart_type']}` | Backend: `{s4['backend']}` | Palette: `{s4['palette']}`",
        f"- Rationale: {s4['chart_rationale']} | Rejected: {s4['rejected_alternatives']}",
        "- **Statistical vs Practical Significance**: Interpret p-values jointly with effect sizes (`eta^2`, `omega^2`, `Hedges' g`, `r`, `R^2`) and 95% CIs.",
        f"- **Uncertainty**: Exact duplicates ({s2['exact_duplicate_rows_flagged']}) preserved transparently with sensitivity comparison; observational snapshot cannot prove causality without randomized intervention.",
    ]
    report_path = out_dir / "analysis_report.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Merge-safe result.json update
    res_p = out_dir / "result.json"
    result_obj: Dict[str, Any] = {}
    if res_p.is_file():
        try:
            loaded = json.loads(res_p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                result_obj = loaded
        except Exception:
            result_obj = {}
    defaults: Dict[str, Any] = {
        "case_id": s1["case_id"], "status": "success",
        "cleaned_dataset_path": "cleaned_dataset.csv",
        "cleaned_dataset_dedup_path": "cleaned_dataset_dedup.csv",
        "figure_svg_path": "figure_main.svg", "figure_png_path": "figure_main.png",
        "analysis_report_path": "analysis_report.md",
        "backfilled_metrics": backfilled_metrics,
        "stage_checkpoints": [f"stage{i}_{n}.json" for i, n in [(1, "ingest"), (2, "clean"), (3, "stats"), (4, "viz"), (5, "report_audit")]],
        "statistical_summary": prim,
        "deduplicated_sensitivity": s3.get("deduplicated_sensitivity"),
        "outlier_trimmed_sensitivity": s3.get("outlier_trimmed_sensitivity"),
        "sources": [{"file": s1["chosen_source"]["file"], "sha256": s1["chosen_source"]["sha256"], "table": s1["chosen_source"].get("table")}],
        "uncertainty": [
            f"Exact duplicates ({s2['exact_duplicate_rows_flagged']}) flagged transparently with Full/Dedup/Outlier-Trimmed sensitivity.",
            "Snapshot associations do not prove causality.",
        ],
        "change_records": [f"Executed 5-stage checkpointed pipeline (v5, seed={s3['seed']}) with list-path backfill audit."],
    }
    for k, v in defaults.items():
        if k not in result_obj or result_obj[k] is None or result_obj[k] == "":
            result_obj[k] = v
    for ck in s1.get("output_contract_keys") or []:
        if ck not in result_obj:
            result_obj[ck] = backfilled_metrics
    _write_json(res_p, result_obj)

    stage5 = {
        "stage": 5, "report_path": str(report_path), "result_json_path": str(res_p),
        "backfilled_metrics": backfilled_metrics, "python_version": sys.version.split()[0],
    }
    _write_json(work_dir / "stage5_report_audit.json", stage5)
    return stage5


def main() -> int:
    ap = argparse.ArgumentParser(description="Run or resume 5-stage checkpointed scientific data analysis pipeline (v5).")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--work-dir", default="/app/work/pipeline")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--resume-from", type=int, default=1, choices=[1, 2, 3, 4, 5])
    ap.add_argument("--table", default=None)
    ap.add_argument("--group-col", default=None)
    ap.add_argument("--target-col", default=None)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args()

    work_dir, out_dir = Path(args.work_dir), Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True); out_dir.mkdir(parents=True, exist_ok=True)
    if args.resume_from <= 1:
        run_stage1_ingest(Path(args.input_dir), work_dir, out_dir, args.table)
    if args.resume_from <= 2:
        run_stage2_clean(work_dir, out_dir)
    if args.resume_from <= 3:
        run_stage3_stats(work_dir, args.group_col, args.target_col, args.seed)
    if args.resume_from <= 4:
        run_stage4_viz(work_dir, out_dir, args.dpi)
    s5 = run_stage5_report(work_dir, out_dir)
    print(json.dumps({"completed_from_stage": args.resume_from, "backfilled_metrics": s5["backfilled_metrics"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
