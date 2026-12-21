#!/usr/bin/env python3
"""
inspect_viz_case.py (v2) — Comprehensive SQLite/CSV/TSV/XLSX profiler for
data-research-viz-pub (challenge-9562cc8d).

Upgrades over v1:
  - Separates table_role="data" vs table_role="reference" (skips data_dictionary /
    metadata / schema / codebook / lookup tables as primary plotting tables!).
  - Extracts column units & human labels from case.json, reference dictionary tables,
    auxiliary .md/.json files, and column names (e.g. strength_mpa -> MPa).
  - Pure-stdlib coordinate-accurate .xlsx reader + SQLite-vs-CSV snapshot parity check.
  - Excludes monotonic ID/index columns from numeric predictors/targets.
  - Ranks continuous predictors by |Pearson r| for scatter_regression (strongest
    predictor in Panel A, correlation forest in Panel B) and selects secondary
    features for grouped_comparison Panel B.
  - Detects grouped_comparison, scatter_regression, time_series, and distribution_panel.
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
REF_NAME_RE = re.compile(r"(?:^|[_\-/])(dict(?:ionary)?|meta(?:data)?|schema|columns?|codebook|readme|lookup|glossary|units?)(?:$|[_\-/.])", re.I)
ID_NAME_RE = re.compile(r"^(?:id|row_?id|sample_?id|record_?id|obs_?id|index|idx|unnamed:\s*0)$", re.I)
TIME_NAME_RE = re.compile(r"^(?:date|time|datetime|timestamp|year|month|day|week|hour|minute|age|step|epoch)$", re.I)
UNIT_SUFFIX_MAP = [
    (re.compile(r"_kg_m3$|kg/m\^?3|kg\s*m-?3", re.I), "kg/m³"),
    (re.compile(r"_mpa$", re.I), "MPa"),
    (re.compile(r"_kpa$", re.I), "kPa"),
    (re.compile(r"_gpa$", re.I), "GPa"),
    (re.compile(r"_cm$", re.I), "cm"),
    (re.compile(r"_mm$", re.I), "mm"),
    (re.compile(r"_nm$", re.I), "nm"),
    (re.compile(r"_um$", re.I), "µm"),
    (re.compile(r"_mg_l$", re.I), "mg/L"),
    (re.compile(r"_g_l$", re.I), "g/L"),
    (re.compile(r"_mol_l$", re.I), "mol/L"),
    (re.compile(r"_pct$|_percent$", re.I), "%"),
    (re.compile(r"_deg?c$|_celsius$|_temp_c$", re.I), "°C"),
    (re.compile(r"_days?$", re.I), "days"),
    (re.compile(r"_hrs?$|_hours?$", re.I), "h"),
    (re.compile(r"_mins?$", re.I), "min"),
]
PARENS_UNIT_RE = re.compile(r"\(([^()]{1,20})\)\s*$")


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


def _col_ref_to_idx(ref: str) -> int:
    m = re.match(r"([A-Za-z]+)", ref or "")
    if not m:
        return 0
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _read_xlsx_stdlib(path: Path) -> Tuple[List[str], List[Tuple[Any, ...]]]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sr.findall(f"{ns}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{ns}t")))
        sheets = sorted(n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n))
        if not sheets:
            return [], []
        root = ET.fromstring(zf.read(sheets[0]))
        raw_rows: List[Dict[int, str]] = []
        max_col = 0
        for row_el in root.iter(f"{ns}row"):
            rmap: Dict[int, str] = {}
            for c_el in row_el.findall(f"{ns}c"):
                ci = _col_ref_to_idx(c_el.attrib.get("r", "A1"))
                max_col = max(max_col, ci + 1)
                ct = c_el.attrib.get("t", "")
                val = ""
                if ct == "inlineStr":
                    val = "".join(t.text or "" for t in c_el.iter(f"{ns}t"))
                else:
                    v_el = c_el.find(f"{ns}v")
                    if v_el is not None and v_el.text is not None:
                        if ct == "s":
                            si_idx = int(v_el.text)
                            val = shared[si_idx] if 0 <= si_idx < len(shared) else v_el.text
                        else:
                            val = v_el.text
                rmap[ci] = val.strip()
            if any(rmap.values()):
                raw_rows.append(rmap)
        if not raw_rows:
            return [], []
        cols = [raw_rows[0].get(i, f"col_{i+1}") for i in range(max_col)]
        rows = [tuple(rm.get(i, "") for i in range(max_col)) for rm in raw_rows[1:]]
        return cols, rows


def _infer_unit_from_name(col: str) -> Optional[str]:
    m = PARENS_UNIT_RE.search(col.strip())
    if m:
        return m.group(1).strip()
    for rx, unit in UNIT_SUFFIX_MAP:
        if rx.search(col.strip()):
            return unit
    return None


def _extract_units_from_dict_table(cols: List[str], rows: List[Tuple[Any, ...]]) -> Dict[str, str]:
    low = [c.lower() for c in cols]
    name_idx = next((i for i, c in enumerate(low) if any(k in c for k in ("col", "field", "var", "name"))), None)
    unit_idx = next((i for i, c in enumerate(low) if "unit" in c), None)
    desc_idx = next((i for i, c in enumerate(low) if any(k in c for k in ("desc", "def", "meaning"))), None)
    units: Dict[str, str] = {}
    if name_idx is None:
        return units
    for r in rows:
        if name_idx >= len(r) or not r[name_idx]:
            continue
        cname = str(r[name_idx]).strip()
        uval = str(r[unit_idx]).strip() if (unit_idx is not None and unit_idx < len(r) and r[unit_idx]) else ""
        if uval and uval.lower() not in MISSING_STRS and uval.lower() != "unitless":
            units[cname] = uval
        elif desc_idx is not None and desc_idx < len(r) and r[desc_idx]:
            mu = re.search(r"\b(MPa|kPa|GPa|kg/m[3³]|cm|mm|nm|µm|μm|mg/L|g/L|mol/L|°C|℃|%|days?|hours?|min)\b", str(r[desc_idx]))
            if mu:
                units[cname] = mu.group(1)
    return units


def _pearson_abs(xs: List[float], ys: List[float]) -> float:
    n = len(xs)
    if n < 3:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return 0.0
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return abs(sxy / math.sqrt(sxx * syy))


def _is_ref_table(name: str, cols: List[str], rows: List[Tuple[Any, ...]]) -> bool:
    if REF_NAME_RE.search(name):
        return True
    low_cols = {c.lower() for c in cols}
    if len(rows) <= 60 and any(k in low_cols for k in ("description", "definition", "data_type", "dtype")) and any(k in low_cols for k in ("column", "column_name", "field", "variable", "name")):
        return True
    return False


def _profile_table(name: str, cols: List[str], rows: List[Tuple[Any, ...]], hint_target: Optional[str] = None) -> Dict[str, Any]:
    n = len(rows)
    seen: Set[Tuple[str, ...]] = set()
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
    time_cols: List[str] = []

    for idx, c in enumerate(cols):
        vals = [r[idx] if idx < len(r) else None for r in rows]
        non_null = [v for v in vals if v is not None and str(v).strip().lower() not in MISSING_STRS]
        nums = [x for x in (_to_float(v) for v in non_null) if x is not None]
        distinct = sorted({str(v).strip() for v in non_null})
        is_num = len(non_null) > 0 and (len(nums) / len(non_null) >= 0.85)
        if ID_NAME_RE.search(c.strip()) or (is_num and len(nums) == n and n >= 10 and all(abs(x - round(x)) < 1e-9 for x in nums) and nums == list(range(int(nums[0]), int(nums[0]) + n))):
            id_cols.append(c)
            continue
        is_cat = (not is_num and 2 <= len(distinct) <= 12) or (
            is_num and 2 <= len(distinct) <= 6 and all(abs(x - round(x)) < 1e-9 for x in nums)
            and any(k in c.lower() for k in ("class", "species", "group", "type", "cultivar", "category", "label", "treatment", "target"))
        )
        if is_cat:
            cat_cols.append(c)
        elif TIME_NAME_RE.search(c.strip()) and is_num and len(distinct) >= 3:
            time_cols.append(c)
            num_cols.append(c)
        elif is_num:
            num_cols.append(c)

    role = "reference" if _is_ref_table(name, cols, rows) else "data"
    col_idx = {c: i for i, c in enumerate(cols)}

    target_y = next((c for c in num_cols if hint_target and c.lower() == hint_target.lower()), None)
    if target_y is None and num_cols:
        target_y = next((c for c in num_cols if any(k in c.lower() for k in ("strength", "target", "response", "yield", "score", "outcome", "value"))), num_cols[-1])

    best_x = None
    secondary_features: List[str] = []
    if cat_cols and num_cols:
        chart_type = "grouped_comparison"
        gcol = cat_cols[0]
        # Rank numeric cols by between-group F-like variance ratio to pick strongest features
        scored_num: List[Tuple[float, str]] = []
        for nc in num_cols:
            gi, ni = col_idx[gcol], col_idx[nc]
            by_g: Dict[str, List[float]] = {}
            for r in rows:
                gv = "" if r[gi] is None else str(r[gi]).strip()
                yv = _to_float(r[ni])
                if gv and yv is not None:
                    by_g.setdefault(gv, []).append(yv)
            if len(by_g) >= 2:
                all_v = [v for vs in by_g.values() for v in vs]
                gm = sum(all_v) / max(1, len(all_v))
                ssb = sum(len(vs) * (sum(vs) / len(vs) - gm) ** 2 for vs in by_g.values())
                sst = sum((v - gm) ** 2 for v in all_v)
                scored_num.append((ssb / max(1e-12, sst), nc))
        scored_num.sort(reverse=True)
        if scored_num:
            if target_y is None or (hint_target is None and target_y not in [c for _, c in scored_num]):
                target_y = scored_num[0][1]
            secondary_features = [c for _, c in scored_num[:2]]
        rationale = (
            f"Categorical grouping variable `{gcol}` paired with continuous outcomes (`{target_y}`): "
            "dual-panel figure with jittered observations + mean ± exact t-based 95% CI + Welch ANOVA/BH-FDR brackets (Panel A) "
            "and secondary feature discrimination scatter (Panel B) ensures distribution transparency and direct comparison."
        )
        rejected = [
            {"chart": "pie_chart", "reason": "Angles/areas cannot encode continuous means or within-group dispersion accurately."},
            {"chart": "truncated_bar_chart", "reason": "Non-zero bar baselines visually exaggerate group differences."},
            {"chart": "line_chart", "reason": "Unordered categorical groups must not be connected by lines implying continuity."},
        ]
    elif time_cols and len(num_cols) >= 2 and not any(k in str(target_y or "").lower() for k in ("strength",)):
        chart_type = "time_series"
        best_x = time_cols[0]
        target_y = next((c for c in num_cols if c != best_x), num_cols[-1])
        rationale = f"Time-ordered variable `{best_x}` with continuous outcome `{target_y}`: ordered mean ± 95% CI trajectory ribbon preserves temporal continuity."
        rejected = [{"chart": "pie_chart", "reason": "Pie charts destroy temporal ordering."}, {"chart": "grouped_bar_chart", "reason": "Side-by-side bars obscure longitudinal slope."}]
    elif len(num_cols) >= 2 and target_y is not None:
        chart_type = "scatter_regression"
        preds = [c for c in num_cols if c != target_y]
        ranked: List[Tuple[float, str]] = []
        yi = col_idx[target_y]
        for pc in preds:
            pi = col_idx[pc]
            xs, ys = [], []
            for r in rows:
                vx, vy = _to_float(r[pi]), _to_float(r[yi])
                if vx is not None and vy is not None:
                    xs.append(vx); ys.append(vy)
            ranked.append((_pearson_abs(xs, ys), pc))
        ranked.sort(reverse=True)
        best_x = ranked[0][1] if ranked else preds[0]
        secondary_features = [c for _, c in ranked[:10]]
        rationale = (
            f"Continuous predictors vs continuous target `{target_y}`: dual-panel figure showing strongest correlated predictor "
            f"`{best_x}` with OLS linear fit + 95% CI band, Pearson r, Spearman rho, and R² (Panel A), plus a ranked predictor "
            "correlation forest plot across numeric covariates (Panel B)."
        )
        rejected = [
            {"chart": "grouped_bar_chart", "reason": "Binning continuous predictors into bars discards quantitative spacing and hides scatter structure."},
            {"chart": "dual_y_axis_line", "reason": "Independent dual y-axes invite arbitrary visual scaling distortion."},
        ]
    else:
        chart_type = "distribution_panel"
        best_x = num_cols[0] if num_cols else None
        target_y = best_x
        rationale = "Single continuous variable available: histogram with median/IQR indicators and Tukey outlier summary preserves empirical distribution."
        rejected = [{"chart": "3d_bar_chart", "reason": "3D perspective distorts heights and tick reading."}]

    return {
        "table_role": role,
        "row_count": n,
        "exact_duplicate_rows": dups,
        "columns": cols,
        "id_columns": id_cols,
        "numeric_columns": num_cols,
        "categorical_columns": cat_cols,
        "time_columns": time_cols,
        "recommended_chart": {
            "chart_type": chart_type,
            "group_col": cat_cols[0] if cat_cols else None,
            "x_col": cat_cols[0] if cat_cols else best_x,
            "y_col": target_y,
            "secondary_features": secondary_features,
            "rationale": rationale,
            "rejected_alternatives": rejected,
            "palette": "Okabe-Ito colorblind-safe + distinct marker shapes for grayscale print",
        },
    }


def inspect_viz_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""
    hint_y = case_data.get("y_col")

    sqlite_sources: List[Dict[str, Any]] = []
    tabular_sources: List[Dict[str, Any]] = []
    dict_units: Dict[str, str] = {}

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in {"case.json", "input.json", "task.md"}:
            continue
        rel = str(p.relative_to(input_dir))
        ext = p.suffix.lower()
        if ext in {".db", ".sqlite", ".sqlite3"}:
            conn = sqlite3.connect(f"file:{p.resolve()}?mode=ro", uri=True)
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")
            tables = []
            for (t,) in cur.fetchall():
                cur.execute(f'PRAGMA table_info("{t}");')
                cols = [r[1] for r in cur.fetchall()]
                cur.execute(f'SELECT * FROM "{t}";')
                rows = cur.fetchall()
                prof = _profile_table(t, cols, rows, hint_target=hint_y)
                prof["table_name"] = t
                if prof["table_role"] == "reference":
                    dict_units.update(_extract_units_from_dict_table(cols, rows))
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
            rows = [tuple(r + [""] * max(0, len(cols) - len(r)))[: len(cols)] for r in rows_raw[1:]]
            prof = _profile_table(p.stem, cols, rows, hint_target=hint_y)
            prof.update({"file": rel, "path": str(p.resolve()), "sha256": _sha256(p), "delimiter": delim})
            if prof["table_role"] == "reference":
                dict_units.update(_extract_units_from_dict_table(cols, rows))
            tabular_sources.append(prof)
        elif ext == ".xlsx":
            try:
                cols, rows = _read_xlsx_stdlib(p)
                if cols:
                    prof = _profile_table(p.stem, cols, rows, hint_target=hint_y)
                    prof.update({"file": rel, "path": str(p.resolve()), "sha256": _sha256(p), "delimiter": "xlsx"})
                    if prof["table_role"] == "reference":
                        dict_units.update(_extract_units_from_dict_table(cols, rows))
                    tabular_sources.append(prof)
            except Exception:
                pass

    # Merge explicit case hints + dictionary units + name-inferred units
    col_units: Dict[str, str] = {}
    all_data_cols: List[str] = []
    ref_tables: List[str] = []
    for db in sqlite_sources:
        for t in db["tables"]:
            if t["table_role"] == "reference":
                ref_tables.append(f"{db['file']}::{t['table_name']}")
            else:
                all_data_cols.extend(t["columns"])
    for tab in tabular_sources:
        if tab["table_role"] == "reference":
            ref_tables.append(tab["file"])
        else:
            all_data_cols.extend(tab["columns"])
    for c in dict.fromkeys(all_data_cols):
        if c in dict_units:
            col_units[c] = dict_units[c]
        else:
            inf = _infer_unit_from_name(c)
            if inf:
                col_units[c] = inf
    if case_data.get("x_col") and case_data.get("x_unit"):
        col_units[str(case_data["x_col"])] = str(case_data["x_unit"])
    if case_data.get("y_col") and case_data.get("y_unit"):
        col_units[str(case_data["y_col"])] = str(case_data["y_unit"])

    # Pick primary data source (skipping reference tables!)
    primary_source: Optional[Dict[str, Any]] = None
    for db in sqlite_sources:
        data_tabs = [t for t in db["tables"] if t["table_role"] == "data" and t["row_count"] > 0]
        if data_tabs:
            best = max(data_tabs, key=lambda t: t["row_count"])
            primary_source = {"kind": "sqlite", "file": db["file"], "table_name": best["table_name"], "row_count": best["row_count"]}
            break
    if primary_source is None:
        data_csvs = [t for t in tabular_sources if t["table_role"] == "data" and t["row_count"] > 0]
        if data_csvs:
            best = max(data_csvs, key=lambda t: t["row_count"])
            primary_source = {"kind": "tabular", "file": best["file"], "table_name": None, "row_count": best["row_count"]}

    # SQLite vs CSV snapshot parity check
    snapshot_parity: List[Dict[str, Any]] = []
    if sqlite_sources and tabular_sources:
        data_csvs = [t for t in tabular_sources if t["table_role"] == "data"]
        for db in sqlite_sources:
            for t in db["tables"]:
                if t["table_role"] != "data":
                    continue
                for csv_t in data_csvs:
                    if set(t["columns"]) == set(csv_t["columns"]):
                        snapshot_parity.append({
                            "sqlite": f"{db['file']}::{t['table_name']}",
                            "tabular": csv_t["file"],
                            "sqlite_rows": t["row_count"],
                            "tabular_rows": csv_t["row_count"],
                            "row_match": t["row_count"] == csv_t["row_count"],
                        })

    profile = {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "output_contract_keys": _extract_contract_keys(case_data),
        "primary_source": primary_source,
        "reference_tables": ref_tables,
        "column_units": col_units,
        "snapshot_parity": snapshot_parity,
        "sqlite_sources": sqlite_sources,
        "tabular_sources": tabular_sources,
        "case_hints": {k: case_data[k] for k in ("chart_type", "x_col", "y_col", "group_col", "x_unit", "y_unit", "title", "table") if k in case_data},
        "task_md_excerpt": task_md[:3500],
    }
    (out_dir / "viz_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Visualization Plan & Chart Selection Digest (`case_id={profile['case_id']}`)",
        f"- Primary Data Source: `{primary_source}` | Reference/Dictionary Tables (skipped for plotting): `{ref_tables}`",
        f"- Extracted Column Units: `{col_units}`",
        f"- Required `output_contract` keys: `{profile['output_contract_keys']}`",
    ]
    if snapshot_parity:
        lines.append(f"- Snapshot Parity (SQLite vs CSV): `{snapshot_parity}`")
    for db in sqlite_sources:
        for t in db["tables"]:
            rc = t["recommended_chart"]
            lines.append(f"- SQLite `{db['file']}::{t['table_name']}` [role={t['table_role']}] (rows={t['row_count']}, dups={t['exact_duplicate_rows']}): chart=`{rc['chart_type']}` ({rc['x_col']} vs {rc['y_col']})")
    for tab in tabular_sources:
        rc = tab["recommended_chart"]
        lines.append(f"- Table `{tab['file']}` [role={tab['table_role']}] (rows={tab['row_count']}, dups={tab['exact_duplicate_rows']}): chart=`{rc['chart_type']}` ({rc['x_col']} vs {rc['y_col']})")
    (out_dir / "viz_plan_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect SQLite/CSV/XLSX data & recommend publication chart (v2).")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/viz")
    args = parser.parse_args()
    prof = inspect_viz_case(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps({"case_id": prof["case_id"], "primary_source": prof["primary_source"], "reference_tables": prof["reference_tables"], "column_units": prof["column_units"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
