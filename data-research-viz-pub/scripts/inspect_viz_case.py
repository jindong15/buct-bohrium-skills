#!/usr/bin/env python3
"""
inspect_viz_case.py — Profiles SQLite databases (.db/.sqlite/.sqlite3) and CSV/TSV
files and produces a data-driven chart selection matrix (chosen chart + visual
encoding + rejected alternatives) for data-research-viz-pub (challenge-9562cc8d).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


MISSING_STRS = {"", "na", "n/a", "null", "none", "nan", "-", "--"}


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
    for idx, c in enumerate(cols):
        vals = [r[idx] if idx < len(r) else None for r in rows]
        non_null = [v for v in vals if v is not None and str(v).strip().lower() not in MISSING_STRS]
        nums = [x for x in (_to_float(v) for v in non_null) if x is not None]
        distinct = sorted({str(v).strip() for v in non_null})
        is_num = len(non_null) > 0 and (len(nums) / len(non_null) >= 0.85)
        is_cat = (not is_num and 2 <= len(distinct) <= 10) or (
            is_num and 2 <= len(distinct) <= 6 and all(abs(x - round(x)) < 1e-9 for x in nums)
            and any(k in c.lower() for k in ("class", "species", "group", "type", "cultivar", "category", "label", "treatment"))
        )
        if is_cat:
            cat_cols.append(c)
        elif is_num:
            num_cols.append(c)

    if cat_cols and num_cols:
        chart_type = "grouped_comparison"
        rationale = (
            f"Categorical grouping variable `{cat_cols[0]}` paired with continuous outcome `{num_cols[-1]}`: "
            "grouped mean ± 95% CI error-bar plot with overlaid individual observations preserves distribution transparency and direct position comparison."
        )
        rejected = [
            {"chart": "pie_chart", "reason": "Angles/areas cannot encode continuous means or within-group dispersion accurately."},
            {"chart": "truncated_bar_chart", "reason": "Non-zero bar baselines visually exaggerate group differences."},
            {"chart": "line_chart", "reason": "Unordered categorical groups must not be connected by lines implying continuity."},
        ]
    elif len(num_cols) >= 2:
        chart_type = "scatter_regression"
        rationale = (
            f"Two continuous variables (`{num_cols[0]}` vs `{num_cols[-1]}`): "
            "scatter plot with OLS linear fit, Pearson r, Spearman rho, and R^2 directly shows bivariate trend, spread, and potential outliers."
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
        "numeric_columns": num_cols,
        "categorical_columns": cat_cols,
        "recommended_chart": {
            "chart_type": chart_type,
            "group_col": cat_cols[0] if cat_cols else None,
            "x_col": cat_cols[0] if cat_cols else (num_cols[0] if num_cols else None),
            "y_col": num_cols[-1] if num_cols else None,
            "rationale": rationale,
            "rejected_alternatives": rejected,
            "palette": "Okabe-Ito colorblind-safe + grayscale-distinguishable markers",
        },
    }


def inspect_viz_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    sqlite_sources: List[Dict[str, Any]] = []
    tabular_sources: List[Dict[str, Any]] = []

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
                prof = _profile_table(cols, rows)
                prof["table_name"] = t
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
            prof = _profile_table(cols, rows)
            prof["file"] = rel
            prof["path"] = str(p.resolve())
            prof["sha256"] = _sha256(p)
            prof["delimiter"] = delim
            tabular_sources.append(prof)

    profile = {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "output_contract_keys": _extract_contract_keys(case_data),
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
    ]
    for db in sqlite_sources:
        for t in db["tables"]:
            rc = t["recommended_chart"]
            lines.append(f"- SQLite `{db['file']}::{t['table_name']}` (rows={t['row_count']}, dups={t['exact_duplicate_rows']}): chart=`{rc['chart_type']}` ({rc['x_col']} vs {rc['y_col']})")
    for tab in tabular_sources:
        rc = tab["recommended_chart"]
        lines.append(f"- Table `{tab['file']}` (rows={tab['row_count']}, dups={tab['exact_duplicate_rows']}): chart=`{rc['chart_type']}` ({rc['x_col']} vs {rc['y_col']})")
    (out_dir / "viz_plan_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect SQLite/CSV data & recommend publication chart.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/viz")
    args = parser.parse_args()
    prof = inspect_viz_case(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps({
        "case_id": prof["case_id"],
        "sqlite_sources": len(prof["sqlite_sources"]),
        "tabular_sources": len(prof["tabular_sources"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
