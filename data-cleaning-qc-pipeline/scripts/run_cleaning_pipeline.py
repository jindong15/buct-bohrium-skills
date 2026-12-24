#!/usr/bin/env python3
"""
run_cleaning_pipeline.py — v3 workorder-driven scientific data cleaning & QC engine
for data-cleaning-qc-pipeline (challenge-a0e888fa).

Pure Python 3.8+ stdlib. Key v3 capabilities:
- Auto-seeds qc_bounds, per_metric_rules, and primary_keys from parsed_dictionary
  and column header units (e.g. `strength (MPa)`) before applying explicit workorders.
- Fixes wide-table inline-unit silent corruption: converts inline units against column
  target units (explicit > header unit > dictionary) and explicitly flags unconverted
  or mismatched units for human confirmation.
- Fixes FOOTNOTE_NUM_RE unit collision so single-letter SI units (`100L`, `25C`, `50W`,
  `10J`, `5A`, `3V`, `2M`, `10F`) are never stripped as footnotes.
- Supports SI negative-exponent & superscript unit notation (`mg·L⁻¹`, `ug L-1`,
  `kg·m⁻³`) plus expanded units (GPa/hPa/psi, mg/dL, g/cm3, mA/V/Hz, kJ/mol, etc.).
- Fixes long-format outlier detection to compute Tukey IQR & MAD Z-score PER METRIC GROUP
  rather than pooling incompatible scales.
- Emits applied_rules.json, reproduce.sh, downstream_readiness summary, structured
  Markdown report tables, strictly finite JSON (allow_nan=False), and --sync-result.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import math
import re
import shlex
import shutil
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
# Inline unit supports `500 ug/L`, `500 ug·L⁻¹`, `500 ug L-1`, `25300 kPa`, `100L`
INLINE_UNIT_RE = re.compile(
    r"^([+\-−]?\d+(?:[.,]\d+)?(?:[eE][+\-]?\d+)?)\s*"
    r"([A-Za-zμµ°℃‰%/][A-Za-z0-9μµ°℃‰%/^·⋅\-\s⁻¹⁻²⁻³²³]{0,18})$"
)
# Symbol footnotes always stripped; single-letter checked against CASE_SENSITIVE_UNIT_LETTERS & DIM_UNITS
SYM_FOOTNOTE_RE = re.compile(r"^([+\-−]?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+\-]?\d+)?)([\*†‡§#]+)$")
ALPHA_FOOTNOTE_RE = re.compile(r"^([+\-−]?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+\-]?\d+)?)([a-zA-Z])$")
CASE_SENSITIVE_UNIT_LETTERS = {"L", "C", "F", "K", "W", "J", "A", "V", "M", "N", "T", "g", "m", "s", "h", "d", "t", "l", "e", "E"}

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
    "ug/dl": ("mass_conc", Decimal("0.01"), Decimal("0")),
    "mg/dl": ("mass_conc", Decimal("10"), Decimal("0")),
    "g/dl": ("mass_conc", Decimal("10000"), Decimal("0")),
    "g/l": ("mass_conc", Decimal("1000"), Decimal("0")),
    "mg/ml": ("mass_conc", Decimal("1000"), Decimal("0")),
    "kg/m3": ("mass_conc", Decimal("1000"), Decimal("0")),
    "g/m3": ("mass_conc", Decimal("1"), Decimal("0")),
    "mg/m3": ("mass_conc", Decimal("0.001"), Decimal("0")),
    "ug/m3": ("mass_conc", Decimal("0.000001"), Decimal("0")),
    "g/cm3": ("mass_conc", Decimal("1000000"), Decimal("0")),
    "g/ml": ("mass_conc", Decimal("1000000"), Decimal("0")),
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
    # Area (base: m2)
    "mm2": ("area", Decimal("1e-6"), Decimal("0")),
    "cm2": ("area", Decimal("1e-4"), Decimal("0")),
    "m2": ("area", Decimal("1"), Decimal("0")),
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
    # Length (base: m)
    "pm_len": ("length", Decimal("1e-12"), Decimal("0")),
    "nm_len": ("length", Decimal("1e-9"), Decimal("0")),
    "um_len": ("length", Decimal("1e-6"), Decimal("0")),
    "mm_len": ("length", Decimal("0.001"), Decimal("0")),
    "cm": ("length", Decimal("0.01"), Decimal("0")),
    "m_len": ("length", Decimal("1"), Decimal("0")),
    "km": ("length", Decimal("1000"), Decimal("0")),
    # Time (base: s)
    "ns": ("time", Decimal("1e-9"), Decimal("0")),
    "us": ("time", Decimal("1e-6"), Decimal("0")),
    "ms": ("time", Decimal("0.001"), Decimal("0")),
    "s": ("time", Decimal("1"), Decimal("0")),
    "sec": ("time", Decimal("1"), Decimal("0")),
    "min": ("time", Decimal("60"), Decimal("0")),
    "h": ("time", Decimal("3600"), Decimal("0")),
    "hr": ("time", Decimal("3600"), Decimal("0")),
    "d": ("time", Decimal("86400"), Decimal("0")),
    "day": ("time", Decimal("86400"), Decimal("0")),
    "wk": ("time", Decimal("604800"), Decimal("0")),
    # Temperature (base: K)
    "k": ("temp", Decimal("1"), Decimal("0")),
    "degc": ("temp", Decimal("1"), Decimal("273.15")),
    "c": ("temp", Decimal("1"), Decimal("273.15")),
    "degf": ("temp", Decimal("5") / Decimal("9"), Decimal("459.67") * Decimal("5") / Decimal("9")),
    "f": ("temp", Decimal("5") / Decimal("9"), Decimal("459.67") * Decimal("5") / Decimal("9")),
    # Pressure (base: Pa)
    "pa": ("pressure", Decimal("1"), Decimal("0")),
    "hpa": ("pressure", Decimal("100"), Decimal("0")),
    "kpa": ("pressure", Decimal("1000"), Decimal("0")),
    "mpa": ("pressure", Decimal("1000000"), Decimal("0")),
    "gpa": ("pressure", Decimal("1000000000"), Decimal("0")),
    "bar": ("pressure", Decimal("100000"), Decimal("0")),
    "mbar": ("pressure", Decimal("100"), Decimal("0")),
    "atm": ("pressure", Decimal("101325"), Decimal("0")),
    "psi": ("pressure", Decimal("6894.757293168"), Decimal("0")),
    "mmhg": ("pressure", Decimal("133.322387415"), Decimal("0")),
    "torr": ("pressure", Decimal("133.322387415"), Decimal("0")),
    # Energy (base: J)
    "j": ("energy", Decimal("1"), Decimal("0")),
    "kj": ("energy", Decimal("1000"), Decimal("0")),
    "mj": ("energy", Decimal("1000000"), Decimal("0")),
    "cal": ("energy", Decimal("4.184"), Decimal("0")),
    "kcal": ("energy", Decimal("4184"), Decimal("0")),
    "ev": ("energy", Decimal("1.602176634e-19"), Decimal("0")),
    # Molar energy (base: J/mol)
    "j/mol": ("molar_energy", Decimal("1"), Decimal("0")),
    "kj/mol": ("molar_energy", Decimal("1000"), Decimal("0")),
    "cal/mol": ("molar_energy", Decimal("4.184"), Decimal("0")),
    "kcal/mol": ("molar_energy", Decimal("4184"), Decimal("0")),
    # Specific energy (base: J/kg)
    "j/kg": ("specific_energy", Decimal("1"), Decimal("0")),
    "kj/kg": ("specific_energy", Decimal("1000"), Decimal("0")),
    "j/g": ("specific_energy", Decimal("1000"), Decimal("0")),
    "kj/g": ("specific_energy", Decimal("1000000"), Decimal("0")),
    # Power (base: W)
    "mw": ("power", Decimal("0.001"), Decimal("0")),
    "w": ("power", Decimal("1"), Decimal("0")),
    "kw": ("power", Decimal("1000"), Decimal("0")),
    "mw_mega": ("power", Decimal("1000000"), Decimal("0")),
    # Current (base: A)
    "ua": ("current", Decimal("1e-6"), Decimal("0")),
    "ma": ("current", Decimal("0.001"), Decimal("0")),
    "a": ("current", Decimal("1"), Decimal("0")),
    # Voltage (base: V)
    "uv": ("voltage", Decimal("1e-6"), Decimal("0")),
    "mv": ("voltage", Decimal("0.001"), Decimal("0")),
    "v": ("voltage", Decimal("1"), Decimal("0")),
    "kv": ("voltage", Decimal("1000"), Decimal("0")),
    # Frequency (base: Hz)
    "hz": ("frequency", Decimal("1"), Decimal("0")),
    "khz": ("frequency", Decimal("1000"), Decimal("0")),
    "mhz": ("frequency", Decimal("1000000"), Decimal("0")),
    "ghz": ("frequency", Decimal("1000000000"), Decimal("0")),
    # Fraction (base: fraction)
    "%": ("fraction", Decimal("0.01"), Decimal("0")),
    "‰": ("fraction", Decimal("0.001"), Decimal("0")),
    "fraction": ("fraction", Decimal("1"), Decimal("0")),
}

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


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
    path.write_text(json.dumps(_sanitize_json(obj), ensure_ascii=False, indent=indent, allow_nan=False) + "\n", encoding="utf-8")


def _repair_mojibake(s: str) -> str:
    out = s.translate(FULLWIDTH_TRANS)
    for bad, good in MOJIBAKE_MAP:
        out = out.replace(bad, good)
    return re.sub(r"\s+", " ", out).strip()


def _canon_unit_key(u: str) -> str:
    s = _repair_mojibake(u)
    s = s.replace("μ", "u").replace("µ", "u").replace("℃", "degC").replace("°C", "degC").replace("°F", "degF")
    s = s.replace("⁻¹", "^-1").replace("⁻²", "^-2").replace("⁻³", "^-3").replace("²", "2").replace("³", "3")
    s = s.replace("·", " ").replace("⋅", " ")
    s = re.sub(r"\s+", " ", s).strip()

    low_alias = s.lower()
    if low_alias in {"deg c", "° c", "celsius", "degree celsius"}:
        return "degc"
    if low_alias in {"deg f", "° f", "fahrenheit", "degree fahrenheit"}:
        return "degf"
    if low_alias == "kelvin":
        return "k"
    if low_alias in {"hours", "hour", "hrs"}:
        return "h"
    if low_alias in {"mins", "minutes", "minute"}:
        return "min"
    if low_alias in {"seconds", "second", "secs"}:
        return "s"
    if low_alias in {"days", "day"}:
        return "d"
    if low_alias in {"weeks", "week", "wk"}:
        return "wk"

    # Convert SI negative-exponent form: "mg L^-1" / "mg L-1" -> "mg/L", "kg m^-3" -> "kg/m3"
    m_neg = re.match(r"^([A-Za-z]+)\s+([A-Za-z]+)\s*\^?\s*-([123])$", s)
    if m_neg:
        exp = "" if m_neg.group(3) == "1" else m_neg.group(3)
        s = f"{m_neg.group(1)}/{m_neg.group(2)}{exp}"
    s = re.sub(r"\s*/\s*", "/", s).strip()

    if s == "MW":
        return "mw_mega"
    if s == "mW":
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
    if re.match(r"^\d{5}(?:\.0+)?$", s):
        serial = int(float(s))
        if 20000 <= serial <= 70000:
            return (dt.date(1899, 12, 30) + dt.timedelta(days=serial)).isoformat()
    m1 = re.match(r"^(\d{4})[./](\d{1,2})[./](\d{1,2})$", s)
    if m1:
        try:
            return dt.date(int(m1.group(1)), int(m1.group(2)), int(m1.group(3))).isoformat()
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
    Safely avoids stripping single-letter SI units as footnotes.
    """
    flags: List[str] = []
    s = _repair_mojibake(val).strip()
    if not s:
        return None, None, flags

    # Symbol footnotes always stripped (e.g., 12.5*, 12.5†)
    m_sym = SYM_FOOTNOTE_RE.match(s)
    if m_sym:
        s = m_sym.group(1)
        flags.append(f"FOOTNOTE_STRIPPED({m_sym.group(2)})")

    # Scientific notation with ×10^
    m_sci = SCI_MULT_RE.match(s)
    if m_sci:
        mant = m_sci.group(1).replace("−", "-")
        mant = mant.replace(",", ".") if (delim == ";" and "," in mant and "." not in mant) else mant.replace(",", "")
        exp = m_sci.group(2).replace("−", "-")
        d = _to_decimal_clean(f"{mant}e{exp}")
        if d is not None:
            flags.append("SCI_NOTATION_NORMALIZED")
            return d, None, flags

    # Inline unit extraction BEFORE single-letter footnote stripping (handles `100L`, `500 ug·L⁻¹`, `25300 kPa`)
    if allow_inline_unit:
        m_iu = INLINE_UNIT_RE.match(s)
        if m_iu:
            num_part, unit_part = m_iu.group(1), m_iu.group(2).strip()
            if _canon_unit_key(unit_part) in DIM_UNITS:
                num_clean = num_part.replace(",", ".") if (delim == ";" and "," in num_part and "." not in num_part) else num_part.replace(",", "")
                d = _to_decimal_clean(num_clean)
                if d is not None:
                    return d, unit_part, flags

    # Single-letter footnote check: NEVER strip if in CASE_SENSITIVE_UNIT_LETTERS or DIM_UNITS
    m_afn = ALPHA_FOOTNOTE_RE.match(s)
    if m_afn:
        suf = m_afn.group(2)
        if suf not in CASE_SENSITIVE_UNIT_LETTERS and _canon_unit_key(suf) not in DIM_UNITS:
            s = m_afn.group(1)
            flags.append(f"FOOTNOTE_STRIPPED({suf})")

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


