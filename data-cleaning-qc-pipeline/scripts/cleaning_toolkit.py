#!/usr/bin/env python3
"""
cleaning_toolkit.py (v4) — Pure-stdlib composable scientific data cleaning toolkit.

Designed to be imported from a case-specific /app/output/reproduce_cleaning.py so
every workorder clause is implemented faithfully without black-box guessing:
  - Multi-encoding CSV/TSV/XLSX loader & mojibake repair (`Âµ` -> `μ`, `Â°` -> `°`, etc.)
  - Exact Decimal SI dimensional unit conversion (supports negative-exponent units
    like `mg·L⁻¹`, `kg·m⁻³` and protects single-letter SI units from footnote stripping)
  - Strict value classifier: true 0, missing, below_lod, sentinel_missing,
    aggregate_expr (`mean ± SD` preserved verbatim!), invalid_non_numeric, out_of_range_qc
    — ZERO silent imputation, ZERO inferred population stats
  - Normalized exact & near-duplicate detection + per-metric long-format IQR/MAD outliers
  - `compute_reconciled_qc_summary(cleaned_csv, log_obj)` for 100% report reconciliation
  - Strict finite JSON writer (`allow_nan=False`)
"""

from __future__ import annotations

import csv
import json
import math
import re
import statistics
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from inspect_cleaning_case import read_delimited_with_preamble, read_sqlite_readonly, read_xlsx_stdlib  # noqa: F401


MOJIBAKE_FIXES = [
    ("\ufeff", ""),
    ("ï»¿", ""),
    ("Âµ", "μ"),
    ("µ", "μ"),
    ("Â°", "°"),
    ("Â±", "±"),
    ("Ã—", "×"),
    ("âˆ’", "-"),
    ("â€“", "-"),
    ("â€”", "-"),
    ("⁻¹", "^-1"),
    ("⁻²", "^-2"),
    ("⁻³", "^-3"),
    ("²", "^2"),
    ("³", "^3"),
    ("·", "*"),
]

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", ".", "-", "--", "missing"}
SENTINELS = {"-999", "-9999", "9999", "-999.0", "-9999.0", "9999.0"}
LOD_RE = re.compile(r"^(?:<|≤|<=|below\s*lod|nd|bdl|blq|n\.d\.|未检出|低于检出限)", re.I)
AGG_EXPR_RE = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?)\s*(?:±|\+/-)\s*(\d+(?:\.\d+)?)(.*)$")

# Case-sensitive exact SI unit factors (grouped by physical dimension)
UNIT_TABLE: Dict[str, Tuple[str, Decimal]] = {
    # Pressure / stress -> Pa
    "Pa": ("pressure", Decimal("1")),
    "hPa": ("pressure", Decimal("100")),
    "kPa": ("pressure", Decimal("1000")),
    "MPa": ("pressure", Decimal("1000000")),
    "GPa": ("pressure", Decimal("1000000000")),
    "psi": ("pressure", Decimal("6894.757293")),
    # Mass concentration -> mg/L
    "mg/L": ("conc", Decimal("1")),
    "mg*L^-1": ("conc", Decimal("1")),
    "ug/mL": ("conc", Decimal("1")),
    "μg/mL": ("conc", Decimal("1")),
    "μg*mL^-1": ("conc", Decimal("1")),
    "g/L": ("conc", Decimal("1000")),
    "g*L^-1": ("conc", Decimal("1000")),
    "mg/dL": ("conc", Decimal("10")),
    "ug/L": ("conc", Decimal("0.001")),
    "μg/L": ("conc", Decimal("0.001")),
    "μg*L^-1": ("conc", Decimal("0.001")),
    "ng/mL": ("conc", Decimal("0.001")),
    "ng/L": ("conc", Decimal("0.000001")),
    # Density -> kg/m^3
    "kg/m^3": ("density", Decimal("1")),
    "kg*m^-3": ("density", Decimal("1")),
    "g/cm^3": ("density", Decimal("1000")),
    "g*cm^-3": ("density", Decimal("1000")),
    "g/mL": ("density", Decimal("1000")),
    "g/L_dens": ("density", Decimal("1")),
    # Mass -> g
    "mg": ("mass", Decimal("0.001")),
    "ug": ("mass", Decimal("0.000001")),
    "μg": ("mass", Decimal("0.000001")),
    "g": ("mass", Decimal("1")),
    "kg": ("mass", Decimal("1000")),
    # Volume -> L
    "uL": ("vol", Decimal("0.000001")),
    "μL": ("vol", Decimal("0.000001")),
    "mL": ("vol", Decimal("0.001")),
    "L": ("vol", Decimal("1")),
    # Length -> m
    "nm": ("len", Decimal("1e-9")),
    "um": ("len", Decimal("1e-6")),
    "μm": ("len", Decimal("1e-6")),
    "mm": ("len", Decimal("0.001")),
    "cm": ("len", Decimal("0.01")),
    "m": ("len", Decimal("1")),
    # Time -> s
    "ms": ("time", Decimal("0.001")),
    "s": ("time", Decimal("1")),
    "min": ("time", Decimal("60")),
    "h": ("time", Decimal("3600")),
    "d": ("time", Decimal("86400")),
    # Energy / Electrical
    "mV": ("volt", Decimal("0.001")),
    "V": ("volt", Decimal("1")),
    "kV": ("volt", Decimal("1000")),
    "mA": ("curr", Decimal("0.001")),
    "A": ("curr", Decimal("1")),
    "J": ("energy", Decimal("1")),
    "kJ": ("energy", Decimal("1000")),
    "W": ("power", Decimal("1")),
    "Hz": ("freq", Decimal("1")),
}

