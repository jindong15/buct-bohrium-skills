#!/usr/bin/env python3
"""
run_cleaning_pipeline.py — v2 workorder-driven scientific data cleaning & QC engine
for data-cleaning-qc-pipeline (challenge-a0e888fa).

Pure Python 3.8+ stdlib. Key capabilities:
- Supports single & multi-table inputs (.csv, .tsv, .xlsx), automatically skipping reference tables
  and preamble/comment lines.
- Repairs mojibake (UTF-8-as-CP1252/Latin-1, full-width digits) while preserving clean Unicode.
- Distinguishes true 0, missing, <LOD/ND/BDL, sentinel missing (-999/-9999), non-numeric invalid,
  and preserved aggregate "mean ± SD" expressions (zero silent imputation, zero inferred stats).
- Exact Decimal SI dimensional unit conversion engine covering both wide-format and long-format
  (metric_column + per_metric_rules) tables; refuses cross-dimension guesses without molar mass.
- Normalizes date_columns (including Excel serial dates) to ISO-8601 YYYY-MM-DD.
- Emits advisory Tukey IQR & Modified Z-score (MAD) outlier flags without altering valid values.
- Guarantees 100% numeric reconciliation between cleaned CSV, cleaning_log.json,
  unit_conversion_map.json, data_quality_report.md, and Harbor result.json.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import statistics
import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from inspect_cleaning_case import read_xlsx_sheet  # noqa: E402


DEFAULT_MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-", "--", "missing", "未测", "缺失"}
DEFAULT_SENTINEL_TOKENS = {"-999", "-9999", "-999.0", "-9999.0", "9999", "99999", "-888"}
LOD_RE = re.compile(r"^(?:<\s*[\d.]+(?:e[+-]?\d+)?|<\s*lod|<\s*loq|nd|bdl|blq|n\.d\.|未检出|低于检出限)$", re.IGNORECASE)
MEAN_SD_RE = re.compile(r"^[+\-−]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?\s*(?:±|\+/-|\+\-)\s*\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?(?:\s*\([^)]+\))?$")
SCI_MULT_RE = re.compile(r"^([+\-−]?\d+(?:[.,]\d+)?)\s*(?:[×xX\*])\s*10\s*\^?\s*([+\-−]?\d+)$")
INLINE_UNIT_RE = re.compile(r"^([+\-−]?\d+(?:[.,]\d+)?(?:[eE][+\-]?\d+)?)\s*([A-Za-zμµ°‰%/][A-Za-z0-9μµ°‰%/^.\-]*)$")
FOOTNOTE_NUM_RE = re.compile(r"^([+\-−]?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+\-]?\d+)?)([\*†‡§]+|[a-zA-Z])$")

MOJIBAKE_MAP = (
    ("ï»¿", ""),
    ("\ufeff", ""),
    ("Âµ", "μ"),
    ("Î¼", "μ"),
    ("Â°C", "°C"),
    ("Â°F", "°F"),
    ("Â°", "°"),
    ("Â±", "±"),
    ("Ã—", "×"),
    ("âˆ’", "-"),
    ("â€“", "-"),
    ("â€”", "-"),
    ("â‰¤", "≤"),
    ("â‰¥", "≥"),
    ("\u00a0", " "),
)

FULLWIDTH_TRANS = str.maketrans("０１２３４５６７８９．－＋％，", "0123456789.-+%,")

# Exact Decimal SI dimensional registry: unit_key -> (dimension, factor_to_si_base, offset_to_si_base)
# For affine temperature units: base = (val * factor) + offset; inverse: val = (base - offset) / factor.
DIM_UNITS: Dict[str, Tuple[str, Decimal, Decimal]] = {
    # Mass concentration (base: mg/L == ug/mL == ppm)
    "pg/ml": ("mass_conc", Decimal("0.000001"), Decimal("0")),
    "ng/l": ("mass_conc", Decimal("0.000001"), Decimal("0")),
    "ng/ml": ("mass_conc", Decimal("0.001"), Decimal("0")),
    "ug/l": ("mass_conc", Decimal("0.001"), Decimal("0")),
    "ppb": ("mass_conc", Decimal("0.001"), Decimal("0")),
    "ug/ml": ("mass_conc", Decimal("1"), Decimal("0")),
    "mg/l": ("mass_conc", Decimal("1"), Decimal("0")),
    "ppm": ("mass_conc", Decimal("1"), Decimal("0")),
    "g/l": ("mass_conc", Decimal("1000"), Decimal("0")),
    "mg/ml": ("mass_conc", Decimal("1000"), Decimal("0")),
    "kg/m3": ("mass_conc", Decimal("1000"), Decimal("0")),
    "g/m3": ("mass_conc", Decimal("1"), Decimal("0")),
    "mg/m3": ("mass_conc", Decimal("0.001"), Decimal("0")),
    "ug/m3": ("mass_conc", Decimal("0.000001"), Decimal("0")),
    # Mass fraction (base: mg/kg == ug/g)
    "ng/g": ("mass_frac", Decimal("0.001"), Decimal("0")),
    "ug/kg": ("mass_frac", Decimal("0.001"), Decimal("0")),
    "ug/g": ("mass_frac", Decimal("1"), Decimal("0")),
    "mg/kg": ("mass_frac", Decimal("1"), Decimal("0")),
    "mg/g": ("mass_frac", Decimal("1000"), Decimal("0")),
    "g/kg": ("mass_frac", Decimal("1000"), Decimal("0")),
    "wt%": ("mass_frac", Decimal("10000"), Decimal("0")),
    # Mass (base: g)
    "ng": ("mass", Decimal("1e-9"), Decimal("0")),
    "ug": ("mass", Decimal("1e-6"), Decimal("0")),
    "mg": ("mass", Decimal("0.001"), Decimal("0")),
    "g": ("mass", Decimal("1"), Decimal("0")),
    "kg": ("mass", Decimal("1000"), Decimal("0")),
    "t": ("mass", Decimal("1000000"), Decimal("0")),
    # Volume (base: L)
    "nl": ("volume", Decimal("1e-9"), Decimal("0")),
    "ul": ("volume", Decimal("1e-6"), Decimal("0")),
    "ml": ("volume", Decimal("0.001"), Decimal("0")),
    "l": ("volume", Decimal("1"), Decimal("0")),
    "m3": ("volume", Decimal("1000"), Decimal("0")),
    # Molarity (base: mol/L)
    "pm": ("molarity", Decimal("1e-12"), Decimal("0")),
    "nm": ("molarity", Decimal("1e-9"), Decimal("0")),
    "um": ("molarity", Decimal("1e-6"), Decimal("0")),
    "mm": ("molarity", Decimal("0.001"), Decimal("0")),
    "m": ("molarity", Decimal("1"), Decimal("0")),
    "mol/l": ("molarity", Decimal("1"), Decimal("0")),
    "mmol/l": ("molarity", Decimal("0.001"), Decimal("0")),
    "umol/l": ("molarity", Decimal("1e-6"), Decimal("0")),
    "nmol/l": ("molarity", Decimal("1e-9"), Decimal("0")),
    # Length (base: m) — note lowercase collisions handled via raw-case alias in _lookup_unit
    "pm_len": ("length", Decimal("1e-12"), Decimal("0")),
    "nm_len": ("length", Decimal("1e-9"), Decimal("0")),
    "um_len": ("length", Decimal("1e-6"), Decimal("0")),
    "mm_len": ("length", Decimal("0.001"), Decimal("0")),
    "cm": ("length", Decimal("0.01"), Decimal("0")),
    "m_len": ("length", Decimal("1"), Decimal("0")),
    "km": ("length", Decimal("1000"), Decimal("0")),
    # Time (base: s)
    "ms": ("time", Decimal("0.001"), Decimal("0")),
    "s": ("time", Decimal("1"), Decimal("0")),
    "sec": ("time", Decimal("1"), Decimal("0")),
    "min": ("time", Decimal("60"), Decimal("0")),
    "h": ("time", Decimal("3600"), Decimal("0")),
    "hr": ("time", Decimal("3600"), Decimal("0")),
    "d": ("time", Decimal("86400"), Decimal("0")),
    "day": ("time", Decimal("86400"), Decimal("0")),
    # Temperature (base: K)
    "k": ("temp", Decimal("1"), Decimal("0")),
    "degc": ("temp", Decimal("1"), Decimal("273.15")),
    "c": ("temp", Decimal("1"), Decimal("273.15")),
    "degf": ("temp", Decimal("5") / Decimal("9"), Decimal("459.67") * Decimal("5") / Decimal("9")),
    "f": ("temp", Decimal("5") / Decimal("9"), Decimal("459.67") * Decimal("5") / Decimal("9")),
    # Pressure (base: Pa)
    "pa": ("pressure", Decimal("1"), Decimal("0")),
    "kpa": ("pressure", Decimal("1000"), Decimal("0")),
    "mpa": ("pressure", Decimal("1000000"), Decimal("0")),
    "bar": ("pressure", Decimal("100000"), Decimal("0")),
    "mbar": ("pressure", Decimal("100"), Decimal("0")),
    "atm": ("pressure", Decimal("101325"), Decimal("0")),
    "mmhg": ("pressure", Decimal("133.322387415"), Decimal("0")),
    "torr": ("pressure", Decimal("133.322387415"), Decimal("0")),
    # Energy (base: J)
    "j": ("energy", Decimal("1"), Decimal("0")),
    "kj": ("energy", Decimal("1000"), Decimal("0")),
    "mj": ("energy", Decimal("1000000"), Decimal("0")),
    "cal": ("energy", Decimal("4.184"), Decimal("0")),
    "kcal": ("energy", Decimal("4184"), Decimal("0")),
    "ev": ("energy", Decimal("1.602176634e-19"), Decimal("0")),
    # Power (base: W)
    "mw": ("power", Decimal("0.001"), Decimal("0")),
    "w": ("power", Decimal("1"), Decimal("0")),
    "kw": ("power", Decimal("1000"), Decimal("0")),
    "mw_mega": ("power", Decimal("1000000"), Decimal("0")),
    # Fraction (base: fraction)
    "%": ("fraction", Decimal("0.01"), Decimal("0")),
    "‰": ("fraction", Decimal("0.001"), Decimal("0")),
    "fraction": ("fraction", Decimal("1"), Decimal("0")),
}

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _repair_mojibake(s: str) -> str:
    out = s.translate(FULLWIDTH_TRANS)
    for bad, good in MOJIBAKE_MAP:
        out = out.replace(bad, good)
    return re.sub(r"\s+", " ", out).strip()


def _canon_unit_key(u: str) -> str:
    s = _repair_mojibake(u).replace("μ", "u").replace("µ", "u").replace("℃", "degC").replace("°C", "degC").replace("°F", "degF")
    s = re.sub(r"\s*/\s*", "/", s).strip()
    if s in {"MW"}:
        return "mw_mega"
    if s in {"mW"}:
        return "mw"
    if s in {"pm", "nm", "um", "mm", "m"}:
        return f"{s}_len"
    if s in {"pM", "nM", "uM", "mM", "M"}:
        return s.lower()
    return s.lower()


def _convert_decimal(val: Decimal, src_u: str, tgt_u: str) -> Tuple[Optional[Decimal], Optional[Decimal], Optional[Decimal], Optional[str]]:
    """Return (converted_val, factor, offset, error_reason) using exact Decimal arithmetic."""
    sk = _canon_unit_key(src_u)
    tk = _canon_unit_key(tgt_u)
    if sk == tk:
        return val, Decimal("1"), Decimal("0"), None
    if sk not in DIM_UNITS or tk not in DIM_UNITS:
        return None, None, None, "UNSUPPORTED_UNIT"
    sd, sf, so = DIM_UNITS[sk]
    td, tf, to = DIM_UNITS[tk]
    if sd != td:
        if {sd, td} == {"mass_conc", "molarity"}:
            return None, None, None, "AMBIGUOUS_UNIT_NO_MOLAR_MASS"
        return None, None, None, "DIMENSION_MISMATCH"
    # out = ((val * sf + so) - to) / tf  ==> factor = sf/tf, offset = (so - to)/tf
    factor = sf / tf
    offset = (so - to) / tf
    out = val * factor + offset
    return out, factor, offset, None


def _fmt_decimal(d: Decimal) -> str:
    if d == 0:
        return "0"
    ad = abs(d)
    if Decimal("0.0001") <= ad < Decimal("1000000000"):
        q = d.quantize(Decimal("0.0000000001"), rounding=ROUND_HALF_UP) if abs(d.as_tuple().exponent) > 10 else d
        s = format(q, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s
    s = f"{d:.10g}"
    return "0" if s == "-0" else s


def _canon_key(val: str) -> str:
    s = _repair_mojibake(val).lower()
    return re.sub(r"[\s_\-]+", "", s)


def _normalize_date(raw: str) -> Optional[str]:
    s = _repair_mojibake(raw).strip()
    if not s:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    # Excel serial date (1899-12-30 epoch)
    if re.match(r"^\d{5}(?:\.0+)?$", s):
        serial = int(float(s))
        if 20000 <= serial <= 70000:
            d = dt.date(1899, 12, 30) + dt.timedelta(days=serial)
            return d.isoformat()
    m1 = re.match(r"^(\d{4})[./](\d{1,2})[./](\d{1,2})$", s)
    if m1:
        y, mo, da = int(m1.group(1)), int(m1.group(2)), int(m1.group(3))
        try:
            return dt.date(y, mo, da).isoformat()
        except ValueError:
            return None
    m2 = re.match(r"^(\d{4})(\d{2})(\d{2})$", s)
    if m2:
        try:
            return dt.date(int(m2.group(1)), int(m2.group(2)), int(m2.group(3))).isoformat()
        except ValueError:
            return None
    m3 = re.match(r"^(\d{1,2})[\s\-]([A-Za-z]{3})[a-z]*[\s\-](\d{4})$", s)
    if m3 and m3.group(2).lower() in MONTH_MAP:
        try:
            return dt.date(int(m3.group(3)), MONTH_MAP[m3.group(2).lower()], int(m3.group(1))).isoformat()
        except ValueError:
            return None
    return None


def _to_decimal_clean(s: str) -> Optional[Decimal]:
    t = s.strip().replace("−", "-")
    try:
        d = Decimal(t)
        return d if d.is_finite() else None
    except InvalidOperation:
        return None


def _parse_numeric_cell(val: str, delim: str = ",", allow_inline_unit: bool = True) -> Tuple[Optional[Decimal], Optional[str], List[str]]:
    """
    Parse cleaned numeric cell into (Decimal | None, inline_unit | None, flags[]).
    Preserves mean±SD outside this function before calling.
    """
    flags: List[str] = []
    s = _repair_mojibake(val).strip()
    if not s:
        return None, None, flags

    # Strip trailing footnote markers (e.g., 12.5*, 12.5a)
    m_fn = FOOTNOTE_NUM_RE.match(s)
    if m_fn and m_fn.group(2).lower() not in {"e", "k", "m", "g", "s", "h", "d"}:
        s = m_fn.group(1)
        flags.append(f"FOOTNOTE_STRIPPED({m_fn.group(2)})")

    # Scientific notation with ×10^
    m_sci = SCI_MULT_RE.match(s)
    if m_sci:
        mant = m_sci.group(1).replace("−", "-")
        if delim == ";" and "," in mant and "." not in mant:
            mant = mant.replace(",", ".")
        else:
            mant = mant.replace(",", "")
        exp = m_sci.group(2).replace("−", "-")
        d = _to_decimal_clean(f"{mant}e{exp}")
        if d is not None:
            flags.append("SCI_NOTATION_NORMALIZED")
            return d, None, flags

    # Inline unit extraction (e.g. "500 ug/L")
    if allow_inline_unit:
        m_iu = INLINE_UNIT_RE.match(s)
        if m_iu:
            num_part, unit_part = m_iu.group(1), m_iu.group(2)
            if delim == ";" and "," in num_part and "." not in num_part:
                num_part = num_part.replace(",", ".")
            else:
                num_part = num_part.replace(",", "")
            d = _to_decimal_clean(num_part)
            if d is not None and _canon_unit_key(unit_part) in DIM_UNITS:
                return d, unit_part, flags

    # Thousands vs European decimal comma
    norm = s.replace("−", "-")
    if delim == ";" and re.match(r"^[+\-]?\d+,\d+$", norm):
        norm = norm.replace(",", ".")
        flags.append("DECIMAL_COMMA_NORMALIZED")
    else:
        norm = norm.replace(",", "")

    d = _to_decimal_clean(norm)
    return d, None, flags


def _compute_outlier_flags(vals: List[float]) -> Tuple[Optional[Tuple[float, float]], Optional[Tuple[float, float]], Optional[float], Optional[float]]:
    """Return (mild_iqr_bounds, extreme_iqr_bounds, median, mad) for advisory review."""
    if len(vals) < 4:
        return None, None, None, None
    svals = sorted(vals)
    n = len(svals)
    q1 = svals[n // 4]
    q3 = svals[(3 * n) // 4]
    iqr = q3 - q1
    mild = (q1 - 1.5 * iqr, q3 + 1.5 * iqr) if iqr > 0 else None
    extreme = (q1 - 3.0 * iqr, q3 + 3.0 * iqr) if iqr > 0 else None
    med = statistics.median(svals)
    mad = statistics.median([abs(x - med) for x in svals])
    return mild, extreme, med, mad


def _load_rules(profile: Dict[str, Any], rules_path: Optional[Path], input_file_arg: Optional[str]) -> Dict[str, Any]:
    rules: Dict[str, Any] = {
        "input_file": None,
        "input_files": None,
        "sheet_name": None,
        "primary_keys": [],
        "column_rename": {},
        "numeric_columns": [],
        "date_columns": [],
        "unit_column": None,
        "value_column": None,
        "metric_column": None,
        "target_unit": None,
        "per_metric_units": {},
        "per_metric_rules": {},
        "qc_bounds": {},
        "sentinel_values": sorted(DEFAULT_SENTINEL_TOKENS),
        "keep_policy": "most_complete",
        "out_of_range_policy": "flag_and_null",
        "allow_imputation": False,
        "output_csv_name": "cleaned_data.csv",
        "include_qc_flag_column": True,
    }
    meta = profile.get("case_metadata") or {}
    for k in ("primary_keys", "key_columns"):
        if isinstance(meta.get(k), list) and meta[k]:
            rules["primary_keys"] = [str(x) for x in meta[k]]
    for k in ("metric_column", "per_metric_rules", "date_columns", "input_file", "input_files"):
        if meta.get(k) is not None:
            rules[k] = meta[k]
    for rd in profile.get("rule_docs") or []:
        if rd.get("kind") == "json" and isinstance(rd.get("data"), dict):
            d = rd["data"]
            for field in list(rules.keys()):
                if field in d and d[field] is not None:
                    rules[field] = d[field]
    for field in ("unit_rules", "qc_rules", "workorder", "cleaning_workorder"):
        sub = meta.get(field)
        if isinstance(sub, dict):
            for k, v in sub.items():
                if k in rules and v is not None:
                    rules[k] = v
    if rules_path and rules_path.is_file():
        override = json.loads(rules_path.read_text(encoding="utf-8"))
        if isinstance(override, dict):
            rules.update({k: v for k, v in override.items() if v is not None})
    if input_file_arg:
        rules["input_file"] = input_file_arg
        rules["input_files"] = None
    return rules


def _read_table_rows(table_prof: Dict[str, Any], sheet_name: Optional[str] = None) -> Tuple[List[str], List[Dict[str, str]], List[str], str]:
    p = Path(table_prof["path"])
    if table_prof.get("format") == "xlsx" or p.suffix.lower() == ".xlsx":
        raw_hdrs, data_rows, preamble = read_xlsx_sheet(p, sheet_name)
        headers = [_repair_mojibake(h) for h in raw_hdrs]
        records = [{headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))} for r in data_rows]
        return headers, records, preamble, ","

    raw = p.read_bytes()
    enc = table_prof.get("encoding", "utf-8-sig")
    text = raw.decode("latin-1", errors="replace") if enc == "latin-1-fallback" else raw.decode(enc, errors="replace")
    all_lines = text.splitlines()
    start_idx = int(table_prof.get("header_row_index") or 0)
    preamble = list(table_prof.get("preamble_lines") or [])
    delim = table_prof.get("delimiter", ",")
    reader = csv.reader(io.StringIO("\n".join(all_lines[start_idx:])), delimiter=delim)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        return [], [], preamble, delim
    headers = [_repair_mojibake(h) for h in rows[0]]
    records = []
    for row in rows[1:]:
        padded = row + [""] * max(0, len(headers) - len(row))
        records.append({headers[i]: padded[i] for i in range(len(headers))})
    return headers, records, preamble, delim


def _semantic_contract_value(key: str, summary: Dict[str, Any], rules: Dict[str, Any], dup_groups: List[Dict[str, Any]], conversions: List[Dict[str, Any]], defect_ledger: Dict[str, Dict[str, int]], human_confirm: List[str], out_csv_name: str) -> Any:
    kl = key.lower()
    if "dup" in kl:
        return dup_groups
    if "unit" in kl and "map" not in kl and "path" not in kl:
        return conversions
    if "rule" in kl:
        return rules
    if "metric" in kl or "reconcil" in kl or "summary" in kl:
        return summary
    if "anomal" in kl or "defect" in kl or "issue" in kl:
        return defect_ledger
    if "confirm" in kl or "review" in kl:
        return human_confirm
    if "report" in kl:
        return "data_quality_report.md"
    if "log" in kl:
        return "cleaning_log.json"
    if "map" in kl:
        return "unit_conversion_map.json"
    if "data" in kl or "clean" in kl or "csv" in kl or "file" in kl:
        return out_csv_name
    return summary


def run_cleaning(
    profile_path: Path,
    rules_path: Optional[Path],
    out_dir: Path,
    input_file_arg: Optional[str] = None,
    out_csv_arg: Optional[str] = None,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    rules = _load_rules(profile, rules_path, input_file_arg)

    all_tabs = profile.get("tabular_files") or []
    data_tabs = [t for t in all_tabs if t.get("role", "data") == "data"] or all_tabs
    if not data_tabs:
        raise ValueError("No tabular input files found in cleaning_profile.json.")

    selected_profs: List[Dict[str, Any]] = []
    if isinstance(rules.get("input_files"), list) and rules["input_files"]:
        for want in rules["input_files"]:
            match = next((t for t in all_tabs if t["file"] == want or Path(t["file"]).name == Path(str(want)).name), None)
            if match:
                selected_profs.append(match)
    elif rules.get("input_file"):
        want = str(rules["input_file"])
        match = next((t for t in all_tabs if t["file"] == want or Path(t["file"]).name == Path(want).name), None)
        if match:
            selected_profs.append(match)
    if not selected_profs:
        selected_profs = [data_tabs[0]]

    multi_table = len(selected_profs) > 1
    rename_map: Dict[str, str] = rules.get("column_rename") or {}
    combined_raw_headers: List[str] = []
    raw_records_tagged: List[Tuple[str, int, str, Dict[str, str]]] = []  # (src_file, ridx, delim, rec)
    all_preamble: Dict[str, List[str]] = {}
    for tp in selected_profs:
        rh, recs, pre, delim = _read_table_rows(tp, rules.get("sheet_name"))
        if pre:
            all_preamble[tp["file"]] = pre
        for h in rh:
            if h not in combined_raw_headers:
                combined_raw_headers.append(h)
        for idx, rec in enumerate(recs, start=2 + len(pre)):
            raw_records_tagged.append((tp["file"], idx, delim, rec))

    headers = [rename_map.get(h, h) for h in combined_raw_headers]
    if multi_table and "_source_file" not in headers:
        headers.append("_source_file")

    sentinel_set = {str(s).strip().lower() for s in (rules.get("sentinel_values") or DEFAULT_SENTINEL_TOKENS)}
    unit_col = rules.get("unit_column")
    value_col = rules.get("value_column")
    metric_col = rules.get("metric_column")
    target_unit = rules.get("target_unit")
    per_metric_units: Dict[str, Dict[str, Any]] = rules.get("per_metric_units") or {}
    per_metric_rules: Dict[str, Dict[str, Any]] = rules.get("per_metric_rules") or {}
    qc_bounds: Dict[str, Dict[str, Any]] = rules.get("qc_bounds") or {}
    date_cols: List[str] = list(rules.get("date_columns") or [])
    oor_policy = str(rules.get("out_of_range_policy") or "flag_and_null")

    # Auto-detect numeric columns if not explicitly provided
    numeric_cols: List[str] = list(rules.get("numeric_columns") or [])
    if not numeric_cols and raw_records_tagged:
        for orig_h, h in zip(combined_raw_headers, headers):
            if h in (rules.get("primary_keys") or []) or h in {unit_col, metric_col, "_source_file"} or h in date_cols:
                continue
            vals = [_repair_mojibake(r.get(orig_h, "")) for _, _, _, r in raw_records_tagged if _repair_mojibake(r.get(orig_h, ""))]
            if not vals:
                continue
            hits = 0
            for v in vals:
                if LOD_RE.match(v) or v.lower() in sentinel_set or MEAN_SD_RE.match(v):
                    hits += 1
                else:
                    d_try, _, _ = _parse_numeric_cell(v)
                    if d_try is not None:
                        hits += 1
            if hits >= max(1, int(0.6 * len(vals))):
                numeric_cols.append(h)

    cleaning_events: List[Dict[str, Any]] = []
    unit_conversions: List[Dict[str, Any]] = []
    needs_human_confirmation: List[str] = []
    uncertainty: List[str] = []
    defect_ledger: Dict[str, Dict[str, int]] = {}

    def _bump_defect(col: str, cat: str) -> None:
        defect_ledger.setdefault(col, {})
        defect_ledger[col][cat] = defect_ledger[col].get(cat, 0) + 1

    missing_events = 0
    below_lod_events = 0
    sentinel_events = 0
    invalid_oor_events = 0
    true_zero_count = 0
    aggregate_preserved_count = 0
    date_conversions = 0

    normalized_rows: List[Tuple[int, Dict[str, str], List[str]]] = []

    for src_file, ridx, delim, raw_rec in raw_records_tagged:
        row: Dict[str, str] = {}
        flags: List[str] = []
        for orig_h in combined_raw_headers:
            h = rename_map.get(orig_h, orig_h)
            val_raw = raw_rec.get(orig_h, "")
            val = _repair_mojibake(val_raw)
            if val != val_raw.strip():
                cleaning_events.append({"row": ridx, "source": src_file, "column": h, "action": "text_mojibake_whitespace_repair", "before": val_raw, "after": val})
            row[h] = val
        if multi_table:
            row["_source_file"] = src_file

        # Date column normalization -> ISO-8601
        for dcol in date_cols:
            if dcol in row and row[dcol] != "":
                low_d = row[dcol].lower()
                if low_d in DEFAULT_MISSING_TOKENS:
                    row[dcol] = ""
                    missing_events += 1
                    flags.append(f"{dcol}:MISSING_VALUE")
                    _bump_defect(dcol, "MISSING_VALUE")
                    continue
                iso = _normalize_date(row[dcol])
                if iso and iso != row[dcol]:
                    cleaning_events.append({"row": ridx, "column": dcol, "action": "date_iso8601_normalize", "before": row[dcol], "after": iso})
                    row[dcol] = iso
                    date_conversions += 1
                    flags.append(f"{dcol}:DATE_NORMALIZED")
                elif not iso:
                    flags.append(f"{dcol}:UNPARSED_DATE({row[dcol]})")
                    _bump_defect(dcol, "UNPARSED_DATE")

        # Resolve per-row metric rule if long-format table
        row_metric_name = row.get(metric_col, "").strip() if (metric_col and metric_col in row) else ""
        row_metric_rule = per_metric_rules.get(row_metric_name) if row_metric_name else None
        row_sentinels = set(sentinel_set)
        if row_metric_rule and isinstance(row_metric_rule.get("sentinel_values"), list):
            row_sentinels.update(str(x).strip().lower() for x in row_metric_rule["sentinel_values"])

        extracted_inline_units: Dict[str, str] = {}

        # 1. Inspect numeric columns
        for col in numeric_cols:
            if col not in row:
                continue
            val = row[col]
            low = val.lower()
            if low in DEFAULT_MISSING_TOKENS:
                row[col] = ""
                missing_events += 1
                flags.append(f"{col}:MISSING_VALUE")
                _bump_defect(col, "MISSING_VALUE")
                cleaning_events.append({"row": ridx, "column": col, "action": "normalize_missing_no_impute", "before": val, "after": ""})
            elif LOD_RE.match(val):
                row[col] = ""
                below_lod_events += 1
                flags.append(f"{col}:BELOW_LOD({val})")
                _bump_defect(col, "BELOW_LOD")
                cleaning_events.append({"row": ridx, "column": col, "action": "preserve_below_lod_no_impute", "before": val, "after": ""})
            elif low in row_sentinels:
                row[col] = ""
                sentinel_events += 1
                flags.append(f"{col}:SENTINEL_MISSING({val})")
                _bump_defect(col, "SENTINEL_MISSING")
                cleaning_events.append({"row": ridx, "column": col, "action": "clear_sentinel_no_impute", "before": val, "after": ""})
            elif MEAN_SD_RE.match(val):
                aggregate_preserved_count += 1
                flags.append(f"{col}:AGGREGATE_MEAN_SD_PRESERVED")
                _bump_defect(col, "AGGREGATE_MEAN_SD_PRESERVED")
                row[col] = val.replace("+/-", "±").replace("+-", "±")
            else:
                dec_v, inline_u, pflags = _parse_numeric_cell(val, delim=delim, allow_inline_unit=True)
                flags.extend(f"{col}:{pf}" for pf in pflags)
                if dec_v is None:
                    row[col] = ""
                    invalid_oor_events += 1
                    flags.append(f"{col}:NON_NUMERIC_INVALID({val})")
                    _bump_defect(col, "NON_NUMERIC_INVALID")
                    cleaning_events.append({"row": ridx, "column": col, "action": "flag_non_numeric_no_impute", "before": val, "after": ""})
                else:
                    if dec_v == 0:
                        true_zero_count += 1
                    row[col] = _fmt_decimal(dec_v)
                    if inline_u:
                        extracted_inline_units[col] = inline_u

        # 2. Reversible exact Decimal unit conversions
        eff_target_unit = (row_metric_rule.get("target_unit") if row_metric_rule else None) or target_unit
        if unit_col and value_col and eff_target_unit and unit_col in row and value_col in row and row[value_col] != "":
            src_u_raw = extracted_inline_units.get(value_col) or row[unit_col]
            dec_num = _to_decimal_clean(row[value_col])
            if dec_num is not None and src_u_raw:
                if _canon_unit_key(src_u_raw) != _canon_unit_key(str(eff_target_unit)):
                    # Check explicit factor override in row_metric_rule first
                    if row_metric_rule and row_metric_rule.get("factor") is not None:
                        factor_d = Decimal(str(row_metric_rule["factor"]))
                        offset_d = Decimal(str(row_metric_rule.get("offset", 0)))
                        conv_d = dec_num * factor_d + offset_d
                        err_reason = None
                    else:
                        conv_d, factor_d, offset_d, err_reason = _convert_decimal(dec_num, src_u_raw, str(eff_target_unit))
                    if err_reason is None and conv_d is not None and factor_d is not None and offset_d is not None:
                        unit_conversions.append({
                            "row": ridx,
                            "column": value_col,
                            "before_value": float(dec_num),
                            "before_unit": src_u_raw,
                            "factor": float(factor_d),
                            "offset": float(offset_d),
                            "after_value": float(conv_d),
                            "after_unit": str(eff_target_unit),
                        })
                        row[value_col] = _fmt_decimal(conv_d)
                        row[unit_col] = str(eff_target_unit)
                        flags.append(f"{value_col}:UNIT_CONVERTED({src_u_raw}->{eff_target_unit})")
                    else:
                        msg = f"Row {ridx}: {err_reason} converting '{src_u_raw}' -> '{eff_target_unit}'; left unconverted."
                        needs_human_confirmation.append(msg)
                        uncertainty.append(msg)
                        flags.append(f"{value_col}:{err_reason}({src_u_raw})")
                        _bump_defect(value_col, err_reason or "AMBIGUOUS_UNIT")
                elif row[unit_col] != str(eff_target_unit):
                    row[unit_col] = str(eff_target_unit)

        for mcol, mspec in per_metric_units.items():
            if mcol in row and row[mcol] != "":
                dec_num = _to_decimal_clean(row[mcol])
                src_u = extracted_inline_units.get(mcol) or str(mspec.get("from_unit", ""))
                tgt_u = str(mspec.get("to_unit", ""))
                if dec_num is not None and tgt_u:
                    if mspec.get("factor") is not None:
                        factor_d = Decimal(str(mspec["factor"]))
                        offset_d = Decimal(str(mspec.get("offset", 0)))
                        conv_d = dec_num * factor_d + offset_d
                        err_reason = None
                    else:
                        conv_d, factor_d, offset_d, err_reason = _convert_decimal(dec_num, src_u, tgt_u)
                    if err_reason is None and conv_d is not None and factor_d is not None and offset_d is not None:
                        unit_conversions.append({
                            "row": ridx,
                            "column": mcol,
                            "before_value": float(dec_num),
                            "before_unit": src_u,
                            "factor": float(factor_d),
                            "offset": float(offset_d),
                            "after_value": float(conv_d),
                            "after_unit": tgt_u,
                        })
                        row[mcol] = _fmt_decimal(conv_d)
                        flags.append(f"{mcol}:UNIT_CONVERTED({src_u}->{tgt_u})")
                    else:
                        msg = f"Row {ridx} col '{mcol}': {err_reason} ({src_u} -> {tgt_u}); left unconverted."
                        needs_human_confirmation.append(msg)
                        uncertainty.append(msg)
                        flags.append(f"{mcol}:{err_reason}")
                        _bump_defect(mcol, err_reason or "AMBIGUOUS_UNIT")

        # 3. QC physical/domain bounds check (wide qc_bounds & long per_metric_rules)
        bound_checks: List[Tuple[str, Dict[str, Any]]] = list(qc_bounds.items())
        if row_metric_rule and value_col and value_col in row:
            if row_metric_rule.get("min") is not None or row_metric_rule.get("max") is not None:
                bound_checks.append((value_col, {"min": row_metric_rule.get("min"), "max": row_metric_rule.get("max")}))
        for col, bspec in bound_checks:
            if col not in row or row[col] == "":
                continue
            dec_num = _to_decimal_clean(row[col])
            if dec_num is None:
                continue
            lo = bspec.get("min")
            hi = bspec.get("max")
            violated = (lo is not None and dec_num < Decimal(str(lo))) or (hi is not None and dec_num > Decimal(str(hi)))
            if violated:
                invalid_oor_events += 1
                flags.append(f"{col}:QC_OUT_OF_RANGE({row[col]})")
                _bump_defect(col, "QC_OUT_OF_RANGE")
                cleaning_events.append({
                    "row": ridx,
                    "column": col,
                    "action": f"qc_out_of_range_{oor_policy}",
                    "before": row[col],
                    "after": "" if oor_policy == "flag_and_null" else row[col],
                    "bounds": bspec,
                })
                if oor_policy == "flag_and_null":
                    row[col] = ""

        normalized_rows.append((ridx, row, flags))

    # 4. Exact & Near-Duplicate Deduplication
    pkeys = [k for k in (rules.get("primary_keys") or []) if k in headers]
    keep_policy = str(rules.get("keep_policy") or "most_complete")
    exact_dups_removed = 0
    near_dups_removed = 0
    duplicate_groups: List[Dict[str, Any]] = []
    cmp_cols = [h for h in headers if h != "_source_file"]

    seen_exact: Dict[Tuple[str, ...], int] = {}
    after_exact: List[Tuple[int, Dict[str, str], List[str]]] = []
    for ridx, row, flags in normalized_rows:
        sig = tuple(row.get(h, "") for h in cmp_cols)
        if sig in seen_exact:
            exact_dups_removed += 1
            duplicate_groups.append({
                "type": "exact",
                "kept_row": seen_exact[sig],
                "dropped_row": ridx,
                "primary_key": {k: row.get(k, "") for k in pkeys} if pkeys else None,
            })
            cleaning_events.append({"row": ridx, "column": "*", "action": "drop_exact_duplicate", "kept_row": seen_exact[sig]})
        else:
            seen_exact[sig] = ridx
            after_exact.append((ridx, row, flags))

    final_rows: List[Tuple[int, Dict[str, str], List[str]]] = []
    if pkeys and keep_policy != "keep_both_flagged":
        by_key: Dict[Tuple[str, ...], List[Tuple[int, Dict[str, str], List[str]]]] = {}
        key_order: List[Tuple[str, ...]] = []
        for item in after_exact:
            _, row, _ = item
            k_sig = tuple(_canon_key(row.get(k, "")) for k in pkeys)
            if k_sig not in by_key:
                by_key[k_sig] = []
                key_order.append(k_sig)
            by_key[k_sig].append(item)

        for k_sig in key_order:
            group = by_key[k_sig]
            if len(group) == 1:
                final_rows.append(group[0])
                continue
            if keep_policy == "most_complete":
                winner = max(group, key=lambda it: (sum(1 for h in cmp_cols if it[1].get(h, "") != ""), -len(it[2]), -it[0]))
            elif keep_policy == "last":
                winner = group[-1]
            else:
                winner = group[0]
            conflicts: Dict[str, List[str]] = {}
            for h in cmp_cols:
                if h in pkeys:
                    continue
                distinct = sorted({it[1].get(h, "") for it in group if it[1].get(h, "") != ""})
                if len(distinct) > 1:
                    conflicts[h] = distinct
            if conflicts:
                msg = f"Near-duplicate key {k_sig} had conflicting non-key values {conflicts}; kept row {winner[0]} by policy='{keep_policy}'."
                needs_human_confirmation.append(msg)
                uncertainty.append(msg)
                winner[2].append("NEAR_DUP_CONFLICT_REVIEW")
            for it in group:
                if it[0] != winner[0]:
                    near_dups_removed += 1
                    duplicate_groups.append({
                        "type": "near_duplicate",
                        "kept_row": winner[0],
                        "dropped_row": it[0],
                        "canonical_key": list(k_sig),
                        "keep_policy": keep_policy,
                        "conflicts": conflicts,
                    })
                    cleaning_events.append({
                        "row": it[0],
                        "column": ",".join(pkeys),
                        "action": "drop_near_duplicate",
                        "kept_row": winner[0],
                        "keep_policy": keep_policy,
                    })
            final_rows.append(winner)
    else:
        final_rows = after_exact

    # 5. Advisory Statistical Outlier Diagnostics (IQR + Modified Z-score via MAD, NEVER deletes/modifies)
    advisory_outliers = 0
    for col in numeric_cols:
        if col not in headers:
            continue
        col_vals: List[float] = []
        for _, row, _ in final_rows:
            dv = _to_decimal_clean(row.get(col, ""))
            if dv is not None:
                col_vals.append(float(dv))
        mild, extreme, med, mad = _compute_outlier_flags(col_vals)
        if mild is None and mad in (None, 0.0):
            continue
        for _, row, flags in final_rows:
            dv = _to_decimal_clean(row.get(col, ""))
            if dv is None:
                continue
            fv = float(dv)
            hit_reason = []
            if extreme is not None and (fv < extreme[0] or fv > extreme[1]):
                hit_reason.append("EXTREME_IQR")
            elif mild is not None and (fv < mild[0] or fv > mild[1]):
                hit_reason.append("MILD_IQR")
            if med is not None and mad is not None and mad > 0:
                mz = 0.6745 * (fv - med) / mad
                if abs(mz) > 3.5:
                    hit_reason.append(f"MAD_Z={mz:.2f}")
            if hit_reason:
                advisory_outliers += 1
                flags.append(f"{col}:STAT_OUTLIER_REVIEW({'/'.join(hit_reason)})")
                _bump_defect(col, "STAT_OUTLIER_REVIEW")

    # 6. Emit cleaned CSV (UTF-8 without BOM)
    out_csv_name = out_csv_arg or str(rules.get("output_csv_name") or "cleaned_data.csv")
    include_flags = bool(rules.get("include_qc_flag_column", True))
    cleaned_csv = out_dir / out_csv_name
    cleaned_csv.parent.mkdir(parents=True, exist_ok=True)
    out_headers = headers + (["_qc_flags"] if include_flags else [])
    with cleaned_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=out_headers)
        writer.writeheader()
        for _, row, flags in final_rows:
            out_row = {h: row.get(h, "") for h in headers}
            if include_flags:
                out_row["_qc_flags"] = "; ".join(flags) if flags else "OK"
            writer.writerow(out_row)

    if not include_flags:
        qc_sidecar = out_dir / "cleaned_data_qc.csv"
        with qc_sidecar.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=headers + ["_qc_flags"])
            writer.writeheader()
            for _, row, flags in final_rows:
                out_row = {h: row.get(h, "") for h in headers}
                out_row["_qc_flags"] = "; ".join(flags) if flags else "OK"
                writer.writerow(out_row)

    # 7. Column-level missing counts directly from final cleaned rows
    missing_by_col = {h: sum(1 for _, row, _ in final_rows if row.get(h, "") == "") for h in headers}

    summary_metrics = {
        "rows_raw": len(raw_records_tagged),
        "rows_cleaned": len(final_rows),
        "exact_duplicates_removed": exact_dups_removed,
        "near_duplicates_removed": near_dups_removed,
        "total_duplicates_removed": exact_dups_removed + near_dups_removed,
        "missing_events_detected": missing_events,
        "below_lod_events_detected": below_lod_events,
        "sentinel_events_detected": sentinel_events,
        "invalid_out_of_range_events": invalid_oor_events,
        "true_zero_values_preserved": true_zero_count,
        "aggregate_mean_sd_preserved": aggregate_preserved_count,
        "date_conversions_applied": date_conversions,
        "advisory_outliers_flagged": advisory_outliers,
        "unit_conversions_applied": len(unit_conversions),
        "imputation_applied": False,
        "missing_by_column": missing_by_col,
    }

    rules_hash = hashlib.sha256(json.dumps(rules, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    reproducibility = {
        "python_version": sys.version.split()[0],
        "source_files": [{"file": tp["file"], "sha256": tp["sha256"]} for tp in selected_profs],
        "rules_sha256": rules_hash,
        "preamble_lines_skipped": all_preamble,
    }

    (out_dir / "unit_conversion_map.json").write_text(
        json.dumps({"conversions": unit_conversions, "count": len(unit_conversions)}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    log_payload = {
        "case_id": profile.get("case_id", ""),
        "source_files": [tp["file"] for tp in selected_profs],
        "source_file": selected_profs[0]["file"],
        "source_sha256": selected_profs[0]["sha256"],
        "reproducibility": reproducibility,
        "rules_applied": rules,
        "summary_metrics": summary_metrics,
        "defect_ledger": defect_ledger,
        "duplicate_groups": duplicate_groups,
        "unit_conversions": unit_conversions,
        "events": cleaning_events,
        "needs_human_confirmation": needs_human_confirmation,
    }
    (out_dir / "cleaning_log.json").write_text(json.dumps(log_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 8. Data Quality Report
    rep_lines = [
        f"# Data Quality & Cleaning Reconciliation Report (`{profile.get('case_id', '')}`)",
        "",
        "## 1. Source Provenance & Integrity",
        f"- Source file(s): `{[tp['file'] for tp in selected_profs]}`",
        f"- Primary SHA-256: `{selected_profs[0]['sha256']}` | Rules SHA-256: `{rules_hash}`",
        f"- Encoding: `{selected_profs[0].get('encoding', 'xlsx')}` | Delimiter: `{selected_profs[0].get('delimiter', 'n/a')}`",
        "- Raw input mutation: **NONE** (read-only)",
        "- Imputation policy: **ZERO SILENT IMPUTATION** (`imputation_applied = false`).",
        "",
        "## 2. Reconciled Row & QC Counts",
        f"- `rows_raw`: {summary_metrics['rows_raw']}",
        f"- `exact_duplicates_removed`: {summary_metrics['exact_duplicates_removed']}",
        f"- `near_duplicates_removed`: {summary_metrics['near_duplicates_removed']}",
        f"- `rows_cleaned`: {summary_metrics['rows_cleaned']}",
        f"- `missing_events_detected`: {summary_metrics['missing_events_detected']}",
        f"- `below_lod_events_detected`: {summary_metrics['below_lod_events_detected']}",
        f"- `sentinel_events_detected`: {summary_metrics['sentinel_events_detected']}",
        f"- `invalid_out_of_range_events`: {summary_metrics['invalid_out_of_range_events']}",
        f"- `true_zero_values_preserved`: {summary_metrics['true_zero_values_preserved']}",
        f"- `aggregate_mean_sd_preserved`: {summary_metrics['aggregate_mean_sd_preserved']}",
        f"- `date_conversions_applied`: {summary_metrics['date_conversions_applied']}",
        f"- `advisory_outliers_flagged`: {summary_metrics['advisory_outliers_flagged']}",
        f"- `unit_conversions_applied`: {summary_metrics['unit_conversions_applied']}",
        "",
        "## 3. Column-Level Missingness in Cleaned Table",
        "| Column | Empty/Missing Cells | Missing Rate |",
        "|---|---|---|",
    ]
    denom = max(1, len(final_rows))
    for h in headers:
        mc = missing_by_col[h]
        rep_lines.append(f"| `{h}` | {mc} | {mc / denom * 100:.2f}% |")
    if defect_ledger:
        rep_lines.append("\n## 4. Defect Ledger (Column × Category)")
        for col, cats in sorted(defect_ledger.items()):
            rep_lines.append(f"- `{col}`: {cats}")
    if needs_human_confirmation:
        rep_lines.append("\n## 5. Items Requiring Human Confirmation")
        for item in needs_human_confirmation:
            rep_lines.append(f"- {item}")
    (out_dir / "data_quality_report.md").write_text("\n".join(rep_lines) + "\n", encoding="utf-8")

    # 9. Harbor result.json with semantic output_contract mapping
    result_obj: Dict[str, Any] = {
        "case_id": profile.get("case_id", ""),
        "status": "success" if len(final_rows) > 0 else "partial",
        "cleaned_data_path": out_csv_name,
        "cleaning_log_path": "cleaning_log.json",
        "unit_conversion_map_path": "unit_conversion_map.json",
        "data_quality_report_path": "data_quality_report.md",
        "summary_metrics": summary_metrics,
        "defect_ledger": defect_ledger,
        "rules_applied": rules,
        "reproducibility": reproducibility,
        "needs_human_confirmation": needs_human_confirmation,
        "sources": [{"file": tp["file"], "sha256": tp["sha256"]} for tp in selected_profs],
        "uncertainty": uncertainty or ["Published aggregate values retained as reported; no unstated population statistics inferred and no missing/invalid values imputed."],
        "change_records": [
            f"Cleaned {len(selected_profs)} source table(s) -> {out_csv_name} ({summary_metrics['rows_raw']} -> {summary_metrics['rows_cleaned']} rows).",
            f"Applied {summary_metrics['unit_conversions_applied']} reversible unit conversions, {date_conversions} date normalizations, and removed {summary_metrics['total_duplicates_removed']} duplicates.",
        ],
    }
    for ck in profile.get("output_contract_keys") or []:
        if ck not in result_obj:
            result_obj[ck] = _semantic_contract_value(ck, summary_metrics, rules, duplicate_groups, unit_conversions, defect_ledger, needs_human_confirmation, out_csv_name)
    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary_metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute deterministic scientific data cleaning workorder (v2).")
    parser.add_argument("--profile", default="/app/work/clean/cleaning_profile.json")
    parser.add_argument("--rules", default=None)
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--input-file", default=None, help="Optional explicit input tabular file name")
    parser.add_argument("--out-csv", default=None, help="Optional output cleaned CSV filename")
    args = parser.parse_args()
    sm = run_cleaning(
        Path(args.profile),
        Path(args.rules) if args.rules else None,
        Path(args.out_dir),
        input_file_arg=args.input_file,
        out_csv_arg=args.out_csv,
    )
    print(json.dumps(sm, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
