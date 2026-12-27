#!/usr/bin/env python3
"""
inspect_cleaning_case.py (v4) — Read-only profiler for workorder-driven data cleaning.

Separates data_tables from reference_tables / rule docs, embeds data dictionary rows
and cleaning workorder excerpts directly in cleaning_digest.md, probes raw byte
encoding / BOM / mojibake / delimiter / preamble lines / header units / duplicates /
sentinels / LOD / preserved `mean ± SD` expressions, and records raw SHA-256 digests.
Never assumes a `quality-gold.md` file exists.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


REF_NAME_RE = re.compile(r"(dict|dictionary|rule|qc|unit|workorder|meta|schema|codebook|spec|readme|glossary)", re.I)
UNIT_HDR_RE = re.compile(r"^(.+?)\s*[\(\[（]([^\)\]）]{1,28})[\)\]）]\s*$")
MOJIBAKE_MARKERS = ("Âµ", "Â°", "Â±", "Ã—", "ï»¿", "âˆ’", "â€“")
SENTINELS = {"-999", "-9999", "9999", "-999.0", "-9999.0", "9999.0"}
LOD_RE = re.compile(r"^(?:<|≤|<=|below\s*lod|nd|bdl|blq|n\.d\.|未检出|低于检出限)", re.I)
AGG_EXPR_RE = re.compile(r"^\s*[-+]?\d+(?:\.\d+)?\s*(?:±|\+/-|\+\s*/\s*-)\s*\d+(?:\.\d+)?")
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", ".", "-", "--", "missing"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_encoding_and_decode(raw: bytes) -> Tuple[str, str, bool]:
    has_bom = raw.startswith(b"\xef\xbb\xbf") or raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff")
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), enc, has_bom
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace", has_bom


def read_delimited_with_preamble(path: Path) -> Tuple[List[str], List[Dict[str, str]], Dict[str, Any]]:
    raw = path.read_bytes()
    txt, enc, has_bom = detect_encoding_and_decode(raw)
    mojibake_hits = [m for m in MOJIBAKE_MARKERS if m in txt]
    all_lines = txt.splitlines()
    # Skip leading comment/metadata preamble lines (#, //, or blank)
    preamble = 0
    while preamble < len(all_lines):
        s = all_lines[preamble].strip()
        if not s or s.startswith("#") or s.startswith("//"):
            preamble += 1
        else:
            break
    data_lines = [ln for ln in all_lines[preamble:] if ln.strip()]
    if not data_lines:
        return [], [], {"encoding": enc, "has_bom": has_bom, "mojibake": mojibake_hits, "delimiter": ",", "preamble_lines": preamble, "empty": True}
    sample = "\n".join(data_lines[:15])
    if path.suffix.lower() == ".tsv":
        delim = "\t"
    else:
        counts = {d: sample.count(d) for d in (",", "\t", ";")}
        delim = max(counts, key=counts.get) if max(counts.values()) > 0 else ","
    reader = csv.DictReader(io.StringIO("\n".join(data_lines)), delimiter=delim)
    cols = [str(c or "").strip() for c in (reader.fieldnames or [])]
    rows: List[Dict[str, str]] = []
    for r in reader:
        rows.append({str(k or "").strip(): ("" if v is None else str(v).strip()) for k, v in r.items()})
    return cols, rows, {
        "encoding": enc, "has_bom": has_bom, "mojibake": mojibake_hits,
        "delimiter": delim, "preamble_lines": preamble, "empty": len(rows) == 0,
    }


def read_xlsx_stdlib(path: Path) -> Dict[str, Tuple[List[str], List[Dict[str, str]]]]:
    out: Dict[str, Tuple[List[str], List[Dict[str, str]]]] = {}
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path, "r") as zf:
        shared: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot.findall("m:si", ns):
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


def read_sqlite_readonly(path: Path) -> Dict[str, Tuple[List[str], List[Dict[str, str]]]]:
    """Read-only SQLite table loader returning {table_name: (cols, list_of_row_dicts)}."""
    out: Dict[str, Tuple[List[str], List[Dict[str, str]]]] = {}
    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")
        for (tname,) in cur.fetchall():
            cur.execute(f'PRAGMA table_info("{tname}");')
            cols = [str(r[1]) for r in cur.fetchall()]
            cur.execute(f'SELECT * FROM "{tname}";')
            rows = [{cols[i]: ("" if v is None else str(v).strip()) for i, v in enumerate(rr)} for rr in cur.fetchall()]
            out[tname] = (cols, rows)
    finally:
        conn.close()
    return out


def _detect_inline_unit_variants(cols: List[str], rows: List[Dict[str, str]]) -> Dict[str, List[str]]:
    unit_pat = re.compile(r"^\s*[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*([A-Za-zμµ°℃/%·*^\-¹²³⁻]{1,12})\s*$")
    variants: Dict[str, List[str]] = {}
    for c in cols:
        found: List[str] = []
        seen = set()
        for r in rows:
            v = str(r.get(c, "")).strip()
            if not v or v.lower() in MISSING_TOKENS or v in SENTINELS or LOD_RE.match(v) or AGG_EXPR_RE.match(v):
                continue
            m = unit_pat.match(v)
            if m:
                u = m.group(1).strip()
                if u and u not in seen:
                    seen.add(u)
                    found.append(u)
        if found:
            variants[c] = found[:12]
    return variants


def _profile_table(rel: str, full_path: str, cols: List[str], rows: List[Dict[str, str]], meta: Dict[str, Any]) -> Dict[str, Any]:
    role = "reference" if REF_NAME_RE.search(Path(rel).name) or (len(rows) <= 40 and any(k in " ".join(cols).lower() for k in ("target_unit", "min_val", "max_val", "qc_rule", "definition", "field_name"))) else "data"
    sigs = [tuple(str(r.get(c, "")).strip() for c in cols) for r in rows]
    exact_dups = len(rows) - len(set(sigs))
    header_units: Dict[str, str] = {}
    col_faults: List[Dict[str, Any]] = []
    inline_unit_variants = _detect_inline_unit_variants(cols, rows)
    for c in cols:
        m = UNIT_HDR_RE.match(c)
        if m:
            header_units[c] = m.group(2).strip()
        vals = [str(r.get(c, "")).strip() for r in rows]
        miss = sum(1 for v in vals if v.lower() in MISSING_TOKENS)
        sent = sum(1 for v in vals if v in SENTINELS)
        lod = sum(1 for v in vals if v and LOD_RE.match(v))
        agg = sum(1 for v in vals if v and AGG_EXPR_RE.match(v))
        col_faults.append({
            "column": c, "missing": miss, "sentinels": sent, "below_lod": lod,
            "aggregate_pm": agg, "header_unit": header_units.get(c, ""),
            "inline_units": inline_unit_variants.get(c, []),
        })
    return {
        "name": rel,
        "source_path": full_path,
        "role": role,
        "row_count": len(rows),
        "col_count": len(cols),
        "columns": cols,
        "exact_duplicates": exact_dups,
        "header_units": header_units,
        "inline_unit_variants": inline_unit_variants,
        "column_faults": col_faults,
        "sample_rows": rows[:4] if role == "data" else rows[:50],
        "meta": meta,
    }


def inspect_cleaning_case(input_dir: Path) -> Dict[str, Any]:
    case_obj: Dict[str, Any] = {}
    cp = input_dir / "case.json"
    if cp.is_file():
        try:
            case_obj = json.loads(cp.read_text(encoding="utf-8", errors="replace"))
        except Exception as exc:
            case_obj = {"_parse_error": str(exc)}

    files: List[Dict[str, Any]] = []
    data_tables: List[Dict[str, Any]] = []
    ref_tables: List[Dict[str, Any]] = []
    doc_excerpts: List[Dict[str, str]] = []
    warnings: List[str] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files.append({"rel_path": rel, "path": str(p), "size_bytes": p.stat().st_size, "sha256": sha256_file(p)})
        suf = p.suffix.lower()
        try:
            if suf in (".csv", ".tsv"):
                cols, rows, meta = read_delimited_with_preamble(p)
                t = _profile_table(rel, str(p), cols, rows, {"kind": suf.lstrip("."), **meta})
                (ref_tables if t["role"] == "reference" else data_tables).append(t)
            elif suf == ".xlsx":
                for sh, (cols, rows) in read_xlsx_stdlib(p).items():
                    t = _profile_table(f"{rel}::{sh}", str(p), cols, rows, {"kind": "xlsx", "sheet": sh})
                    (ref_tables if t["role"] == "reference" else data_tables).append(t)
            elif suf in (".db", ".sqlite", ".sqlite3"):
                for tname, (cols, rows) in read_sqlite_readonly(p).items():
                    t = _profile_table(f"{rel}::{tname}", str(p), cols, rows, {"kind": "sqlite", "table": tname})
                    (ref_tables if t["role"] == "reference" else data_tables).append(t)
            elif suf in (".md", ".txt", ".json", ".yaml", ".yml") and rel.lower() != "case.json":
                txt, enc, _ = detect_encoding_and_decode(p.read_bytes())
                doc_excerpts.append({"rel_path": rel, "encoding": enc, "content": txt[:6000]})
        except Exception as exc:
            warnings.append(f"Error reading {rel}: {type(exc).__name__}: {exc}")

    return {
        "case_id": str(case_obj.get("case_id") or ""),
        "input_dir": str(input_dir),
        "output_contract": case_obj.get("output_contract") or {},
        "workorder": case_obj.get("workorder") or case_obj.get("cleaning_workorder") or case_obj.get("rules") or {},
        "files": files,
        "data_tables": data_tables,
        "reference_tables": ref_tables,
        "doc_excerpts": doc_excerpts,
        "warnings": warnings,
    }


def render_digest(prof: Dict[str, Any]) -> str:
    lines = [
        f"# Cleaning Case Digest (`{prof.get('case_id')}`)",
        "",
        f"- Files: `{len(prof['files'])}` | Data Tables: `{len(prof['data_tables'])}` | Reference/Dict Tables: `{len(prof['reference_tables'])}` | Rule Docs: `{len(prof['doc_excerpts'])}`",
        f"- `output_contract`: `{json.dumps(prof.get('output_contract') or {}, ensure_ascii=False)}`",
        "",
    ]
    if prof["workorder"]:
        lines += ["## Explicit Workorder / Rules (`case.json`)", "```json", json.dumps(prof["workorder"], ensure_ascii=False, indent=2)[:4000], "```", ""]
    lines.append("## Data Tables (Fault-Signature Profile)")
    for t in prof["data_tables"]:
        m = t["meta"]
        total_miss = sum(cf["missing"] for cf in t["column_faults"])
        total_sent = sum(cf["sentinels"] for cf in t["column_faults"])
        total_lod = sum(cf["below_lod"] for cf in t["column_faults"])
        total_agg = sum(cf["aggregate_pm"] for cf in t["column_faults"])
        lines += [
            f"### `{t['name']}` ({t['row_count']} rows x {t['col_count']} cols, kind={m.get('kind')}, exact_dups={t['exact_duplicates']}, enc={m.get('encoding')}, bom={m.get('has_bom')}, delim={m.get('delimiter')!r}, preamble={m.get('preamble_lines')}, mojibake={m.get('mojibake')})",
            f"- Fault totals: `missing={total_miss}`, `sentinels={total_sent}`, `below_lod={total_lod}`, `mean±SD_preserved={total_agg}`, `inline_unit_cols={list((t.get('inline_unit_variants') or {}).keys())}`",
            "| Column | Miss | Sent | <LOD | mean±SD | Header Unit | Inline Units |",
            "|---|---:|---:|---:|---:|---|---|",
        ]
        for cf in t["column_faults"]:
            iu = ", ".join(cf.get("inline_units") or [])
            lines.append(f"| {cf['column']} | {cf['missing']} | {cf['sentinels']} | {cf['below_lod']} | {cf['aggregate_pm']} | {cf['header_unit']} | {iu} |")
        lines.append("")
    if prof["reference_tables"]:
        lines.append("## Reference / Dictionary Tables (Full Embedded Preview)")
        for t in prof["reference_tables"]:
            lines.append(f"### `{t['name']}` ({t['row_count']} rows)")
            for r in t["sample_rows"]:
                lines.append(f"- {r}")
            lines.append("")
    if prof["doc_excerpts"]:
        lines.append("## Rule / Workorder Documents")
        for d in prof["doc_excerpts"]:
            lines += [f"### `{d['rel_path']}`", "```", d["content"], "```", ""]
    if prof["warnings"]:
        lines += ["## Warnings", *(f"- {w}" for w in prof["warnings"]), ""]
    return "\n".join(lines) + "\n"


def render_scaffold_script(prof: Dict[str, Any], skill_scripts_dir: str = "/skills/weekly-skill/scripts") -> str:
    """Emit a ready-to-customize reproduce_cleaning.py starter importing cleaning_toolkit."""
    primary = prof["data_tables"][0] if prof["data_tables"] else None
    src_path = primary["source_path"] if primary else "/input/data.csv"
    kind = (primary.get("meta") or {}).get("kind", "csv") if primary else "csv"
    sub_name = (primary.get("meta") or {}).get("sheet") or (primary.get("meta") or {}).get("table") or "" if primary else ""
    cols = primary["columns"] if primary else []
    header_units = (primary.get("header_units") or {}) if primary else {}
    return f'''#!/usr/bin/env python3
"""
Starter scaffold generated by inspect_cleaning_case.py for case_id={prof.get("case_id")!r}.
Customize target_units, qc_bounds, primary_keys, and workorder clauses VERBATIM from cleaning_digest.md
before executing and writing /app/output/applied_rules.json + /app/output/data_quality_report.md.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, {skill_scripts_dir!r})
import cleaning_toolkit as ct