def _ci_lookup(d: Dict[str, Any], key: str) -> Optional[Any]:
    if key in d:
        return d[key]
    ck = _canon_key(key)
    for k, v in d.items():
        if _canon_key(k) == ck:
            return v
    return None


def _ci_lookup_key_and_val(d: Dict[str, Any], key: str) -> Tuple[Optional[str], Optional[Any]]:
    if key in d:
        return key, d[key]
    ck = _canon_key(key)
    for k, v in d.items():
        if _canon_key(k) == ck:
            return k, v
    return None, None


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

    # Auto-seed defaults from parsed_dictionary (lowest priority; explicit workorder overrides)
    parsed_dict: Dict[str, Dict[str, Any]] = profile.get("parsed_dictionary") or {}
    auto_pks: List[str] = []
    for cname, spec in parsed_dict.items():
        if spec.get("is_primary_key") and cname not in auto_pks:
            auto_pks.append(cname)
        if spec.get("min") is not None or spec.get("max") is not None:
            b: Dict[str, Any] = {}
            if spec.get("min") is not None:
                b["min"] = spec["min"]
            if spec.get("max") is not None:
                b["max"] = spec["max"]
            rules["qc_bounds"][cname] = b
        pm_entry: Dict[str, Any] = {}
        if spec.get("unit"):
            pm_entry["target_unit"] = spec["unit"]
        if spec.get("min") is not None:
            pm_entry["min"] = spec["min"]
        if spec.get("max") is not None:
            pm_entry["max"] = spec["max"]
        if spec.get("sentinel_values"):
            pm_entry["sentinel_values"] = spec["sentinel_values"]
        if pm_entry:
            rules["per_metric_rules"][cname] = pm_entry
    if auto_pks:
        rules["primary_keys"] = auto_pks

    meta = profile.get("case_metadata") or {}
    for k in ("primary_keys", "key_columns", "id_columns", "dedup_keys", "unique_keys"):
        if isinstance(meta.get(k), list) and meta[k]:
            rules["primary_keys"] = [str(x) for x in meta[k]]
    if isinstance(meta.get("unique_key"), str) and meta["unique_key"].strip():
        rules["primary_keys"] = [meta["unique_key"].strip()]

    for k in ("metric_column", "date_columns", "input_file", "input_files"):
        if meta.get(k) is not None:
            rules[k] = meta[k]
    if isinstance(meta.get("per_metric_rules"), dict):
        rules["per_metric_rules"].update(meta["per_metric_rules"])

    for rd in profile.get("rule_docs") or []:
        if rd.get("kind") == "json" and isinstance(rd.get("data"), dict):
            d = rd["data"]
            for field in list(rules.keys()):
                if field in d and d[field] is not None:
                    if isinstance(rules[field], dict) and isinstance(d[field], dict):
                        rules[field] = {**rules[field], **d[field]}
                    else:
                        rules[field] = d[field]
    for field in ("unit_rules", "qc_rules", "workorder", "cleaning_workorder"):
        sub = meta.get(field)
        if isinstance(sub, dict):
            for k, v in sub.items():
                if k in rules and v is not None:
                    if isinstance(rules[k], dict) and isinstance(v, dict):
                        rules[k] = {**rules[k], **v}
                    else:
                        rules[k] = v
    if rules_path and rules_path.is_file():
        override = json.loads(rules_path.read_text(encoding="utf-8"))
        if isinstance(override, dict):
            for k, v in override.items():
                if v is None:
                    continue
                if k in rules and isinstance(rules[k], dict) and isinstance(v, dict):
                    rules[k] = {**rules[k], **v}
                else:
                    rules[k] = v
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


