#!/usr/bin/env python3
"""
inspect_viz_case.py (v4) — Profiles SQLite (.db/.sqlite/.sqlite3), CSV/TSV, and
pure-stdlib XLSX files for data-research-viz-pub (challenge-9562cc8d).

Upgrades over v1 (77.00 champion):
  - Pure-stdlib .xlsx reader + SQLite-vs-CSV snapshot_parity check.
  - Separates data tables from reference/data_dictionary tables.
  - Excludes ID columns (id, row_id, sequential 1..N integers).
  - Recognizes integer-coded class columns (target, class, y, cultivar, origin, variety, species).
  - Extracts measurement units from headers (`strength (MPa)`) and dictionary tables.
  - Plans publication-grade 2-panel (a + b) visualizations with rejected alternatives.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


MISSING_STRS = {"", "na", "n/a", "null", "none", "nan", "-", "--"}
REF_NAME_RE = re.compile(r"(dict|dictionary|meta|schema|codebook|rule|readme|provenance|note)", re.I)
REF_HDR_KEYS = {"column_name", "field_name", "field", "variable", "description", "unit", "data_type", "role"}
ID_NAME_RE = re.compile(r"^(?:id|row_id|index|idx|sample_id|record_id|obs_id|unnamed:?_?\d*)$", re.I)
CLASS_NAME_KWS = ("class", "species", "group", "type", "cultivar", "category", "label", "treatment", "target", "origin", "variety")
UNIT_HDR_RE = re.compile(r"^(.+?)\s*[\(\[（]([^\)\]）]{1,28})[\)\]）]\s*$")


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


def _to_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) if math.isfinite(float(v)) else None
    s = str(v).strip()
    if s.lower() in MISSING_STRS:
        return None
    try:
        x = float(s.replace(",", ""))
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def _classify_role(name: str, columns: List[str]) -> str:
    if REF_NAME_RE.search(Path(name).name.lower()):
        return "reference"
    norm = {re.sub(r"[\s\-]+", "_", c.strip().lower()) for c in columns if c.strip()}
    if len(norm & REF_HDR_KEYS) >= 2:
        return "reference"
    return "data"


def _is_id_column(col_name: str, non_null_vals: List[Any], valid_nums: List[float], n_rows: int) -> bool:
    if ID_NAME_RE.match(col_name.strip()):
        return True
    if n_rows >= 10 and len(valid_nums) == n_rows and all(abs(x - round(x)) < 1e-9 for x in valid_nums):
        ints = [int(round(x)) for x in valid_nums]
        if ints == list(range(1, n_rows + 1)) or ints == list(range(0, n_rows)):
            return True
    return False


def _extract_header_units(cols: List[str]) -> Dict[str, str]:
    units: Dict[str, str] = {}
    for c in cols:
        m = UNIT_HDR_RE.match(c.strip())
        if m:
            units[c] = m.group(2).strip()
    return units


def _extract_dict_units(cols: List[str], rows: List[Tuple[Any, ...]]) -> Dict[str, str]:
    lower = [c.strip().lower() for c in cols]
    fi = next((i for i, c in enumerate(lower) if c in ("column_name", "field_name", "field", "variable", "name", "column")), None)
    ui = next((i for i, c in enumerate(lower) if "unit" in c or "单位" in c), None)
    if fi is None or ui is None:
        return {}
    out: Dict[str, str] = {}
    for r in rows:
        fn = str(r[fi] if fi < len(r) and r[fi] is not None else "").strip()
        uv = str(r[ui] if ui < len(r) and r[ui] is not None else "").strip()
        if fn and uv and uv.lower() not in MISSING_STRS:
            out[fn] = uv
    return out


def read_xlsx_sheet(path: Path) -> Tuple[List[str], List[Tuple[Any, ...]]]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = ["".join(si.itertext()) for si in sr.findall(f"{ns}si")]
        sheet_files = sorted(
            (n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        if not sheet_files:
            return [], []
        root = ET.fromstring(zf.read(sheet_files[0]))
        raw_rows: List[List[str]] = []
        max_col = 0
        for r_el in root.findall(f".//{ns}row"):
            row_map: Dict[int, str] = {}
            nxt = 0
            for c_el in r_el.findall(f"{ns}c"):
                m = re.match(r"^([A-Za-z]+)", c_el.attrib.get("r", ""))
                if m:
                    cidx = 0
                    for ch in m.group(1).upper():
                        cidx = cidx * 26 + (ord(ch) - ord("A") + 1)
                    cidx -= 1
                else:
                    cidx = nxt
                nxt = cidx + 1
                t = c_el.attrib.get("t", "")
                if t == "inlineStr":
                    el = c_el.find(f"{ns}is")
                    val = "".join(el.itertext()) if el is not None else ""
                else:
                    v_el = c_el.find(f"{ns}v")
                    rv = v_el.text if (v_el is not None and v_el.text is not None) else ""
                    val = shared[int(rv)] if (t == "s" and rv.isdigit() and int(rv) < len(shared)) else rv
                row_map[cidx] = val
                max_col = max(max_col, cidx + 1)
            if any(str(v).strip() for v in row_map.values()):
                raw_rows.append([row_map.get(i, "") for i in range(max_col)])
        if not raw_rows:
            return [], []
        headers = [h.strip() for h in raw_rows[0]]
        while headers and not headers[-1]:
            headers.pop()
        w = len(headers)
        rows = [tuple((r + [""] * max(0, w - len(r)))[:w]) for r in raw_rows[1:]]
        return headers, rows


def _profile_table(cols: List[str], rows: List[Tuple[Any, ...]]) -> Dict[str, Any]:
    n = len(rows)
    seen = set()
    dups = 0
    for r in rows:
        sig = tuple("" if x is None else str(x).strip() for x in r)
        if sig in seen:
            dups += 1
        else:
            seen.add(sig)
    num_cols: List[str] = []
    cat_cols: List[str] = []
    id_cols: List[str] = []
    for idx, c in enumerate(cols):
        vals = [r[idx] if idx < len(r) else None for r in rows]
        non_null = [v for v in vals if v is not None and str(v).strip().lower() not in MISSING_STRS]
        nums = [x for x in (_to_float(v) for v in non_null) if x is not None]
        distinct = sorted({str(v).strip() for v in non_null})
        is_num = len(non_null) > 0 and (len(nums) / len(non_null) >= 0.85)
        if _is_id_column(c, non_null, nums, n):
            id_cols.append(c)
            continue
        cl = c.strip().lower()
        is_int_class = (
            is_num and 2 <= len(distinct) <= 10
            and all(abs(x - round(x)) < 1e-9 for x in nums)
            and (cl == "y" or any(k in cl for k in CLASS_NAME_KWS))
        )
        is_cat = (not is_num and 2 <= len(distinct) <= 12) or is_int_class
        if is_cat:
            cat_cols.append(c)
        elif is_num:
            num_cols.append(c)

    if cat_cols and num_cols:
        chart_type = "grouped_comparison"
        rationale = (
            f"Categorical grouping variable `{cat_cols[0]}` paired with continuous outcomes (primary `{num_cols[0]}`): "
            "2-panel figure combining (a) box + jitter + mean ± 95% CI with omnibus test and n=, and (b) top-2 discriminating features scatter with Okabe-Ito colors, distinct markers, and group centroids."
        )
        rejected = [
            {"chart": "pie_chart", "reason": "Angles/areas cannot encode continuous means or within-group dispersion accurately."},
            {"chart": "truncated_bar_chart", "reason": "Non-zero bar baselines visually exaggerate group differences."},
            {"chart": "line_chart", "reason": "Unordered categorical groups must not be connected by lines implying continuity."},
        ]
    elif len(num_cols) >= 2:
        chart_type = "scatter_regression"
        rationale = (
            f"Continuous multivariable data ({len(num_cols)} numeric columns, outcome `{num_cols[-1]}`): "
            "2-panel figure combining (a) top-correlated predictor vs outcome scatter with OLS fit + 95% CI band, r, rho, R^2, p, n=, and (b) horizontal correlation forest plot across all predictors with Fisher-z 95% CIs and BH-FDR markers."
        )
        rejected = [
            {"chart": "grouped_bar_chart", "reason": "Binning continuous predictors into bars discards quantitative spacing and hides scatter structure."},
            {"chart": "dual_y_axis_line", "reason": "Independent dual y-axes invite arbitrary visual scaling distortion."},
        ]
    else:
        chart_type = "distribution_panel"
        rationale = "Single numeric variable available: histogram with median/IQR indicators preserves empirical distribution."
        rejected = [{"chart": "3d_bar_chart", "reason": "3D perspective distorts bar heights and tick reading."}]

    return {
        "row_count": n,
        "exact_duplicate_rows": dups,
        "columns": cols,
        "id_columns_excluded": id_cols,
        "numeric_columns": num_cols,
        "categorical_columns": cat_cols,
        "header_units": _extract_header_units(cols),
        "recommended_chart": {
            "chart_type": chart_type,
            "group_col": cat_cols[0] if cat_cols else None,
            "x_col": cat_cols[0] if cat_cols else (num_cols[0] if num_cols else None),
            "y_col": num_cols[0] if (cat_cols and num_cols) else (num_cols[-1] if num_cols else None),
            "rationale": rationale,
            "rejected_alternatives": rejected,
            "palette": "Okabe-Ito colorblind-safe + grayscale-distinguishable markers",
        },
    }


def _compute_snapshot_parity(sqlite_sources: List[Dict[str, Any]], tabular_sources: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    dbs = [t for db in sqlite_sources for t in db["tables"] if t.get("role") == "data"]
    tabs = [t for t in tabular_sources if t.get("role") == "data"]
    if not dbs or not tabs:
        return None
    bt = max(dbs, key=lambda t: t["row_count"])
    bc = max(tabs, key=lambda t: t["row_count"])
    c1 = {c.lower() for c in bt["columns"]}
    c2 = {c.lower() for c in bc["columns"]}
    return {
        "sqlite_table": bt["table_name"],
        "sqlite_rows": bt["row_count"],
        "tabular_file": bc["file"],
        "tabular_rows": bc["row_count"],
        "row_count_match": bt["row_count"] == bc["row_count"],
        "column_jaccard": round(len(c1 & c2) / max(1, len(c1 | c2)), 4),
    }


def inspect_viz_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    sqlite_sources: List[Dict[str, Any]] = []
    tabular_sources: List[Dict[str, Any]] = []
    dict_units: Dict[str, str] = {}

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in {"case.json", "input.json", "task.md"}:
            continue
        rel = str(p.relative_to(input_dir))
        ext = p.suffix.lower()
        if ext in {".db", ".sqlite", ".sqlite3"}:
            conn = sqlite3.connect(f"file:{p.resolve()}?mode=ro", uri=True)
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")
            tnames = [r[0] for r in cur.fetchall()]
            tables = []
            for t in tnames:
                cur.execute(f'PRAGMA table_info("{t}");')
                cols = [r[1] for r in cur.fetchall()]
                cur.execute(f'SELECT * FROM "{t}";')
                rows = cur.fetchall()
                role = _classify_role(t, cols)
                if role == "reference":
                    dict_units.update(_extract_dict_units(cols, rows))
                prof = _profile_table(cols, rows)
                prof["table_name"] = t
                prof["role"] = role
                tables.append(prof)
            conn.close()
            sqlite_sources.append({"file": rel, "path": str(p.resolve()), "sha256": _sha256(p), "tables": tables})
        elif ext in {".csv", ".tsv"}:
            raw = p.read_bytes().decode("utf-8-sig", errors="replace")
            delim = "\t" if ext == ".tsv" else ","
            try:
                delim = csv.Sniffer().sniff("\n".join(raw.splitlines()[:10]), delimiters=",;\t|").delimiter
            except Exception:
                pass
            rows_raw = [r for r in csv.reader(io.StringIO(raw), delimiter=delim) if any(c.strip() for c in r)]
            cols = [h.strip() for h in rows_raw[0]] if rows_raw else []
            rows = [tuple(r + [""] * max(0, len(cols) - len(r)))[:len(cols)] for r in rows_raw[1:]]
            role = _classify_role(rel, cols)
            if role == "reference":
                dict_units.update(_extract_dict_units(cols, rows))
            prof = _profile_table(cols, rows)
            prof["file"] = rel
            prof["path"] = str(p.resolve())
            prof["sha256"] = _sha256(p)
            prof["delimiter"] = delim
            prof["kind"] = "delimited"
            prof["role"] = role
            tabular_sources.append(prof)
        elif ext == ".xlsx":
            cols, rows = read_xlsx_sheet(p)
            role = _classify_role(rel, cols)
            if role == "reference":
                dict_units.update(_extract_dict_units(cols, rows))
            prof = _profile_table(cols, rows)
            prof["file"] = rel
            prof["path"] = str(p.resolve())
            prof["sha256"] = _sha256(p)
            prof["kind"] = "xlsx"
            prof["role"] = role
            tabular_sources.append(prof)

    parity = _compute_snapshot_parity(sqlite_sources, tabular_sources)
    profile = {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "output_contract_keys": _extract_contract_keys(case_data),
        "dictionary_units": dict_units,
        "snapshot_parity": parity,
        "sqlite_sources": sqlite_sources,
        "tabular_sources": tabular_sources,
        "case_hints": {
            k: case_data[k] for k in ("chart_type", "x_col", "y_col", "group_col", "x_unit", "y_unit", "title", "table")
            if k in case_data
        },
        "task_md_excerpt": task_md[:3500],
    }
    (out_dir / "viz_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Visualization Plan & Chart Selection Digest (`case_id={profile['case_id']}`)",
        f"- Required `output_contract` keys: `{profile['output_contract_keys']}`",
        f"- Dictionary units extracted: `{dict_units}`",
    ]
    if parity:
        lines.append(f"- Snapshot parity: `{parity['sqlite_table']}` ({parity['sqlite_rows']}) vs `{parity['tabular_file']}` ({parity['tabular_rows']}) match=`{parity['row_count_match']}` jaccard=`{parity['column_jaccard']}`")
    for db in sqlite_sources:
        for t in db["tables"]:
            rc = t["recommended_chart"]
            lines.append(f"- SQLite `{db['file']}::{t['table_name']}` (role=`{t['role']}`, rows={t['row_count']}, dups={t['exact_duplicate_rows']}, id_excl={t['id_columns_excluded']}): chart=`{rc['chart_type']}` ({rc['x_col']} vs {rc['y_col']})")
    for tab in tabular_sources:
        rc = tab["recommended_chart"]
        lines.append(f"- Table `{tab['file']}` ({tab['kind']}, role=`{tab['role']}`, rows={tab['row_count']}, dups={tab['exact_duplicate_rows']}, id_excl={tab['id_columns_excluded']}): chart=`{rc['chart_type']}` ({rc['x_col']} vs {rc['y_col']})")
    (out_dir / "viz_plan_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect SQLite/CSV/TSV/XLSX data & recommend 2-panel publication chart (v4).")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/viz")
    args = parser.parse_args()
    prof = inspect_viz_case(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps({
        "case_id": prof["case_id"],
        "sqlite_sources": len(prof["sqlite_sources"]),
        "tabular_sources": len(prof["tabular_sources"]),
        "snapshot_parity": prof["snapshot_parity"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