INPUT_FILE = Path({src_path!r})
SOURCE_KIND = {kind!r}
SOURCE_SUBNAME = {sub_name!r}
OUT_DIR = Path("/app/output")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Customize verbatim from data dictionary & workorder:
PRIMARY_KEYS = {cols[:1]!r}
TARGET_UNITS = {header_units!r}
QC_BOUNDS = {{}}  # e.g. {{"strength (MPa)": (0.0, 120.0)}}
SENTINELS = {{"-999", "-9999", "9999", "-999.0", "-9999.0", "9999.0"}}

def load_source():
    if SOURCE_KIND == "xlsx":
        sheets = ct.read_xlsx_stdlib(INPUT_FILE)
        return sheets[SOURCE_SUBNAME] if SOURCE_SUBNAME in sheets else next(iter(sheets.values()))
    if SOURCE_KIND == "sqlite":
        tabs = ct.read_sqlite_readonly(INPUT_FILE)
        return tabs[SOURCE_SUBNAME] if SOURCE_SUBNAME in tabs else next(iter(tabs.values()))
    c, r, _meta = ct.read_delimited_with_preamble(INPUT_FILE)
    return c, r

def main() -> int:
    cols, raw_rows = load_source()
    clean_cols = [ct.fix_mojibake(c) for c in cols]
    norm_rows = [{{clean_cols[i]: r.get(cols[i], "") for i in range(len(cols))}} for r in raw_rows]
    dedup_keys = [ct.fix_mojibake(k) for k in PRIMARY_KEYS if ct.fix_mojibake(k) in clean_cols] or clean_cols[:1]
    kept, dropped = ct.deduplicate_rows(norm_rows, dedup_keys)

    convs, cleaned_rows = [], []
    for r in kept:
        flags, out_r = [], {{}}
        for c in clean_cols:
            if c in TARGET_UNITS or c in QC_BOUNDS:
                res = ct.classify_and_clean_cell(r.get(c, ""), target_unit=TARGET_UNITS.get(c, ""), qc_bounds=QC_BOUNDS.get(c), sentinels=SENTINELS)
                out_r[c] = res["clean"]
                if res["conversion"]:
                    convs.append({{"column": c, **res["conversion"]}})
                if res["flag"] != "OK":
                    flags.append(f"{{c}}:{{res['flag']}}")
            else:
                out_r[c] = ct.fix_mojibake(str(r.get(c, "")))
        out_r["_qc_flags"] = ";".join(flags) if flags else "OK"
        cleaned_rows.append(out_r)

    out_cols = clean_cols + ["_qc_flags"]
    ct.save_clean_csv(OUT_DIR / "cleaned_data.csv", cleaned_rows, out_cols)
    if dropped:
        ct.write_dropped_duplicates_csv(dropped, OUT_DIR / "dropped_duplicates.csv")
    ct.write_strict_json(OUT_DIR / "unit_conversion_map.json", {{"conversions": convs}})
    impact = ct.build_before_after_impact_table(norm_rows, cleaned_rows, list(TARGET_UNITS.keys()))
    log_obj = {{"rows_raw": len(raw_rows), "rows_cleaned": len(cleaned_rows), "unit_conversions": convs, "duplicates_dropped": dropped, "before_after_impact": impact}}
    ct.write_strict_json(OUT_DIR / "cleaning_log.json", log_obj)
    qc = ct.compute_reconciled_qc_summary(OUT_DIR / "cleaned_data.csv", log_obj)
    print(json.dumps(qc, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
'''


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect cleaning case, encodings, dictionaries, SQLite & workorders (v5).")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--out-dir", default="/app/work/clean")
    ap.add_argument("--emit-scaffold", default=None, help="Optional path to emit a starter reproduce_cleaning.py scaffold.")
    ap.add_argument("--skill-scripts-dir", default="/skills/weekly-skill/scripts")
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prof = inspect_cleaning_case(Path(args.input_dir))
    (out_dir / "cleaning_profile.json").write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "cleaning_digest.md").write_text(render_digest(prof), encoding="utf-8")
    if args.emit_scaffold:
        sp = Path(args.emit_scaffold)
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(render_scaffold_script(prof, args.skill_scripts_dir), encoding="utf-8")
    print(f"Inspected cleaning case={prof['case_id']!r}: {len(prof['data_tables'])} data, {len(prof['reference_tables'])} ref -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