def _semantic_contract_value(
    key: str,
    want_type: str,
    summary: Dict[str, Any],
    rules: Dict[str, Any],
    dup_groups: List[Dict[str, Any]],
    conversions: List[Dict[str, Any]],
    defect_ledger: Dict[str, Dict[str, int]],
    downstream: Dict[str, Any],
    human_confirm: List[str],
    out_csv_name: str,
) -> Tuple[Any, str]:
    kl = key.lower()
    if "dup" in kl:
        return dup_groups, "semantic:duplicate_groups"
    if "unit" in kl and "map" not in kl and "path" not in kl:
        return conversions, "semantic:unit_conversions"
    if "rule" in kl:
        return (rules if want_type != "string" else "applied_rules.json"), "semantic:applied_rules"
    if "readiness" in kl or "downstream" in kl:
        return downstream, "semantic:downstream_readiness"
    if "metric" in kl or "reconcil" in kl or "summary" in kl:
        return summary, "semantic:summary_metrics"
    if "anomal" in kl or "defect" in kl or "issue" in kl:
        return defect_ledger, "semantic:defect_ledger"
    if "confirm" in kl or "review" in kl or "uncertain" in kl or "limit" in kl:
        return human_confirm, "semantic:needs_human_confirmation"
    if "repro" in kl or "script" in kl or "code" in kl:
        return "reproduce.sh", "semantic:reproduce_script"
    if "report" in kl:
        return "data_quality_report.md", "semantic:data_quality_report"
    if "log" in kl:
        return "cleaning_log.json", "semantic:cleaning_log"
    if "map" in kl:
        return "unit_conversion_map.json", "semantic:unit_conversion_map"
    if "data" in kl or "clean" in kl or "csv" in kl or "file" in kl:
        return out_csv_name, "semantic:cleaned_data_path"
    return summary, "fallback:summary_metrics"