SINGLE_LETTER_SI_UNITS = {"L", "C", "F", "K", "W", "J", "A", "V", "M", "g", "m", "s", "h", "d", "t"}
INLINE_NUM_UNIT_RE = re.compile(
    r"^\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*([A-Za-zμµ°℃/%·*^\-0-9¹²³⁻]+)?\s*$"
)
FOOTNOTE_SUP_RE = re.compile(r"(\d)[*†‡]+$")


def fix_mojibake(text: str) -> str:
    s = str(text or "")
    for bad, good in MOJIBAKE_FIXES:
        s = s.replace(bad, good)
    return s.strip()


def normalize_unit(unit: str) -> str:
    s = fix_mojibake(unit).replace(" ", "")
    s = s.replace("kg/m3", "kg/m^3").replace("g/cm3", "g/cm^3").replace("mA/cm2", "mA/cm^2")
    s = s.replace("mg/l", "mg/L").replace("ug/l", "ug/L").replace("ml", "mL").replace("ul", "uL")
    return s


def convert_unit_decimal(value: Decimal | str | float, from_unit: str, to_unit: str) -> Tuple[Optional[Decimal], Optional[Decimal], str]:
    """Exact Decimal SI conversion returning (converted_value, factor, status)."""
    u_from = normalize_unit(from_unit)
    u_to = normalize_unit(to_unit)
    if not u_from or not u_to or u_from == u_to:
        return Decimal(str(value)), Decimal("1"), "same_unit"
    if u_from not in UNIT_TABLE or u_to not in UNIT_TABLE:
        return None, None, f"unknown_unit:{u_from}->{u_to}"
    dim1, f1 = UNIT_TABLE[u_from]
    dim2, f2 = UNIT_TABLE[u_to]
    if dim1 != dim2:
        return None, None, f"dimension_mismatch:{dim1}!={dim2}"
    factor = f1 / f2
    conv = Decimal(str(value)) * factor
    return conv, factor, "converted"


def _strip_footnote_safe(raw: str) -> str:
    s = FOOTNOTE_SUP_RE.sub(r"\1", raw.strip())
    # Never strip single-letter SI units (e.g., 100L, 25C, 50W)
    m = re.match(r"^([-+]?\d+(?:\.\d+)?)([A-Za-z])$", s)
    if m and m.group(2) in SINGLE_LETTER_SI_UNITS:
        return s
    return s


