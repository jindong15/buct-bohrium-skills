#!/usr/bin/env python3
"""
inspect_stats_case.py — Profiles actual SQLite databases (.db/.sqlite/.sqlite3)
and tabular files (CSV/TSV/JSON/XLSX) for data-stats-inference-audit (challenge-c0e1e220).

Pure Python 3.8+ stdlib (uses builtin sqlite3). Computes table schemas, row counts,
NULL counts, exact duplicate counts, zero-variance flags, and Harbor output_contract keys.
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


def _profile_rows(columns: List[str], rows: List[Tuple[Any, ...]]) -> Dict[str, Any]:
    n_rows = len(rows)
    seen: Set[Tuple[str, ...]] = set()
    exact_dups = 0
    for r in rows:
        sig = tuple("" if x is None else str(x).strip() for x in r)
        if sig in seen:
            exact_dups += 1
        else:
            seen.add(sig)

    col_profiles: List[Dict[str, Any]] = []
    numeric_cols: List[str] = []
    categorical_cols: List[str] = []
    for idx, cname in enumerate(columns):
        vals = [r[idx] if idx < len(r) else None for r in rows]
        non_null = [v for v in vals if v is not None and str(v).strip().lower() not in MISSING_STRS]
        n_miss = n_rows - len(non_null)
        nums = [_to_float(v) for v in non_null]
        valid_nums = [x for x in nums if x is not None]
        distinct_str = sorted({str(v).strip() for v in non_null})
        is_numeric = len(non_null) > 0 and (len(valid_nums) / len(non_null) >= 0.85)
        # Integer-coded small-cardinality label columns (e.g. Wine class 1/2/3) are categorical candidates
        is_group_candidate = (not is_numeric and 2 <= len(distinct_str) <= 12) or (
            is_numeric and 2 <= len(distinct_str) <= 6 and all(abs(x - round(x)) < 1e-9 for x in valid_nums)
            and any(k in cname.lower() for k in ("class", "species", "group", "type", "cultivar", "category", "label", "target", "treatment"))
        )
        zero_var = False
        if is_numeric and len(valid_nums) >= 2:
            zero_var = (max(valid_nums) - min(valid_nums)) == 0.0
        if is_numeric and not is_group_candidate:
            numeric_cols.append(cname)
        if is_group_candidate:
            categorical_cols.append(cname)
        col_profiles.append({
            "name": cname,
            "inferred_role": "categorical_group" if is_group_candidate else ("numeric" if is_numeric else "text_or_id"),
            "non_null_count": len(non_null),
            "missing_count": n_miss,
            "missing_rate": round(n_miss / max(1, n_rows), 4),
            "distinct_count": len(distinct_str),
            "zero_variance": zero_var,
            "sample_values": distinct_str[:6],
        })
    return {
        "row_count": n_rows,
        "exact_duplicate_rows": exact_dups,
        "unique_row_count": n_rows - exact_dups,
        "columns": col_profiles,
        "numeric_columns": numeric_cols,
        "categorical_columns": categorical_cols,
    }


def _inspect_sqlite(db_path: Path, rel: str) -> Dict[str, Any]:
    tables: List[Dict[str, Any]] = []
    errors: List[str] = []
    try:
        conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")
        tnames = [r[0] for r in cur.fetchall()]
        for t in tnames:
            cur.execute(f'PRAGMA table_info("{t}");')
            cols = [row[1] for row in cur.fetchall()]
            cur.execute(f'SELECT * FROM "{t}";')
            rows = cur.fetchall()
            prof = _profile_rows(cols, rows)
            prof["table_name"] = t
            tables.append(prof)
        conn.close()
    except Exception as exc:
        errors.append(f"SQLite inspect error for {rel}: {exc}")
    return {"file": rel, "path": str(db_path.resolve()), "sha256": _sha256(db_path), "kind": "sqlite", "tables": tables, "errors": errors}


def _inspect_csv(csv_path: Path, rel: str) -> Dict[str, Any]:
    raw = csv_path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    delim = "\t" if csv_path.suffix.lower() == ".tsv" else ","
    try:
        first_lines = "\n".join(text.splitlines()[:10])
        if first_lines.strip():
            delim = csv.Sniffer().sniff(first_lines, delimiters=",;\t|").delimiter
    except Exception:
        pass
    rows_raw = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    headers = [h.strip() for h in rows_raw[0]] if rows_raw else []
    data_rows = [tuple(r + [""] * max(0, len(headers) - len(r)))[:len(headers)] for r in rows_raw[1:]]
    prof = _profile_rows(headers, data_rows)
    prof["file"] = rel
    prof["path"] = str(csv_path.resolve())
    prof["sha256"] = _sha256(csv_path)
    prof["kind"] = "delimited"
    prof["delimiter"] = delim
    return prof


def inspect_stats_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    sqlite_sources: List[Dict[str, Any]] = []
    tabular_sources: List[Dict[str, Any]] = []
    doc_sources: List[Dict[str, Any]] = []
    warnings: List[str] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in {"case.json", "input.json", "task.md"}:
            continue
        rel = str(p.relative_to(input_dir))
        ext = p.suffix.lower()
        if ext in {".db", ".sqlite", ".sqlite3"}:
            info = _inspect_sqlite(p, rel)
            sqlite_sources.append(info)
            warnings.extend(info["errors"])
        elif ext in {".csv", ".tsv"}:
            tabular_sources.append(_inspect_csv(p, rel))
        elif ext in {".json", ".md", ".txt", ".yaml", ".yml"}:
            doc_sources.append({"file": rel, "path": str(p.resolve()), "excerpt": p.read_text(encoding="utf-8", errors="replace")[:8000]})

    profile = {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "output_contract_keys": _extract_contract_keys(case_data),
        "sqlite_sources": sqlite_sources,
        "tabular_sources": tabular_sources,
        "doc_sources": doc_sources,
        "case_hints": {
            k: case_data[k] for k in ("group_col", "target_col", "outcome_col", "alpha", "table", "question", "hypotheses")
            if k in case_data
        },
        "task_md_excerpt": task_md[:4000],
        "warnings": warnings,
    }
    (out_dir / "stats_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Statistical Case Profile (`case_id={profile['case_id']}`)",
        f"- Required `output_contract` keys: `{profile['output_contract_keys']}`",
        f"- SQLite DBs found: `{len(sqlite_sources)}` | CSV/TSV files found: `{len(tabular_sources)}`",
    ]
    for db in sqlite_sources:
        lines.append(f"\n## SQLite: `{db['file']}`")
        for t in db["tables"]:
            lines.append(
                f"- Table `{t['table_name']}`: rows=`{t['row_count']}`, exact_dups=`{t['exact_duplicate_rows']}`, "
                f"groups={t['categorical_columns']}, numeric={t['numeric_columns'][:8]}"
            )
    for tab in tabular_sources:
        lines.append(
            f"\n## Table: `{tab['file']}`: rows=`{tab['row_count']}`, exact_dups=`{tab['exact_duplicate_rows']}`, "
            f"groups={tab['categorical_columns']}, numeric={tab['numeric_columns'][:8]}"
        )
    (out_dir / "stats_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect SQLite & tabular sources for statistical analysis.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/stats")
    args = parser.parse_args()
    prof = inspect_stats_case(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps({
        "case_id": prof["case_id"],
        "sqlite_sources": len(prof["sqlite_sources"]),
        "tabular_sources": len(prof["tabular_sources"]),
        "warnings": prof["warnings"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
