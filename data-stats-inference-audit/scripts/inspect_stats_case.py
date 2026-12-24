#!/usr/bin/env python3
"""
inspect_stats_case.py — v3 profiler for SQLite databases (.db/.sqlite/.sqlite3)
and tabular files (CSV/TSV/XLSX) for data-stats-inference-audit (challenge-c0e1e220).

Pure Python 3.8+ stdlib. Key v3 enhancements:
- ID-column detection (`id`, `row_id`, sequential integer IDs) excluded from numeric/cat roles.
- Expanded integer-coded categorical keywords (incl. `y`, `origin`, `variety`, `target`, etc.).
- Parenthetical column unit extraction (`strength (MPa)`) + reference dictionary parsing.
- Full raw SHA-256 checksums, read-only SQL audit query capture, output_contract_schema,
  embedded reference-table previews in stats_digest.md, and resilient CSV/SQLite error capture.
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
ID_NAME_RE = re.compile(r"^(?:id|row_?id|sample_?id|record_?id|index|unnamed:?\s*0|seq|no\.?)$", re.I)
ID_SUB_RE = re.compile(r"(?:^|_)(?:id|idx|index|seq|no)(?:$|_)", re.I)
UNIT_PAREN_RE = re.compile(r"\(([^()]+)\)")
CAT_KEYWORDS = (
    "class", "species", "group", "type", "cultivar", "category", "label",
    "target", "treatment", "variety", "origin", "grade", "cluster",
    "strata", "cohort", "batch", "arm",
)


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


def _extract_column_units(columns: List[str]) -> Dict[str, str]:
    units: Dict[str, str] = {}
    for c in columns:
        ms = UNIT_PAREN_RE.findall(str(c))
        if ms:
            cand = ms[-1].strip()
            if cand and cand.lower() not in {"optional", "required", "text", "str", "id"}:
                units[c] = cand
    return units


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


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _excel_col_index(cell_ref: str) -> Optional[int]:
    m = re.match(r"^([A-Za-z]+)", cell_ref.strip())
    if not m:
        return None
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def read_xlsx_sheet(path: Path, sheet_name: Optional[str] = None) -> Tuple[List[str], List[Tuple[Any, ...]]]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = ["".join(si.itertext()) for si in sr.findall(f"{ns}si")]
        sheet_names: List[str] = []
        if "xl/workbook.xml" in names:
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_names = [s.attrib.get("name", "") for s in wb.findall(f".//{ns}sheet")]
        sheet_files = sorted(
            (n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        if not sheet_files:
            return [], []
        chosen = 0
        if sheet_name and sheet_name in sheet_names:
            chosen = sheet_names.index(sheet_name)
        root = ET.fromstring(zf.read(sheet_files[min(chosen, len(sheet_files) - 1)]))
        raw_rows: List[List[str]] = []
        max_col = 0
        for r_el in root.findall(f".//{ns}row"):
            row_map: Dict[int, str] = {}
            nxt = 0
            for c_el in r_el.findall(f"{ns}c"):
                cidx = _excel_col_index(c_el.attrib.get("r", ""))
                if cidx is None:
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
                if cidx + 1 > max_col:
                    max_col = cidx + 1
            if any(str(v).strip() for v in row_map.values()):
                raw_rows.append([row_map.get(i, "") for i in range(max_col)])
        if not raw_rows:
            return [], []
        raw_rows = [r + [""] * max(0, max_col - len(r)) for r in raw_rows]
        headers = [h.strip() for h in raw_rows[0]]
        while headers and not headers[-1]:
            headers.pop()
        w = len(headers)
        rows = [tuple(r[:w] + [""] * max(0, w - len(r))) for r in raw_rows[1:]]
        return headers, rows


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
    id_cols: List[str] = []
    for idx, cname in enumerate(columns):
        clow = cname.strip().lower()
        vals = [r[idx] if idx < len(r) else None for r in rows]
        non_null = [v for v in vals if v is not None and str(v).strip().lower() not in MISSING_STRS]
        n_miss = n_rows - len(non_null)
        nums = [_to_float(v) for v in non_null]
        valid_nums = [x for x in nums if x is not None]
        distinct_str = sorted({str(v).strip() for v in non_null})
        is_numeric = len(non_null) > 0 and (len(valid_nums) / len(non_null) >= 0.85)

        is_seq_id = False
        if is_numeric and len(valid_nums) == n_rows and n_rows >= 10 and ID_SUB_RE.search(clow):
            if all(abs(x - round(x)) < 1e-9 for x in valid_nums):
                ints = [int(round(x)) for x in valid_nums]
                if ints == list(range(n_rows)) or ints == list(range(1, n_rows + 1)):
                    is_seq_id = True
        is_id = bool(ID_NAME_RE.match(clow)) or is_seq_id

        if is_id:
            id_cols.append(cname)
            role_lbl = "id"
            zero_var = False
        else:
            is_cat_kw = (clow == "y") or any(k in clow for k in CAT_KEYWORDS)
            is_group_candidate = (not is_numeric and 2 <= len(distinct_str) <= 12) or (
                is_numeric
                and 2 <= len(distinct_str) <= 10
                and all(abs(x - round(x)) < 1e-9 for x in valid_nums)
                and is_cat_kw
            )
            zero_var = False
            if is_numeric and len(valid_nums) >= 2:
                zero_var = (max(valid_nums) - min(valid_nums)) == 0.0
            if is_numeric and not is_group_candidate:
                numeric_cols.append(cname)
            if is_group_candidate:
                categorical_cols.append(cname)
            role_lbl = "categorical_group" if is_group_candidate else ("numeric" if is_numeric else "text_or_id")

        col_profiles.append({
            "name": cname,
            "inferred_role": role_lbl,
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
        "column_units": _extract_column_units(columns),
        "numeric_columns": numeric_cols,
        "categorical_columns": categorical_cols,
        "id_columns": id_cols,
    }


def _find_hdr(headers: List[str], patterns: Tuple[str, ...]) -> Optional[int]:
    norm = [re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in headers]
    for pat in patterns:
        for i, nh in enumerate(norm):
            if nh == pat or re.search(pat, nh):
                return i
    return None


def _extract_dict_entries(headers: List[str], rows: List[Tuple[Any, ...]]) -> Tuple[Dict[str, Dict[str, str]], List[List[str]]]:
    entries: Dict[str, Dict[str, str]] = {}
    preview_rows: List[List[str]] = [["" if v is None else str(v) for v in r] for r in rows[:25]]
    name_i = _find_hdr(headers, (r"^column_name$", r"^field_name$", r"^metric_name$", r"^field$", r"^variable$", r"^name$"))
    unit_i = _find_hdr(headers, (r"^unit$", r"target_unit", r"unit"))
    desc_i = _find_hdr(headers, (r"^description$", r"^notes?$", r"^meaning$"))
    if name_i is not None:
        for r in rows[:200]:
            if name_i >= len(r) or r[name_i] is None:
                continue
            cname = str(r[name_i]).strip()
            if not cname:
                continue
            info: Dict[str, str] = {}
            if unit_i is not None and unit_i < len(r) and r[unit_i] is not None:
                uv = str(r[unit_i]).strip()
                if uv and uv.lower() not in {"unitless", "none", "n/a", "na", "-"}:
                    info["unit"] = uv
            if desc_i is not None and desc_i < len(r) and r[desc_i] is not None:
                dv = str(r[desc_i]).strip()
                if dv:
                    info["description"] = dv
            if info:
                entries[cname] = info
    return entries, preview_rows


def _inspect_sqlite(db_path: Path, rel: str, sql_queries: List[str], dict_units: Dict[str, Dict[str, str]], ref_previews: List[Dict[str, Any]]) -> Dict[str, Any]:
    tables: List[Dict[str, Any]] = []
    errors: List[str] = []
    try:
        conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
        cur = conn.cursor()
        q_list = "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        sql_queries.append(f"-- [{rel}]\n{q_list}")
        cur.execute(q_list)
        tnames = [r[0] for r in cur.fetchall()]
        for t in tnames:
            qt = _quote_ident(t)
            q_info = f"PRAGMA table_info({qt});"
            q_cnt = f"SELECT COUNT(*) FROM {qt};"
            q_all = f"SELECT * FROM {qt};"
            sql_queries.extend([q_info, q_cnt, q_all])
            cur.execute(q_info)
            cols = [row[1] for row in cur.fetchall()]
            cur.execute(q_cnt)
            _ = cur.fetchone()
            cur.execute(q_all)
            rows = cur.fetchall()
            prof = _profile_rows(cols, rows)
            prof["table_name"] = t
            prof["role"] = _classify_role(t, cols)
            if prof["role"] == "reference":
                ents, prev = _extract_dict_entries(cols, rows)
                dict_units.update(ents)
                ref_previews.append({"source": f"{rel}::{t}", "headers": cols, "rows": prev})
            tables.append(prof)
        conn.close()
    except Exception as exc:
        errors.append(f"SQLite inspect error for {rel}: {exc}")
    return {"file": rel, "path": str(db_path.resolve()), "sha256": _sha256(db_path), "kind": "sqlite", "tables": tables, "errors": errors}


def _inspect_csv(csv_path: Path, rel: str, dict_units: Dict[str, Dict[str, str]], ref_previews: List[Dict[str, Any]]) -> Dict[str, Any]:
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
    prof["role"] = _classify_role(rel, headers)
    if prof["role"] == "reference":
        ents, prev = _extract_dict_entries(headers, data_rows)
        dict_units.update(ents)
        ref_previews.append({"source": rel, "headers": headers, "rows": prev})
    return prof


def _inspect_xlsx(xlsx_path: Path, rel: str, dict_units: Dict[str, Dict[str, str]], ref_previews: List[Dict[str, Any]]) -> Dict[str, Any]:
    headers, data_rows = read_xlsx_sheet(xlsx_path)
    prof = _profile_rows(headers, data_rows)
    prof["file"] = rel
    prof["path"] = str(xlsx_path.resolve())
    prof["sha256"] = _sha256(xlsx_path)
    prof["kind"] = "xlsx"
    prof["role"] = _classify_role(rel, headers)
    if prof["role"] == "reference":
        ents, prev = _extract_dict_entries(headers, data_rows)
        dict_units.update(ents)
        ref_previews.append({"source": rel, "headers": headers, "rows": prev})
    return prof


def _extract_required_outputs(case_data: Dict[str, Any], task_md: str) -> List[str]:
    blob = f"{task_md}\n{json.dumps(case_data, ensure_ascii=False)}"
    out: List[str] = []
    for m in re.finditer(r"(/app/output/[A-Za-z0-9_.\-/]+)", blob):
        p = m.group(1).rstrip(".,;)`\"'")
        if p not in out:
            out.append(p)
    return out


def _compute_snapshot_parity(sqlite_sources: List[Dict[str, Any]], tabular_sources: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    data_db_tables = [t for db in sqlite_sources for t in db["tables"] if t.get("role") == "data"]
    data_csvs = [t for t in tabular_sources if t.get("role") == "data"]
    if not data_db_tables or not data_csvs:
        return None
    bt = max(data_db_tables, key=lambda t: t["row_count"])
    bc = max(data_csvs, key=lambda t: t["row_count"])
    db_cols = {c["name"].lower() for c in bt["columns"]}
    csv_cols = {c["name"].lower() for c in bc["columns"]}
    overlap = len(db_cols & csv_cols) / max(1, len(db_cols | csv_cols))
    return {
        "sqlite_table": bt["table_name"],
        "sqlite_rows": bt["row_count"],
        "csv_file": bc["file"],
        "csv_rows": bc["row_count"],
        "row_count_match": bt["row_count"] == bc["row_count"],
        "column_jaccard": round(overlap, 4),
    }


def inspect_stats_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    raw_checksums: Dict[str, str] = {}
    sqlite_sources: List[Dict[str, Any]] = []
    tabular_sources: List[Dict[str, Any]] = []
    doc_sources: List[Dict[str, Any]] = []
    sql_queries: List[str] = []
    dict_units: Dict[str, Dict[str, str]] = {}
    ref_previews: List[Dict[str, Any]] = []
    warnings: List[str] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(input_dir)).replace("\\", "/")
        raw_checksums[rel] = _sha256(p)
        if p.name in {"case.json", "input.json", "task.md"}:
            continue
        ext = p.suffix.lower()
        if ext in {".db", ".sqlite", ".sqlite3"}:
            info = _inspect_sqlite(p, rel, sql_queries, dict_units, ref_previews)
            sqlite_sources.append(info)
            warnings.extend(info["errors"])
        elif ext in {".csv", ".tsv"}:
            try:
                tabular_sources.append(_inspect_csv(p, rel, dict_units, ref_previews))
            except Exception as exc:
                warnings.append(f"Delimited inspect error for {rel}: {exc}")
        elif ext == ".xlsx":
            try:
                tabular_sources.append(_inspect_xlsx(p, rel, dict_units, ref_previews))
            except Exception as exc:
                warnings.append(f"XLSX inspect error for {rel}: {exc}")
        elif ext in {".json", ".md", ".txt", ".yaml", ".yml"}:
            doc_sources.append({"file": rel, "path": str(p.resolve()), "excerpt": p.read_text(encoding="utf-8", errors="replace")[:10000]})

    parity = _compute_snapshot_parity(sqlite_sources, tabular_sources)
    profile = {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "raw_checksums": raw_checksums,
        "output_contract_keys": _extract_contract_keys(case_data),
        "output_contract_schema": _extract_contract_schema(case_data),
        "required_output_files": _extract_required_outputs(case_data, task_md),
        "dictionary_units": dict_units,
        "sql_queries": sql_queries,
        "snapshot_parity": parity,
        "sqlite_sources": sqlite_sources,
        "tabular_sources": tabular_sources,
        "doc_sources": doc_sources,
        "case_hints": {
            k: case_data[k]
            for k in (
                "group_col", "target_col", "outcome_col", "target_cols",
                "corr_cols", "paired_cols", "contingency_cols", "alpha",
                "table", "question", "hypotheses",
            )
            if k in case_data
        },
        "task_md_excerpt": task_md[:5000],
        "warnings": warnings,
    }
    (out_dir / "stats_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Statistical Case Profile (`case_id={profile['case_id']}`)",
        f"- Required `output_contract` keys: `{profile['output_contract_keys']}`",
        f"- Required output files: `{profile['required_output_files']}`",
        f"- SQLite DBs: `{len(sqlite_sources)}` | Tabular files (CSV/TSV/XLSX): `{len(tabular_sources)}` | Dictionary entries: `{len(dict_units)}`",
    ]
    if parity:
        lines.append(
            f"- Snapshot parity: `{parity['sqlite_table']}` ({parity['sqlite_rows']} rows) vs "
            f"`{parity['csv_file']}` ({parity['csv_rows']} rows) | match=`{parity['row_count_match']}` | col_jaccard=`{parity['column_jaccard']}`"
        )
    for db in sqlite_sources:
        lines.append(f"\n## SQLite: `{db['file']}`")
        for t in db["tables"]:
            lines.append(
                f"- Table `{t['table_name']}` (role=`{t['role']}`): rows=`{t['row_count']}`, exact_dups=`{t['exact_duplicate_rows']}`, "
                f"ids={t['id_columns']}, groups={t['categorical_columns']}, numeric={t['numeric_columns'][:10]}, units={t['column_units']}"
            )
    for tab in tabular_sources:
        lines.append(
            f"\n## Table: `{tab['file']}` ({tab['kind']}, role=`{tab['role']}`): rows=`{tab['row_count']}`, "
            f"exact_dups=`{tab['exact_duplicate_rows']}`, ids={tab['id_columns']}, groups={tab['categorical_columns']}, numeric={tab['numeric_columns'][:10]}, units={tab['column_units']}"
        )
    if ref_previews:
        lines.append("\n## Reference / Dictionary Table Previews (up to 25 rows)")
        for rp in ref_previews:
            hdrs = rp["headers"]
            lines.append(f"\n### `{rp['source']}`")
            lines.append("| " + " | ".join(hdrs) + " |")
            lines.append("|" + "|".join(["---"] * len(hdrs)) + "|")
            for row in rp["rows"]:
                lines.append("| " + " | ".join(str(row[i] if i < len(row) else "").replace("|", "\\|") for i in range(len(hdrs))) + " |")
    if warnings:
        lines.append("\n## Warnings")
        for w in warnings:
            lines.append(f"- {w}")
    (out_dir / "stats_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect SQLite & CSV/TSV/XLSX sources for statistical analysis (v3).")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/stats")
    args = parser.parse_args()
    prof = inspect_stats_case(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps({
        "case_id": prof["case_id"],
        "sqlite_sources": len(prof["sqlite_sources"]),
        "tabular_sources": len(prof["tabular_sources"]),
        "dictionary_units_count": len(prof["dictionary_units"]),
        "snapshot_parity": prof["snapshot_parity"],
        "warnings": prof["warnings"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