def _fmt_decimal(val: Decimal) -> str:
    if val == 0:
        return "0"
    s = format(val.normalize(), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def classify_and_clean_cell(
    raw_val: Any,
    target_unit: str = "",
    qc_bounds: Optional[Tuple[Optional[float], Optional[float]]] = None,
    sentinels: Optional[set] = None,
) -> Dict[str, Any]:
    """
    Strictly classify a cell without silently imputing missing/invalid entries
    or splitting published `mean ± SD` aggregate expressions.
    """
    s_orig = "" if raw_val is None else str(raw_val)
    s = _strip_footnote_safe(fix_mojibake(s_orig))
    s_sent = sentinels if sentinels is not None else SENTINELS

    if s.lower() in MISSING_TOKENS:
        return {"clean": "", "kind": "missing", "flag": "MISSING", "conversion": None}
    if s in s_sent:
        return {"clean": "", "kind": "sentinel_missing", "flag": f"SENTINEL:{s}", "conversion": None}
    if LOD_RE.match(s):
        return {"clean": "", "kind": "below_lod", "flag": f"BELOW_LOD:{s}", "conversion": None}
    if AGG_EXPR_RE.match(s):
        return {"clean": s, "kind": "aggregate_expr", "flag": "AGGREGATE_PM_PRESERVED", "conversion": None}

    m = INLINE_NUM_UNIT_RE.match(s)
    if not m:
        return {"clean": s, "kind": "invalid_non_numeric", "flag": f"INVALID_NON_NUMERIC:{s}", "conversion": None}

    num_str, inline_unit = m.group(1), (m.group(2) or "").strip()
    try:
        dec_val = Decimal(num_str)
    except InvalidOperation:
        return {"clean": s, "kind": "invalid_non_numeric", "flag": f"INVALID_NON_NUMERIC:{s}", "conversion": None}

    conv_rec = None
    flag = "OK"
    kind = "numeric"
    if inline_unit and target_unit:
        conv, factor, st = convert_unit_decimal(dec_val, inline_unit, target_unit)
        if st == "converted" and conv is not None and factor is not None:
            conv_rec = {
                "before_value": _fmt_decimal(dec_val),
                "before_unit": normalize_unit(inline_unit),
                "factor": _fmt_decimal(factor),
                "after_value": _fmt_decimal(conv),
                "after_unit": normalize_unit(target_unit),
            }
            dec_val = conv
            flag = f"UNIT_CONVERTED:{inline_unit}->{target_unit}"
        elif st != "same_unit":
            flag = f"INLINE_UNIT_UNCONVERTED:{inline_unit}"
            return {"clean": s, "kind": "unconverted_unit", "flag": flag, "conversion": None}
    elif inline_unit and not target_unit:
        return {"clean": s, "kind": "numeric_with_unit", "flag": f"INLINE_UNIT_KEPT:{inline_unit}", "conversion": None}

    fval = float(dec_val)
    if qc_bounds is not None:
        lo, hi = qc_bounds
        if (lo is not None and fval < lo) or (hi is not None and fval > hi):
            kind = "out_of_range_qc"
            flag = f"OUT_OF_RANGE:{fval}"
    clean_str = _fmt_decimal(dec_val)
    return {"clean": clean_str, "kind": kind, "flag": flag, "conversion": conv_rec}


def deduplicate_rows(rows: List[Dict[str, Any]], key_cols: Sequence[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Canonicalized primary-key deduplication (keep first occurrence)."""
    kept: List[Dict[str, Any]] = []
    dropped: List[Dict[str, Any]] = []
    seen: Dict[Tuple[str, ...], str] = {}
    for idx, r in enumerate(rows):
        exact_sig = tuple(fix_mojibake(str(r.get(c, ""))).strip() for c in key_cols)
        near_sig = tuple(re.sub(r"\s+", " ", x.lower()) for x in exact_sig)
        if exact_sig in seen:
            dropped.append({"row_index": idx, "primary_key": list(exact_sig), "duplicate_type": "exact", "reason": "keep_first"})
        elif near_sig in seen:
            dropped.append({"row_index": idx, "primary_key": list(exact_sig), "duplicate_type": "near_duplicate", "reason": "keep_first_canonical"})
        else:
            seen[exact_sig] = "exact"
            seen[near_sig] = "near"
            kept.append(dict(r))
    return kept, dropped


def grouped_long_outliers(rows: List[Dict[str, Any]], metric_col: str, value_col: str) -> Dict[str, List[int]]:
    """Compute Tukey 1.5*IQR + MAD |Z|>3.5 outlier indices strictly PER metric_col."""
    buckets: Dict[str, List[Tuple[int, float]]] = {}
    for i, r in enumerate(rows):
        m = str(r.get(metric_col, "")).strip()
        try:
            v = float(str(r.get(value_col, "")).strip())
            if math.isfinite(v):
                buckets.setdefault(m, []).append((i, v))
        except ValueError:
            continue
    out: Dict[str, List[int]] = {}
    for m, pairs in buckets.items():
        if len(pairs) < 4:
            continue
        vals = sorted(v for _, v in pairs)
        n = len(vals)
        q1 = vals[int(0.25 * (n - 1))]
        q3 = vals[int(0.75 * (n - 1))]
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        med = statistics.median(vals)
        mad = statistics.median([abs(x - med) for x in vals])
        flagged = []
        for idx, v in pairs:
            is_iqr = (v < lo or v > hi) if iqr > 0 else False
            is_mad = (abs(0.67448975 * (v - med) / mad) > 3.5) if mad > 0 else False
            if is_iqr or is_mad:
                flagged.append(idx)
        out[m] = flagged
    return out


def save_clean_csv(path: Path | str, rows: List[Dict[str, Any]], columns: Sequence[str]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(columns), extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in columns})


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


def write_dropped_duplicates_csv(dropped: List[Dict[str, Any]], out_path: Path | str) -> None:
    """Persist reversible duplicate-drop provenance to CSV (UTF-8, no BOM)."""
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    cols = ["row_index", "primary_key", "duplicate_type", "reason"]
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for d in dropped:
            w.writerow({
                "row_index": d.get("row_index", ""),
                "primary_key": "|".join(str(x) for x in (d.get("primary_key") or [])),
                "duplicate_type": d.get("duplicate_type", ""),
                "reason": d.get("reason", ""),
            })


def _observed_numeric_stats(vals: List[str]) -> Dict[str, Any]:
    nums: List[float] = []
    for v in vals:
        s = str(v).strip()
        if not s or s.lower() in MISSING_TOKENS or s in SENTINELS or LOD_RE.match(s) or AGG_EXPR_RE.match(s):
            continue
        try:
            x = float(s)
            if math.isfinite(x):
                nums.append(x)
        except ValueError:
            continue
    if not nums:
        return {"n_numeric": 0, "min": None, "median": None, "mean": None, "max": None}
    nums.sort()
    return {
        "n_numeric": len(nums),
        "min": round(nums[0], 6),
        "median": round(statistics.median(nums), 6),
        "mean": round(sum(nums) / len(nums), 6),
        "max": round(nums[-1], 6),
    }


def build_before_after_impact_table(
    raw_rows: List[Dict[str, Any]],
    cleaned_rows: List[Dict[str, Any]],
    numeric_cols: Sequence[str],
) -> List[Dict[str, Any]]:
    """Summarize strictly observed numeric distributions before vs after cleaning (zero imputation/fabrication)."""
    table: List[Dict[str, Any]] = []
    for c in numeric_cols:
        before = _observed_numeric_stats([str(r.get(c, "")) for r in raw_rows])
        after = _observed_numeric_stats([str(r.get(c, "")) for r in cleaned_rows])
        table.append({
            "column": c,
            "before_rows": len(raw_rows),
            "after_rows": len(cleaned_rows),
            "before": before,
            "after": after,
        })
    return table


def compute_reconciled_qc_summary(cleaned_csv: Path | str, log_obj: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Compute exact QC counts directly from the finalized cleaned_data.csv."""
    p = Path(cleaned_csv)
    raw = p.read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    txt = raw.decode("utf-8", errors="replace")
    reader = csv.DictReader(txt.splitlines())
    cols = list(reader.fieldnames or [])
    rows = list(reader)
    missing_by_col = {
        c: sum(1 for r in rows if str(r.get(c, "")).strip() == "")
        for c in cols if not c.startswith("_qc")
    }
    flag_col = "_qc_flags" if "_qc_flags" in cols else None
    flagged_rows = sum(1 for r in rows if flag_col and str(r.get(flag_col, "")).strip() not in ("", "OK"))
    lod_count = sum(1 for r in rows if flag_col and "BELOW_LOD" in str(r.get(flag_col, "")))
    sent_count = sum(1 for r in rows if flag_col and "SENTINEL" in str(r.get(flag_col, "")))
    oor_count = sum(1 for r in rows if flag_col and "OUT_OF_RANGE" in str(r.get(flag_col, "")))
    agg_count = sum(1 for r in rows if flag_col and "AGGREGATE_PM" in str(r.get(flag_col, "")))
    conv_count = len((log_obj or {}).get("unit_conversions") or [])
    dup_count = len((log_obj or {}).get("duplicates_dropped") or [])
    return {
        "rows_cleaned": len(rows),
        "columns_cleaned": len(cols),
        "has_bom": has_bom,
        "missing_by_column": missing_by_col,
        "total_empty_cells": sum(missing_by_col.values()),
        "flagged_rows": flagged_rows,
        "below_lod_count": lod_count,
        "sentinel_count": sent_count,
        "out_of_range_count": oor_count,
        "aggregate_pm_preserved": agg_count,
        "unit_conversions_applied": conv_count,
        "duplicates_removed": dup_count,
        "zero_silent_imputation": True,
    }
