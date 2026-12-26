#!/usr/bin/env python3
"""
inspect_stats_case.py (v4) — Read-only profiler for statistical inference tasks.

Profiles CSV/TSV, pure-stdlib .xlsx, and SQLite databases: captures SHA-256 checksums,
separates data vs reference/dictionary tables, checks SQLite-vs-CSV snapshot parity,
excludes ID columns, detects integer-coded class columns (target/y/origin/variety),
extracts header/dictionary units, counts exact duplicates & sentinels, and writes
/app/work/stats/stats_profile.json + concise stats_digest.md.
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
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", ".", "-", "--", "missing"}
SENTINELS = {"-999", "-9999", "9999", "-999.0", "-9999.0", "9999.0"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _decode(raw: bytes) -> Tuple[str, str]:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def read_delimited(path: Path) -> Tuple[List[str], List[Dict[str, str]], Dict[str, Any]]:
    txt, enc = _decode(path.read_bytes())
    lines = [ln for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return [], [], {"encoding": enc, "delimiter": ",", "empty": True}
    delim = "\t" if path.suffix.lower() == ".tsv" else max((",", "\t", ";"), key=lambda d: "\n".join(lines[:15]).count(d))
    rd = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delim)
    cols = [str(c or "").strip() for c in (rd.fieldnames or [])]
    rows = [{str(k or "").strip(): ("" if v is None else str(v).strip()) for k, v in r.items()} for r in rd]
    return cols, rows, {"encoding": enc, "delimiter": delim, "empty": len(rows) == 0}


def read_xlsx_stdlib(path: Path) -> Dict[str, Tuple[List[str], List[Dict[str, str]]]]:
    out: Dict[str, Tuple[List[str], List[Dict[str, str]]]] = {}
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path, "r") as zf:
        shared: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sr.findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))
        sheets: List[Tuple[str, str]] = []
        if "xl/workbook.xml" in zf.namelist():
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            rels: Dict[str, str] = {}
            if "xl/_rels/workbook.xml.rels" in zf.namelist():
                rr = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                for rel in rr:
                    tgt = rel.attrib.get("Target", "").lstrip("/")
                    if tgt and not tgt.startswith("xl/"):
                        tgt = "xl/" + tgt
                    rels[rel.attrib.get("Id", "")] = tgt
            for sh in wb.findall(".//m:sheets/m:sheet", ns):
                rid = sh.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")
                if rid in rels and rels[rid] in zf.namelist():
                    sheets.append((sh.attrib.get("name", "Sheet"), rels[rid]))
        if not sheets:
            sheets = [(Path(n).stem, n) for n in sorted(zf.namelist()) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]

        def cidx(ref: str) -> int:
            idx = 0
            for ch in "".join(c for c in ref if c.isalpha()).upper():
                idx = idx * 26 + (ord(ch) - 64)
            return max(0, idx - 1)

        for sh_name, xp in sheets:
            root = ET.fromstring(zf.read(xp))
            grid: List[List[str]] = []
            max_c = 0
            for row_el in root.findall(".//m:sheetData/m:row", ns):
                vals: Dict[int, str] = {}
                for c_el in row_el.findall("m:c", ns):
                    ci = cidx(c_el.attrib.get("r", "A1"))
                    ct = c_el.attrib.get("t", "")
                    v_el = c_el.find("m:v", ns)
                    is_el = c_el.find("m:is", ns)
                    val = ""
                    if ct == "s" and v_el is not None and v_el.text is not None:
                        try:
                            val = shared[int(v_el.text)]
                        except (ValueError, IndexError):
                            val = v_el.text
                    elif ct == "inlineStr" and is_el is not None:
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
            rows = [{headers[i]: (rr[i] if i < len(rr) else "") for i in range(len(headers))} for rr in grid[1:] if any(str(x).strip() for x in rr)]
            out[sh_name] = (headers, rows)
    return out


def _try_float(s: str) -> Optional[float]:
    t = str(s or "").strip()
    if t.lower() in MISSING_TOKENS or t in SENTINELS:
        return None
    try:
        v = float(t)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _profile_table(name: str, src: str, cols: List[str], rows: List[Dict[str, Any]], meta: Dict[str, Any]) -> Dict[str, Any]:
    n = len(rows)
    sigs = [tuple(str(r.get(c, "")).strip() for c in cols) for r in rows]
    dups = n - len(set(sigs))
    role = "reference" if (REF_NAME_RE.search(name) or (n <= 40 and len(cols) <= 4 and any(k in " ".join(cols).lower() for k in ("unit", "description", "definition", "meaning")))) else "data"
    hdr_units: Dict[str, str] = {}
    id_cols, cat_cols, num_cols = [], [], []
    col_stats = []
    for c in cols:
        m = UNIT_HDR_RE.match(c)
        if m:
            hdr_units[c] = m.group(2).strip()
        vals = [str(r.get(c, "") if r.get(c) is not None else "").strip() for r in rows]
        non_empty = [v for v in vals if v.lower() not in MISSING_TOKENS]
        sent = sum(1 for v in vals if v in SENTINELS)
        nums = [x for x in (_try_float(v) for v in vals) if x is not None]
        uniq = len(set(non_empty))
        is_id = bool(ID_COL_RE.match(c))
        if not is_id and n >= 10 and uniq == n and nums:
            ints = [int(v) for v in nums if float(v).is_integer()]
            if len(ints) == n and sorted(ints) == list(range(min(ints), min(ints) + n)):
                is_id = True
        all_int = bool(nums) and len(nums) == len(non_empty) and all(float(v).is_integer() for v in nums)
        is_cat = (not is_id) and (
            (len(non_empty) > 0 and len(nums) < max(1, int(0.8 * len(non_empty))) and 2 <= uniq <= min(20, max(2, n // 3)))
            or (all_int and 2 <= uniq <= 10 and bool(CLASS_COL_RE.match(c)))
            or (all_int and 2 <= uniq <= 6 and n >= 30 and c.lower() in {"class", "target", "label", "y", "origin", "species", "variety"})
        )
        if is_id:
            id_cols.append(c)
        elif is_cat:
            cat_cols.append(c)
        elif len(nums) >= max(1, int(0.7 * max(1, len(non_empty)))):
            num_cols.append(c)
        cs: Dict[str, Any] = {"name": c, "missing": n - len(non_empty), "sentinels": sent, "unique": uniq, "is_id": is_id, "is_cat": is_cat, "unit": hdr_units.get(c, "")}
        if nums:
            cs["min"], cs["max"], cs["mean"] = round(min(nums), 4), round(max(nums), 4), round(sum(nums) / len(nums), 4)
        elif is_cat:
            cs["top"] = dict(Counter(non_empty).most_common(5))
        col_stats.append(cs)
    dict_units: Dict[str, str] = {}
    if role == "reference" and cols and rows:
        nc = next((c for c in cols if any(k in c.lower() for k in ("col", "field", "var", "name", "metric"))), cols[0])
        uc = next((c for c in cols if "unit" in c.lower() or "单位" in c), None)
        if uc:
            for r in rows:
                k, u = str(r.get(nc, "")).strip(), str(r.get(uc, "")).strip()
                if k and u:
                    dict_units[k] = u
    return {
        "name": name, "source_path": src, "role": role, "row_count": n, "col_count": len(cols),
        "columns": cols, "exact_duplicates": dups, "id_columns": id_cols,
        "categorical_columns": cat_cols, "numeric_columns": num_cols,
        "header_units": hdr_units, "dictionary_units": dict_units, "column_stats": col_stats,
        "sample_rows": rows[:3] if role == "data" else rows[:25], "meta": meta,
    }


def inspect_stats_case(input_dir: Path) -> Dict[str, Any]:
    case_obj: Dict[str, Any] = {}
    cp = input_dir / "case.json"
    if cp.is_file():
        try:
            case_obj = json.loads(cp.read_text(encoding="utf-8", errors="replace"))
        except Exception as exc:
            case_obj = {"_parse_error": str(exc)}
    files, tables, warnings = [], [], []
    units: Dict[str, str] = {}
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files.append({"rel_path": rel, "path": str(p), "size_bytes": p.stat().st_size, "sha256": sha256_file(p)})
        suf = p.suffix.lower()
        try:
            if suf in (".csv", ".tsv"):
                cols, rows, meta = read_delimited(p)
                t = _profile_table(rel, str(p), cols, rows, {"kind": suf.lstrip("."), **meta})
                tables.append(t); units.update(t["header_units"]); units.update(t["dictionary_units"])
            elif suf == ".xlsx":
                for sh, (cols, rows) in read_xlsx_stdlib(p).items():
                    t = _profile_table(f"{rel}::{sh}", str(p), cols, rows, {"kind": "xlsx", "sheet": sh})
                    tables.append(t); units.update(t["header_units"]); units.update(t["dictionary_units"])
            elif suf in (".db", ".sqlite", ".sqlite3"):
                con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
                try:
                    for (tn,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall():
                        st = tn.replace('"', '""')
                        rc = con.execute(f'SELECT * FROM "{st}"')
                        cols = [d[0] for d in (rc.description or [])]
                        rows = [{cols[i]: ("" if rr[i] is None else str(rr[i])) for i in range(len(cols))} for rr in rc.fetchall()]
                        t = _profile_table(f"{rel}::{tn}", str(p), cols, rows, {"kind": "sqlite", "table": tn})
                        tables.append(t); units.update(t["header_units"]); units.update(t["dictionary_units"])
                finally:
                    con.close()
        except Exception as exc:
            warnings.append(f"Failed reading {rel}: {type(exc).__name__}: {exc}")

    # Check SQLite-vs-CSV snapshot parity when both exist
    data_t = [t for t in tables if t["role"] == "data"]
    sql_t = [t for t in data_t if t["meta"].get("kind") == "sqlite"]
    csv_t = [t for t in data_t if t["meta"].get("kind") in ("csv", "tsv")]
    parity = []
    for s in sql_t:
        for c in csv_t:
            if set(s["columns"]) == set(c["columns"]):
                parity.append({"sqlite": s["name"], "csv": c["name"], "row_match": s["row_count"] == c["row_count"], "sqlite_rows": s["row_count"], "csv_rows": c["row_count"]})

    return {
        "case_id": str(case_obj.get("case_id") or ""),
        "input_dir": str(input_dir),
        "output_contract": case_obj.get("output_contract") or {},
        "files": files,
        "has_sqlite": bool(sql_t),
        "data_tables": data_t,
        "reference_tables": [t for t in tables if t["role"] == "reference"],
        "snapshot_parity": parity,
        "combined_units": units,
        "warnings": warnings,
    }


def render_digest(prof: Dict[str, Any]) -> str:
    lines = [
        f"# Statistical Analysis Case Digest (`{prof.get('case_id')}`)",
        "",
        f"- Data Tables: `{len(prof['data_tables'])}` | Reference/Dict: `{len(prof['reference_tables'])}` | SQLite: `{prof['has_sqlite']}`",
        f"- Units: `{json.dumps(prof['combined_units'], ensure_ascii=False)}`",
        f"- Snapshot Parity: `{json.dumps(prof['snapshot_parity'], ensure_ascii=False)}`",
        f"- `output_contract`: `{json.dumps(prof['output_contract'], ensure_ascii=False)}`",
        "",
    ]
    for t in prof["data_tables"]:
        lines += [
            f"## `{t['name']}` ({t['row_count']} rows, exact_dups={t['exact_duplicates']})",
            f"- ID: `{t['id_columns']}` | Cat: `{t['categorical_columns']}` | Num: `{t['numeric_columns']}`",
            "| Column | Miss | Sent | Uniq | Role | Min | Max | Mean | Unit |",
            "|---|---:|---:|---:|---|---:|---:|---:|---|",
        ]
        for c in t["column_stats"]:
            rl = "ID" if c["is_id"] else ("CAT" if c["is_cat"] else "NUM")
            lines.append(f"| {c['name']} | {c['missing']} | {c['sentinels']} | {c['unique']} | {rl} | {c.get('min','')} | {c.get('max','')} | {c.get('mean','')} | {c.get('unit','')} |")
        lines.append("")
    if prof["warnings"]:
        lines += ["## Warnings", *(f"- {w}" for w in prof["warnings"]), ""]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect statistical inference case (v4).")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--out-dir", default="/app/work/stats")
    args = ap.parse_args()
    od = Path(args.out_dir); od.mkdir(parents=True, exist_ok=True)
    prof = inspect_stats_case(Path(args.input_dir))
    (od / "stats_profile.json").write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (od / "stats_digest.md").write_text(render_digest(prof), encoding="utf-8")
    print(f"Profiled stats case={prof['case_id']!r}: {len(prof['data_tables'])} data, {len(prof['reference_tables'])} ref -> {od}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