def _compute_downstream_readiness(final_rows: List[Tuple[int, Dict[str, str], List[str]]], numeric_cols: List[str], headers: List[str]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for col in numeric_cols:
        if col not in headers:
            continue
        vals: List[float] = []
        n_miss = 0
        n_agg = 0
        for _, row, _ in final_rows:
            s = row.get(col, "").strip()
            if s == "":
                n_miss += 1
            elif MEAN_SD_RE.match(s):
                n_agg += 1
            else:
                dv = _to_decimal_clean(s)
                if dv is not None:
                    vals.append(float(dv))
        if vals:
            sv = sorted(vals)
            n = len(sv)
            q1, med, q3 = sv[n // 4], statistics.median(sv), sv[(3 * n) // 4]
            iqr = q3 - q1
            zv = (sv[0] == sv[-1])
            out[col] = {
                "n_valid": n,
                "n_missing": n_miss,
                "n_aggregate_preserved": n_agg,
                "min": round(sv[0], 6),
                "median": round(med, 6),
                "iqr": round(iqr, 6),
                "max": round(sv[-1], 6),
                "zero_variance": zv,
                "skew_note": "constant" if zv else ("near_symmetric" if abs(((sv[0] + sv[-1]) / 2.0) - med) <= max(1e-9, iqr) else "possible_skew_review"),
            }
        else:
            out[col] = {
                "n_valid": 0,
                "n_missing": n_miss,
                "n_aggregate_preserved": n_agg,
                "min": None, "median": None, "iqr": None, "max": None,
                "zero_variance": None,
                "skew_note": "aggregate_only_no_inferred_stats" if n_agg > 0 else "no_numeric_values",
            }
    return out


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


def run_cleaning(
    profile_path: Path,
    rules_path: Optional[Path],
    out_dir: Path,
    input_file_arg: Optional[str] = None,
    out_csv_arg: Optional[str] = None,
    repro_cmd: str = "",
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
    raw_records_tagged: List[Tuple[str, int, str, Dict[str, str]]] = []
    all_preamble: Dict[str, List[str]] = {}
    header_units_by_col: Dict[str, str] = {}
    for tp in selected_profs:
        rh, recs, pre, delim = _read_table_rows(tp, rules.get("sheet_name"))
        if pre:
            all_preamble[tp["file"]] = pre
        for orig_h, hu in (tp.get("header_units") or {}).items():
            mapped_h = rename_map.get(_repair_mojibake(orig_h), _repair_mojibake(orig_h))
            header_units_by_col[mapped_h] = hu
        for h in rh:
            if h not in combined_raw_headers:
                combined_raw_headers.append(h)
        for idx, rec in enumerate(recs, start=2 + len(pre)):
            raw_records_tagged.append((tp["file"], idx, delim, rec))

    headers = [rename_map.get(h, h) for h in combined_raw_headers]
    if multi_table and "_source_file" not in headers:
        headers.append("_source_file")

    # Derive per-column target units: explicit per_metric_units > per_metric_rules > header_units > parsed_dictionary
    parsed_dict: Dict[str, Dict[str, Any]] = profile.get("parsed_dictionary") or {}
    per_metric_units: Dict[str, Dict[str, Any]] = rules.get("per_metric_units") or {}
    per_metric_rules: Dict[str, Dict[str, Any]] = rules.get("per_metric_rules") or {}
    qc_bounds: Dict[str, Dict[str, Any]] = rules.get("qc_bounds") or {}
    sentinel_set = {str(s).strip().lower() for s in (rules.get("sentinel_values") or DEFAULT_SENTINEL_TOKENS)}
    unit_col = rules.get("unit_column")
    value_col = rules.get("value_column")
    metric_col = rules.get("metric_column")
    target_unit = rules.get("target_unit")
    date_cols: List[str] = list(rules.get("date_columns") or [])
    oor_policy = str(rules.get("out_of_range_policy") or "flag_and_null")

    def _col_target_unit(col_name: str) -> Optional[str]:
        mu = _ci_lookup(per_metric_units, col_name)
        if isinstance(mu, dict) and mu.get("to_unit"):
            return str(mu["to_unit"])
        mr = _ci_lookup(per_metric_rules, col_name)
        if isinstance(mr, dict) and mr.get("target_unit"):
            return str(mr["target_unit"])
        hu = _ci_lookup(header_units_by_col, col_name)
        if hu:
            return str(hu)
        pd_spec = _ci_lookup(parsed_dict, col_name)
        if isinstance(pd_spec, dict) and pd_spec.get("unit"):
            return str(pd_spec["unit"])
        return None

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

        # Date normalization -> ISO-8601
        for dcol in date_cols:
            if dcol in row and row[dcol] != "":
                if row[dcol].lower() in DEFAULT_MISSING_TOKENS:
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

        # Resolve per-row metric rule (case-insensitive) for long-format table
        row_metric_name = row.get(metric_col, "").strip() if (metric_col and metric_col in row) else ""
        row_metric_rule = _ci_lookup(per_metric_rules, row_metric_name) if row_metric_name else None
        row_sentinels = set(sentinel_set)
        if isinstance(row_metric_rule, dict) and isinstance(row_metric_rule.get("sentinel_values"), list):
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
        handled_unit_cols: Set[str] = set()
        eff_target_unit = (row_metric_rule.get("target_unit") if isinstance(row_metric_rule, dict) else None) or target_unit
        if unit_col and value_col and eff_target_unit and unit_col in row and value_col in row and row[value_col] != "":
            handled_unit_cols.add(value_col)
            src_u_raw = extracted_inline_units.get(value_col) or row[unit_col]
            dec_num = _to_decimal_clean(row[value_col])
            if dec_num is not None and src_u_raw:
                if _canon_unit_key(src_u_raw) != _canon_unit_key(str(eff_target_unit)):
                    if isinstance(row_metric_rule, dict) and row_metric_rule.get("factor") is not None:
                        factor_d = Decimal(str(row_metric_rule["factor"]))
                        offset_d = Decimal(str(row_metric_rule.get("offset", 0)))
                        conv_d = dec_num * factor_d + offset_d
                        err_reason = None
                    else:
                        conv_d, factor_d, offset_d, err_reason = _convert_decimal(dec_num, src_u_raw, str(eff_target_unit))
                    if err_reason is None and conv_d is not None and factor_d is not None and offset_d is not None:
                        unit_conversions.append({
                            "row": ridx, "column": value_col,
                            "before_value": float(dec_num), "before_unit": src_u_raw,
                            "factor": float(factor_d), "offset": float(offset_d),
                            "after_value": float(conv_d), "after_unit": str(eff_target_unit),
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
            matched_col = mcol if mcol in row else next((h for h in headers if _canon_key(h) == _canon_key(mcol)), None)
            if matched_col and row[matched_col] != "":
                handled_unit_cols.add(matched_col)
                dec_num = _to_decimal_clean(row[matched_col])
                src_u = extracted_inline_units.get(matched_col) or str(mspec.get("from_unit", ""))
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
                            "row": ridx, "column": matched_col,
                            "before_value": float(dec_num), "before_unit": src_u,
                            "factor": float(factor_d), "offset": float(offset_d),
                            "after_value": float(conv_d), "after_unit": tgt_u,
                        })
                        row[matched_col] = _fmt_decimal(conv_d)
                        flags.append(f"{matched_col}:UNIT_CONVERTED({src_u}->{tgt_u})")
                    else:
                        msg = f"Row {ridx} col '{matched_col}': {err_reason} ({src_u} -> {tgt_u}); left unconverted."
                        needs_human_confirmation.append(msg)
                        uncertainty.append(msg)
                        flags.append(f"{matched_col}:{err_reason}")
                        _bump_defect(matched_col, err_reason or "AMBIGUOUS_UNIT")

        # 2b. Wide-table inline unit conversion / flagging (CRITICAL FIX: never drop inline units silently!)
        for col, inline_u in extracted_inline_units.items():
            if col in handled_unit_cols or row.get(col, "") == "":
                continue
            dec_num = _to_decimal_clean(row[col])
            if dec_num is None:
                continue
            tgt_u = _col_target_unit(col)
            if tgt_u:
                if _canon_unit_key(inline_u) == _canon_unit_key(tgt_u):
                    flags.append(f"{col}:INLINE_UNIT_MATCHED({inline_u})")
                    continue
                conv_d, factor_d, offset_d, err_reason = _convert_decimal(dec_num, inline_u, tgt_u)
                if err_reason is None and conv_d is not None and factor_d is not None and offset_d is not None:
                    unit_conversions.append({
                        "row": ridx, "column": col,
                        "before_value": float(dec_num), "before_unit": inline_u,
                        "factor": float(factor_d), "offset": float(offset_d),
                        "after_value": float(conv_d), "after_unit": tgt_u,
                    })
                    row[col] = _fmt_decimal(conv_d)
                    flags.append(f"{col}:UNIT_CONVERTED({inline_u}->{tgt_u})")
                else:
                    msg = f"Row {ridx} col '{col}': {err_reason} converting inline '{inline_u}' -> '{tgt_u}'; value retained in raw unit."
                    needs_human_confirmation.append(msg)
                    uncertainty.append(msg)
                    flags.append(f"{col}:{err_reason}({inline_u})")
                    _bump_defect(col, err_reason or "AMBIGUOUS_UNIT")
            else:
                msg = f"Row {ridx} col '{col}': inline unit '{inline_u}' stripped with no known target unit; verify column scale manually."
                needs_human_confirmation.append(msg)
                uncertainty.append(msg)
                flags.append(f"{col}:INLINE_UNIT_UNCONVERTED({inline_u})")
                _bump_defect(col, "INLINE_UNIT_UNCONVERTED")

        # 3. QC physical/domain bounds check (case-insensitive wide qc_bounds & long per_metric_rules)
        bound_checks: List[Tuple[str, Dict[str, Any]]] = []
        for col in headers:
            bspec = _ci_lookup(qc_bounds, col)
            if isinstance(bspec, dict):
                bound_checks.append((col, bspec))
        if isinstance(row_metric_rule, dict) and value_col and value_col in row:
            if row_metric_rule.get("min") is not None or row_metric_rule.get("max") is not None:
                bound_checks.append((value_col, {"min": row_metric_rule.get("min"), "max": row_metric_rule.get("max")}))
        for col, bspec in bound_checks:
            if col not in row or row[col] == "":
                continue
            dec_num = _to_decimal_clean(row[col])
            if dec_num is None:
                continue
            lo, hi = bspec.get("min"), bspec.get("max")
            violated = (lo is not None and dec_num < Decimal(str(lo))) or (hi is not None and dec_num > Decimal(str(hi)))
            if violated:
                invalid_oor_events += 1
                flags.append(f"{col}:QC_OUT_OF_RANGE({row[col]})")
                _bump_defect(col, "QC_OUT_OF_RANGE")
                cleaning_events.append({
                    "row": ridx, "column": col,
                    "action": f"qc_out_of_range_{oor_policy}",
                    "before": row[col],
                    "after": "" if oor_policy == "flag_and_null" else row[col],
                    "bounds": bspec,
                })
                if oor_policy == "flag_and_null":
                    row[col] = ""

        normalized_rows.append((ridx, row, flags))

    # 4. Exact & Near-Duplicate Deduplication
    pkeys = []
    for pk in (rules.get("primary_keys") or []):
        matched_pk = pk if pk in headers else next((h for h in headers if _canon_key(h) == _canon_key(pk)), None)
        if matched_pk and matched_pk not in pkeys:
            pkeys.append(matched_pk)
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
                        "row": it[0], "column": ",".join(pkeys),
                        "action": "drop_near_duplicate", "kept_row": winner[0], "keep_policy": keep_policy,
                    })
            final_rows.append(winner)
    else:
        final_rows = after_exact

    # 5. Advisory Statistical Outlier Diagnostics (CRITICAL FIX: grouped by metric_column for long-format!)
    advisory_outliers = 0
    for col in numeric_cols:
        if col not in headers:
            continue
        if metric_col and col == value_col and metric_col in headers:
            groups_idx: Dict[str, List[int]] = {}
            for i, (_, row, _) in enumerate(final_rows):
                mg = _canon_key(row.get(metric_col, "") or "__unknown__")
                groups_idx.setdefault(mg, []).append(i)
            row_partitions = list(groups_idx.values())
        else:
            row_partitions = [list(range(len(final_rows)))]

        for part_indices in row_partitions:
            col_vals: List[float] = []
            for pi in part_indices:
                dv = _to_decimal_clean(final_rows[pi][1].get(col, ""))
                if dv is not None:
                    col_vals.append(float(dv))
            mild, extreme, med, mad = _compute_outlier_flags(col_vals)
            if mild is None and mad in (None, 0.0):
                continue
            for pi in part_indices:
                _, row, flags = final_rows[pi]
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

    # Mirror to required /app/output/<custom>.csv if requested by task.md and not overridden
    if not out_csv_arg and out_csv_name == "cleaned_data.csv":
        for req_p in profile.get("required_output_files") or []:
            rname = Path(req_p).name
            if rname.lower().endswith(".csv") and rname not in {"cleaned_data.csv", "cleaned_data_qc.csv"}:
                shutil.copyfile(cleaned_csv, out_dir / rname)

    # 7. Missing counts & downstream statistical readiness
    missing_by_col = {h: sum(1 for _, row, _ in final_rows if row.get(h, "") == "") for h in headers}
    downstream = _compute_downstream_readiness(final_rows, numeric_cols, headers)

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

    _write_json(out_dir / "applied_rules.json", {"rules": rules, "rules_sha256": rules_hash, "header_units_detected": header_units_by_col})
    _write_json(out_dir / "unit_conversion_map.json", {"conversions": unit_conversions, "count": len(unit_conversions)})
    if not repro_cmd:
        repro_cmd = " ".join(shlex.quote(a) for a in ([sys.executable] + sys.argv))
    (out_dir / "reproduce.sh").write_text(f"#!/usr/bin/env bash\nset -euo pipefail\n{repro_cmd}\n", encoding="utf-8")

    log_payload = {
        "case_id": profile.get("case_id", ""),
        "source_files": [tp["file"] for tp in selected_profs],
        "source_file": selected_profs[0]["file"],
        "source_sha256": selected_profs[0]["sha256"],
        "reproducibility": reproducibility,
        "rules_applied": rules,
        "summary_metrics": summary_metrics,
        "defect_ledger": defect_ledger,
        "downstream_readiness": downstream,
        "duplicate_groups": duplicate_groups,
        "unit_conversions": unit_conversions,
        "events": cleaning_events,
        "needs_human_confirmation": needs_human_confirmation,
    }
    _write_json(out_dir / "cleaning_log.json", log_payload)

    # 8. Structured 8-Section Data Quality Report
    rep_lines = [
        f"# Data Quality & Cleaning Reconciliation Report (`{profile.get('case_id', '')}`)",
        "",
        "## 1. Source Provenance & Integrity",
        f"- Source file(s): `{[tp['file'] for tp in selected_profs]}`",
        f"- Primary SHA-256: `{selected_profs[0]['sha256']}` | Rules SHA-256: `{rules_hash}`",
        f"- Encoding: `{selected_profs[0].get('encoding', 'xlsx')}` | Delimiter: `{selected_profs[0].get('delimiter', 'n/a')}`",
        "- Raw input mutation: **NONE** (read-only)",
        "- Imputation policy: **ZERO SILENT IMPUTATION** (`imputation_applied = false`).",
        "- Status: **`" + ("success" if len(final_rows) > 0 else "partial") + "`**",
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
        "|---|---:|---:|",
    ]
    denom = max(1, len(final_rows))
    for h in headers:
        mc = missing_by_col[h]
        rep_lines.append(f"| `{h}` | {mc} | {mc / denom * 100:.2f}% |")

    rep_lines.extend(["", "## 4. Field × Category Defect Ledger"])
    if defect_ledger:
        rep_lines.extend(["| Column | Category | Count |", "|---|---|---:|"])
        for col, cats in sorted(defect_ledger.items()):
            for cat, cnt in sorted(cats.items()):
                rep_lines.append(f"| `{col}` | `{cat}` | {cnt} |")
    else:
        rep_lines.append("- No defect flags recorded.")

    rep_lines.extend(["", "## 5. Unit Conversion Summary (Reversible `Decimal` Math)"])
    if unit_conversions:
        rep_lines.extend(["| Row | Column | Before | After | Factor | Offset |", "|---:|---|---|---|---:|---:|"])
        for cv in unit_conversions[:50]:
            rep_lines.append(f"| {cv['row']} | `{cv['column']}` | {cv['before_value']} {cv['before_unit']} | {cv['after_value']} {cv['after_unit']} | {cv['factor']} | {cv['offset']} |")
        if len(unit_conversions) > 50:
            rep_lines.append(f"- ... ({len(unit_conversions) - 50} additional conversions in `unit_conversion_map.json`)")
    else:
        rep_lines.append("- No unit conversions applied.")

    rep_lines.extend(["", "## 6. Duplicate Resolution Log"])
    if duplicate_groups:
        rep_lines.extend(["| Type | Kept Row | Dropped Row | Key / Policy |", "|---|---:|---:|---|"])
        for dg in duplicate_groups[:50]:
            kinfo = dg.get("canonical_key") or dg.get("primary_key") or "-"
            rep_lines.append(f"| `{dg['type']}` | {dg['kept_row']} | {dg['dropped_row']} | `{kinfo}` ({dg.get('keep_policy', 'exact')}) |")
        if len(duplicate_groups) > 50:
            rep_lines.append(f"- ... ({len(duplicate_groups) - 50} additional duplicate rows in `cleaning_log.json`)")
    else:
        rep_lines.append("- No exact or near-duplicate rows removed.")

    rep_lines.extend(["", "## 7. Downstream Statistical Readiness (No Unstated Population Stats Inferred)"])
    if downstream:
        rep_lines.extend(["| Numeric Column | n_valid | n_missing | Agg Preserved | Min | Median | IQR | Max | Status |", "|---|---:|---:|---:|---:|---:|---:|---:|---|"])
        for col, dr in downstream.items():
            fmt = lambda v: "-" if v is None else f"{v:.4g}"
            rep_lines.append(f"| `{col}` | {dr['n_valid']} | {dr['n_missing']} | {dr['n_aggregate_preserved']} | {fmt(dr['min'])} | {fmt(dr['median'])} | {fmt(dr['iqr'])} | {fmt(dr['max'])} | `{dr['skew_note']}` |")
    else:
        rep_lines.append("- No numeric columns detected.")

    rep_lines.extend(["", "## 8. Items Requiring Human Confirmation"])
    if needs_human_confirmation:
        for item in needs_human_confirmation:
            rep_lines.append(f"- {item}")
    else:
        rep_lines.append("- None.")

    (out_dir / "data_quality_report.md").write_text("\n".join(rep_lines) + "\n", encoding="utf-8")

    # 9. Harbor result.json with schema-type-aware semantic output_contract mapping
    final_status = "success" if len(final_rows) > 0 else "partial"
    result_obj: Dict[str, Any] = {
        "case_id": profile.get("case_id", ""),
        "status": final_status,
        "cleaned_data_path": out_csv_name,
        "cleaning_log_path": "cleaning_log.json",
        "applied_rules_path": "applied_rules.json",
        "unit_conversion_map_path": "unit_conversion_map.json",
        "data_quality_report_path": "data_quality_report.md",
        "reproduce_script_path": "reproduce.sh",
        "summary_metrics": summary_metrics,
        "defect_ledger": defect_ledger,
        "downstream_readiness": downstream,
        "rules_applied": rules,
        "reproducibility": reproducibility,
        "needs_human_confirmation": needs_human_confirmation,
        "sources": [{"file": tp["file"], "sha256": tp["sha256"]} for tp in selected_profs],
        "uncertainty": uncertainty or (
            ["Empty or header-only source table produced 0 cleaned rows; verify input file."]
            if final_status == "partial"
            else ["Published aggregate values retained as reported; no unstated population statistics inferred and no missing/invalid values imputed."]
        ),
        "change_records": [
            f"Cleaned {len(selected_profs)} source table(s) -> {out_csv_name} ({summary_metrics['rows_raw']} -> {summary_metrics['rows_cleaned']} rows).",
            f"Applied {summary_metrics['unit_conversions_applied']} reversible unit conversions, {date_conversions} date normalizations, and removed {summary_metrics['total_duplicates_removed']} duplicates.",
        ],
    }
    schema_types = profile.get("output_contract_schema") or {}
    contract_mapping: Dict[str, str] = {}
    low_conf: List[str] = []
    for ck in profile.get("output_contract_keys") or []:
        if ck in result_obj:
            contract_mapping[ck] = "native_field"
            continue
        val, src_tag = _semantic_contract_value(
            ck, schema_types.get(ck, ""), summary_metrics, rules, duplicate_groups,
            unit_conversions, defect_ledger, downstream, needs_human_confirmation, out_csv_name,
        )
        result_obj[ck] = val
        contract_mapping[ck] = src_tag
        if src_tag.startswith("fallback:"):
            low_conf.append(ck)
    result_obj["contract_field_mapping"] = contract_mapping
    result_obj["low_confidence_fields"] = low_conf
    _write_json(out_dir / "result.json", result_obj)
    return summary_metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute deterministic scientific data cleaning workorder (v3).")
    parser.add_argument("--profile", default="/app/work/clean/cleaning_profile.json")
    parser.add_argument("--rules", default=None)
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--input-file", default=None, help="Optional explicit input tabular file name")
    parser.add_argument("--out-csv", default=None, help="Optional output cleaned CSV filename")
    parser.add_argument("--sync-result", default=None, help="Optional JSON patch file to merge into result.json")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    if args.sync_result:
        info = _sync_result_overrides(out_dir, Path(args.sync_result))
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    repro_cmd = " ".join(shlex.quote(a) for a in ([sys.executable] + sys.argv))
    sm = run_cleaning(
        Path(args.profile),
        Path(args.rules) if args.rules else None,
        out_dir,
        input_file_arg=args.input_file,
        out_csv_arg=args.out_csv,
        repro_cmd=repro_cmd,
    )
    print(json.dumps(sm, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
