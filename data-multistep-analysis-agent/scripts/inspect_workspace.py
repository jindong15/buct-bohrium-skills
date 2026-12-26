#!/usr/bin/env python3
"""
inspect_workspace.py — Read-only workspace profiler for data-multistep-analysis-agent (v4).

Scans /input/case.json, task.md, SQLite databases (.db/.sqlite/.sqlite3), CSV/TSV,
and pure-stdlib .xlsx workbooks. Separates data tables from reference/dictionary
tables, detects ID columns and integer-coded class columns (including Wine target/y/origin),
extracts header/dictionary units, counts exact duplicates, missing/sentinel values,
records SHA-256 checksums, and writes concise /app/work/case_profile.json + case_digest.md.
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
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


REF_NAME_RE = re.compile(r"(dict|dictionary|meta|metadata|schema|codebook|lookup|glossary|variable|field)", re.I)
ID_COL_RE = re.compile(r"^(id|row_?id|sample_?id|record_?id|index|unnamed:\s*0|obs_?id|idx|seq)$", re.I)
CLASS_COL_RE = re.compile(r"^(class|target|label|group|species|variety|origin|cultivar|category|type|cohort|arm|y|cluster)$", re.I)
UNIT_HDR_RE = re.compile(r"^(.+?)\s*[\(\[（]([^\)\]）]{1,24})[\)\]）]\s*$")
SENTINELS = {"-999", "-9999", "9999", "-999.0", "-9999.0", "9999.0"}
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", ".", "-", "--", "missing"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def decode_text_bytes(raw: bytes) -> Tuple[str, str]:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def read_delimited(path: Path) -> Tuple[List[str], List[Dict[str, str]], Dict[str, Any]]:
    raw = path.read_bytes()
    txt, enc = decode_text_bytes(raw)
    lines = [ln for ln in txt.splitlines() if ln.strip()]
    if not lines:
        return [], [], {"encoding": enc, "delimiter": ",", "empty": True}
    sample = "\n".join(lines[:15])
    if path.suffix.lower() == ".tsv":
        delim = "\t"
    else:
        counts = {d: sample.count(d) for d in (",", "\t", ";")}
        delim = max(counts, key=counts.get) if max(counts.values()) > 0 else ","
    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delim)
    cols = [str(c or "").strip() for c in (reader.fieldnames or [])]
    rows: List[Dict[str, str]] = []
    for r in reader:
        rows.append({str(k or "").strip(): ("" if v is None else str(v).strip()) for k, v in r.items()})
    return cols, rows, {"encoding": enc, "delimiter": delim, "empty": len(rows) == 0}


def read_xlsx_stdlib(path: Path) -> Dict[str, Tuple[List[str], List[Dict[str, str]]]]:
    """Pure-stdlib .xlsx reader returning {sheet_name: (headers, rows)}."""
    out: Dict[str, Tuple[List[str], List[Dict[str, str]]]] = {}
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path, "r") as zf:
        shared: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot.findall("m:si", ns):
                parts = [t.text or "" for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")]
                shared.append("".join(parts))

        sheet_names: List[Tuple[str, str]] = []
        if "xl/workbook.xml" in zf.namelist():
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            rels: Dict[str, str] = {}
            rel_path = "xl/_rels/workbook.xml.rels"
            if rel_path in zf.namelist():
                rr = ET.fromstring(zf.read(rel_path))
                for rel in rr:
                    rid = rel.attrib.get("Id", "")
                    tgt = rel.attrib.get("Target", "").lstrip("/")
                    if tgt and not tgt.startswith("xl/"):
                        tgt = "xl/" + tgt
                    rels[rid] = tgt
            for sh in wb.findall(".//m:sheets/m:sheet", ns):
                nm = sh.attrib.get("name", "Sheet")
                rid = sh.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")
                if rid in rels and rels[rid] in zf.namelist():
                    sheet_names.append((nm, rels[rid]))
        if not sheet_names:
            for nm in sorted(zf.namelist()):
                if nm.startswith("xl/worksheets/sheet") and nm.endswith(".xml"):
                    sheet_names.append((Path(nm).stem, nm))

        def col_idx(cell_ref: str) -> int:
            letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
            idx = 0
            for ch in letters:
                idx = idx * 26 + (ord(ch) - 64)
            return max(0, idx - 1)

        for sh_name, xml_path in sheet_names:
            root = ET.fromstring(zf.read(xml_path))
            grid: List[List[str]] = []
            max_c = 0
            for row_el in root.findall(".//m:sheetData/m:row", ns):
                vals: Dict[int, str] = {}
                for c_el in row_el.findall("m:c", ns):
                    ci = col_idx(c_el.attrib.get("r", "A1"))
                    ctype = c_el.attrib.get("t", "")
                    v_el = c_el.find("m:v", ns)
                    is_el = c_el.find("m:is", ns)
                    val = ""
                    if ctype == "s" and v_el is not None and v_el.text is not None:
                        try:
                            val = shared[int(v_el.text)]
                        except (ValueError, IndexError):
                            val = v_el.text
                    elif ctype == "inlineStr" and is_el is not None:
                        val = "".join(t.text or "" for t in is_el.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
                    elif v_el is not None and v_el.text is not None:
                        val = v_el.text
                    vals[ci] = val.strip()
                    max_c = max(max_c, ci + 1)
                if vals:
                    grid.append([vals.get(i, "") for i in range(max_c)])
            if not grid:
                out[sh_name] = ([], [])
                continue
            headers = [h if h else f"col_{i+1}" for i, h in enumerate(grid[0])]
            rows: List[Dict[str, str]] = []
            for rr in grid[1:]:
                if any(str(x).strip() for x in rr):
                    rows.append({headers[i]: (rr[i] if i < len(rr) else "") for i in range(len(headers))})
            out[sh_name] = (headers, rows)
    return out


def _try_float(s: str) -> Optional[float]:
    if s is None:
        return None
    t = str(s).strip()
    if t.lower() in MISSING_TOKENS or t in SENTINELS:
        return None
    try:
        v = float(t)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _profile_table(name: str, source_path: str, cols: List[str], rows: List[Dict[str, Any]], extra: Dict[str, Any]) -> Dict[str, Any]:
    n = len(rows)
    row_sigs = [tuple(str(r.get(c, "")).strip() for c in cols) for r in rows]
    exact_dups = n - len(set(row_sigs))
    role = "reference" if (REF_NAME_RE.search(name) or (n <= 40 and len(cols) <= 4 and any(k in " ".join(cols).lower() for k in ("unit", "description", "definition", "meaning")))) else "data"

    units_from_headers: Dict[str, str] = {}
    col_stats: List[Dict[str, Any]] = []
    id_cols: List[str] = []
    cat_cols: List[str] = []
    num_cols: List[str] = []

    for c in cols:
        m = UNIT_HDR_RE.match(c)
        if m:
            units_from_headers[c] = m.group(2).strip()
        raw_vals = [str(r.get(c, "") if r.get(c) is not None else "").strip() for r in rows]
        miss = sum(1 for v in raw_vals if v.lower() in MISSING_TOKENS)
        sent = sum(1 for v in raw_vals if v in SENTINELS)
        nums = [_try_float(v) for v in raw_vals]
        valid_nums = [v for v in nums if v is not None]
        non_empty = [v for v in raw_vals if v.lower() not in MISSING_TOKENS]
        uniq = len(set(non_empty))

        is_id = bool(ID_COL_RE.match(c))
        if not is_id and n >= 10 and uniq == n and valid_nums:
            ints = [int(v) for v in valid_nums if float(v).is_integer()]
            if len(ints) == n and sorted(ints) == list(range(min(ints), min(ints) + n)):
                is_id = True

        all_int = bool(valid_nums) and len(valid_nums) == len(non_empty) and all(float(v).is_integer() for v in valid_nums)
        is_cat = (not is_id) and (
            (len(non_empty) > 0 and len(valid_nums) < max(1, int(0.8 * len(non_empty))) and 2 <= uniq <= min(20, max(2, n // 3)))
            or (all_int and 2 <= uniq <= 10 and bool(CLASS_COL_RE.match(c)))
            or (all_int and 2 <= uniq <= 6 and n >= 30 and c.lower() in {"class", "target", "label", "y", "origin", "species", "variety"})
        )
        if is_id:
            id_cols.append(c)
        elif is_cat:
            cat_cols.append(c)
        elif len(valid_nums) >= max(1, int(0.7 * max(1, len(non_empty)))):
            num_cols.append(c)

        cs: Dict[str, Any] = {
            "name": c,
            "missing": miss,
            "sentinels": sent,
            "unique": uniq,
            "is_id": is_id,
            "is_categorical": is_cat,
            "unit_hint": units_from_headers.get(c, ""),
        }
        if valid_nums:
            cs["min"] = round(min(valid_nums), 4)
            cs["max"] = round(max(valid_nums), 4)
            cs["mean"] = round(sum(valid_nums) / len(valid_nums), 4)
        elif is_cat:
            top = Counter(non_empty).most_common(5)
            cs["top_values"] = {k: v for k, v in top}
        col_stats.append(cs)

    dict_units: Dict[str, str] = {}
    if role == "reference" and cols and rows:
        name_col = next((c for c in cols if any(k in c.lower() for k in ("col", "field", "var", "name", "metric"))), cols[0])
        unit_col = next((c for c in cols if "unit" in c.lower() or "单位" in c), None)
        if unit_col:
            for r in rows:
                k = str(r.get(name_col, "")).strip()
                u = str(r.get(unit_col, "")).strip()
                if k and u:
                    dict_units[k] = u

    return {
        "name": name,
        "source_path": source_path,
        "role": role,
        "row_count": n,
        "col_count": len(cols),
        "columns": cols,
        "exact_duplicates": exact_dups,
        "id_columns": id_cols,
        "categorical_columns": cat_cols,
        "numeric_columns": num_cols,
        "header_units": units_from_headers,
        "dictionary_units": dict_units,
        "column_stats": col_stats,
        "sample_rows": rows[:3] if role == "data" else rows[:20],
        "extra": extra,
    }


def inspect_workspace(input_dir: Path) -> Dict[str, Any]:
    case_obj: Dict[str, Any] = {}
    case_path = input_dir / "case.json"
    if case_path.is_file():
        try:
            case_obj = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
        except Exception as exc:
            case_obj = {"_parse_error": str(exc)}

    task_md = ""
    for cand in (input_dir / "task.md", input_dir.parent / "task.md"):
        if cand.is_file():
            task_md = cand.read_text(encoding="utf-8", errors="replace")
            break

    files_meta: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    warnings: List[str] = []
    combined_units: Dict[str, str] = {}

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        digest = sha256_file(p)
        files_meta.append({"rel_path": rel, "path": str(p), "size_bytes": p.stat().st_size, "sha256": digest})
        suf = p.suffix.lower()
        try:
            if suf in (".csv", ".tsv"):
                cols, rows, meta = read_delimited(p)
                t = _profile_table(rel, str(p), cols, rows, {"kind": suf.lstrip("."), **meta})
                tables.append(t)
                combined_units.update(t["header_units"])
                combined_units.update(t["dictionary_units"])
            elif suf == ".xlsx":
                sheets = read_xlsx_stdlib(p)
                for sh_name, (cols, rows) in sheets.items():
                    t = _profile_table(f"{rel}::{sh_name}", str(p), cols, rows, {"kind": "xlsx", "sheet": sh_name})
                    tables.append(t)
                    combined_units.update(t["header_units"])
                    combined_units.update(t["dictionary_units"])
            elif suf in (".db", ".sqlite", ".sqlite3"):
                uri = f"file:{p.as_posix()}?mode=ro"
                con = sqlite3.connect(uri, uri=True)
                try:
                    cur = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
                    tnames = [r[0] for r in cur.fetchall()]
                    for tn in tnames:
                        safe_tn = tn.replace('"', '""')
                        rcur = con.execute(f'SELECT * FROM "{safe_tn}"')
                        cols = [d[0] for d in (rcur.description or [])]
                        raw_rows = rcur.fetchall()
                        rows = [{cols[i]: ("" if rr[i] is None else str(rr[i])) for i in range(len(cols))} for rr in raw_rows]
                        t = _profile_table(f"{rel}::{tn}", str(p), cols, rows, {"kind": "sqlite", "table": tn})
                        tables.append(t)
                        combined_units.update(t["header_units"])
                        combined_units.update(t["dictionary_units"])
                finally:
                    con.close()
        except Exception as exc:
            warnings.append(f"Failed to read {rel}: {type(exc).__name__}: {exc}")

    return {
        "case_id": str(case_obj.get("case_id") or ""),
        "input_dir": str(input_dir),
        "output_contract": case_obj.get("output_contract") or {},
        "case_keys": list(case_obj.keys()),
        "task_md_excerpt": task_md[:4000],
        "files": files_meta,
        "has_sqlite": any(t["extra"].get("kind") == "sqlite" for t in tables),
        "data_tables": [t for t in tables if t["role"] == "data"],
        "reference_tables": [t for t in tables if t["role"] == "reference"],
        "combined_units": combined_units,
        "warnings": warnings,
    }


def render_digest(profile: Dict[str, Any]) -> str:
    lines = [
        f"# Workspace Digest (`{profile.get('case_id')}`)",
        "",
        f"- Files: `{len(profile['files'])}` | Has SQLite: `{profile['has_sqlite']}`",
        f"- Data Tables: `{len(profile['data_tables'])}` | Reference/Dict Tables: `{len(profile['reference_tables'])}`",
        f"- `output_contract`: `{json.dumps(profile.get('output_contract') or {}, ensure_ascii=False)}`",
        "",
    ]
    if profile["warnings"]:
        lines += ["## Warnings", *(f"- {w}" for w in profile["warnings"]), ""]
    if profile["combined_units"]:
        lines += ["## Detected Units", json.dumps(profile["combined_units"], ensure_ascii=False), ""]
    lines.append("## Data Tables")
    for t in profile["data_tables"]:
        lines += [
            f"### `{t['name']}` ({t['row_count']} rows x {t['col_count']} cols, exact_dups={t['exact_duplicates']})",
            f"- ID cols: `{t['id_columns']}` | Categorical cols: `{t['categorical_columns']}` | Numeric cols: `{t['numeric_columns']}`",
            "| Column | Miss | Sent | Uniq | Role | Min | Max | Mean | Unit |",
            "|---|---:|---:|---:|---|---:|---:|---:|---|",
        ]
        for c in t["column_stats"]:
            role = "ID" if c["is_id"] else ("CAT" if c["is_categorical"] else "NUM")
            lines.append(
                f"| {c['name']} | {c['missing']} | {c['sentinels']} | {c['unique']} | {role} | {c.get('min','')} | {c.get('max','')} | {c.get('mean','')} | {c.get('unit_hint','')} |"
            )
        lines.append("")
    if profile["reference_tables"]:
        lines.append("## Reference / Dictionary Tables")
        for t in profile["reference_tables"]:
            lines.append(f"### `{t['name']}` ({t['row_count']} rows)")
            for r in t["sample_rows"][:15]:
                lines.append(f"- {r}")
            lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only workspace profiler for multistep scientific analysis (v4).")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--out-dir", default="/app/work")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    profile = inspect_workspace(Path(args.input_dir))
    (out_dir / "case_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "case_digest.md").write_text(render_digest(profile), encoding="utf-8")
    print(f"Profiled case={profile['case_id']!r}: {len(profile['data_tables'])} data table(s), {len(profile['reference_tables'])} ref table(s) -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
