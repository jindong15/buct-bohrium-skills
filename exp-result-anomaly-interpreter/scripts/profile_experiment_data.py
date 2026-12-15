#!/usr/bin/env python3
"""
profile_experiment_data.py — Universal pure-stdlib (+ optional openpyxl/pymupdf/pypdf)
profiler for heterogeneous scientific inputs in exp-result-anomaly-interpreter
(challenge-8354c69a, v2):
  - Multi-sheet .xlsx workbooks (sharedStrings + inlineStr fallback, full rows up to 1000/sheet)
  - Multi-file raw trace directories (100+ .csv/.tsv/.txt whitespace/tab/comma numerical traces)
  - Structured CSV/TSV tables (full rows preserved up to 2000 for exact grouped & outlier stats)
  - MATLAB .m scripts (extracting thresholds, constants, formulas & comments)
  - Computational split/estimator JSON/CSV tables & .pdf papers (pymupdf -> pypdf -> pdftotext)
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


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


def _read_pdf_text(path: Path) -> str:
    if importlib.util.find_spec("fitz") is not None:
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(path))
            return "\n".join(pg.get_text("text") for pg in doc)
        except Exception:
            pass
    for mod in ("pypdf", "PyPDF2"):
        if importlib.util.find_spec(mod) is not None:
            try:
                m = __import__(mod)
                reader = m.PdfReader(str(path))
                return "\n".join((pg.extract_text() or "") for pg in reader.pages)
            except Exception:
                pass
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, timeout=60)
        if proc.returncode == 0:
            return proc.stdout
    return ""


def _read_xlsx_stdlib(path: Path, max_rows_per_sheet: int = 1000) -> Dict[str, List[List[str]]]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    sheets: Dict[str, List[List[str]]] = {}
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sr.findall(f"{ns}si"):
                shared.append("".join(si.itertext()))
        sheet_names: List[str] = []
        if "xl/workbook.xml" in names:
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_names = [s.attrib.get("name", f"Sheet{i+1}") for i, s in enumerate(wb.findall(f".//{ns}sheet"))]
        sheet_files = sorted(
            (n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        for idx, sf in enumerate(sheet_files):
            sname = sheet_names[idx] if idx < len(sheet_names) else sf
            root = ET.fromstring(zf.read(sf))
            rows: List[List[str]] = []
            for r in root.findall(f".//{ns}row")[:max_rows_per_sheet]:
                vals: List[str] = []
                for c in r.findall(f"{ns}c"):
                    t = c.attrib.get("t", "")
                    if t == "inlineStr":
                        is_el = c.find(f"{ns}is")
                        vals.append("".join(is_el.itertext()) if is_el is not None else "")
                    else:
                        v = c.find(f"{ns}v")
                        raw = v.text if (v is not None and v.text is not None) else ""
                        if t == "s" and raw.isdigit() and int(raw) < len(shared):
                            vals.append(shared[int(raw)])
                        else:
                            vals.append(raw)
                if any(x.strip() for x in vals):
                    rows.append(vals)
            sheets[sname] = rows
    return sheets


def _try_float(s: str) -> Optional[float]:
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _parse_delimited_rows(raw_lines: List[str]) -> List[List[str]]:
    non_empty = [ln for ln in raw_lines if ln.strip()]
    if not non_empty:
        return []
    first = non_empty[0]
    if "\t" in first and "," not in first:
        return list(csv.reader(non_empty, delimiter="\t"))
    if "," in first:
        return list(csv.reader(non_empty, delimiter=","))
    if ";" in first:
        return list(csv.reader(non_empty, delimiter=";"))
    # Whitespace-delimited numeric trace (.txt)
    return [re.split(r"\s+", ln.strip()) for ln in non_empty]


def _profile_delimited_file(path: Path, rel: str, is_txt: bool = False) -> Optional[Dict[str, Any]]:
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not raw_lines:
        return None if is_txt else {"file": rel, "kind": "empty"}
    rows = _parse_delimited_rows(raw_lines)
    if not rows:
        return None if is_txt else {"file": rel, "kind": "empty"}

    # For .txt files, only treat as numeric trace/table if >= 60% of first 20 rows are predominantly numeric
    if is_txt:
        probe = rows[:20]
        num_rows = sum(1 for r in probe if len(r) >= 2 and sum(1 for c in r if _try_float(c.strip()) is not None) >= max(2, int(len(r) * 0.6)))
        if len(probe) < 5 or num_rows < len(probe) * 0.6:
            return None

    header = rows[0]
    first_is_num = len(header) >= 1 and all(_try_float(c.strip()) is not None for c in header if c.strip())
    data_rows = rows if first_is_num else rows[1:]
    col_names = [f"col_{i}" for i in range(len(header))] if first_is_num else header

    num_cols: Dict[int, List[float]] = {i: [] for i in range(len(col_names))}
    missing_cnt = 0
    for r in data_rows:
        for i in range(min(len(col_names), len(r))):
            fv = _try_float(r[i].strip())
            if fv is not None:
                num_cols[i].append(fv)
            elif r[i].strip().lower() in {"", "na", "nan", "null", "none"}:
                missing_cnt += 1

    numeric_col_count = sum(1 for vals in num_cols.values() if len(vals) >= max(3, len(data_rows) * 0.6))
    is_trace = len(data_rows) >= 5 and numeric_col_count >= min(2, len(col_names)) and (first_is_num or is_txt or len(col_names) <= 4)
    if is_trace and not first_is_num and any(k in " ".join(col_names).lower() for k in ("estimator", "split", "fold", "group", "sample", "model")):
        is_trace = False

    summary: Dict[str, Any] = {
        "file": rel,
        "kind": "raw_trace" if is_trace else "table",
        "headers": col_names,
        "n_rows": len(data_rows),
        "missing_cells": missing_cnt,
        "numeric_summary": {},
        "sample_rows": rows[:2000] if not is_trace else [],
    }
    for i, cname in enumerate(col_names):
        vals = num_cols[i]
        if vals:
            mn, mx = min(vals), max(vals)
            mean = sum(vals) / len(vals)
            flatline_runs = sum(1 for a, b in zip(vals, vals[1:]) if abs(a - b) < 1e-12)
            summary["numeric_summary"][cname] = {
                "count": len(vals),
                "min": round(mn, 6),
                "max": round(mx, 6),
                "mean": round(mean, 6),
                "near_constant_steps": flatline_runs,
            }
    return summary


def _parse_matlab_script(path: Path, rel: str) -> Dict[str, Any]:
    txt = path.read_text(encoding="utf-8", errors="replace")
    consts = re.findall(r"^\s*([A-Za-z_]\w*)\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*;?", txt, re.M)
    comments = [ln.strip() for ln in txt.splitlines() if ln.strip().startswith("%")][:25]
    return {
        "file": rel,
        "numeric_constants": [{"name": k, "value": float(v)} for k, v in consts[:50]],
        "comments": comments,
        "excerpt": txt[:5000],
    }


def profile_inputs(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    workbooks: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    raw_traces: List[Dict[str, Any]] = []
    matlab_scripts: List[Dict[str, Any]] = []
    json_records: List[Dict[str, Any]] = []
    text_notes: List[Dict[str, Any]] = []
    ambiguities: List[str] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in {"case.json", "input.json", "task.md"}:
            continue
        rel = str(p.relative_to(input_dir))
        ext = p.suffix.lower()
        if ext == ".xlsx":
            try:
                sheets = _read_xlsx_stdlib(p)
                workbooks.append({"file": rel, "sheet_count": len(sheets), "sheets": sheets})
            except Exception as exc:
                ambiguities.append(f"Failed to parse workbook {rel}: {exc}")
        elif ext in {".csv", ".tsv"}:
            prof = _profile_delimited_file(p, rel, is_txt=False)
            if prof and prof["kind"] == "raw_trace":
                raw_traces.append(prof)
            elif prof:
                tables.append(prof)
        elif ext == ".txt":
            prof = _profile_delimited_file(p, rel, is_txt=True)
            if prof and prof["kind"] == "raw_trace":
                raw_traces.append(prof)
            elif prof:
                tables.append(prof)
            else:
                text_notes.append({"file": rel, "text": p.read_text(encoding="utf-8", errors="replace")[:8000]})
        elif ext == ".m":
            matlab_scripts.append(_parse_matlab_script(p, rel))
        elif ext == ".json":
            try:
                jobj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                json_records.append({"file": rel, "data": jobj})
            except Exception as exc:
                ambiguities.append(f"Invalid JSON {rel}: {exc}")
        elif ext == ".md":
            text_notes.append({"file": rel, "text": p.read_text(encoding="utf-8", errors="replace")[:8000]})
        elif ext == ".pdf":
            txt = _read_pdf_text(p)
            if txt.strip():
                text_notes.append({"file": rel, "char_count": len(txt), "text": txt[:20000]})
            else:
                ambiguities.append(f"PDF {rel} could not be parsed (no pymupdf/pypdf/pdftotext available).")

    inv = {
        "case_id": case_data.get("case_id") or "",
        "output_contract": case_data.get("output_contract") or {},
        "contract_keys": _extract_contract_keys(case_data),
        "workbooks": workbooks,
        "tables": tables,
        "raw_traces": raw_traces,
        "matlab_scripts": matlab_scripts,
        "json_records": json_records,
        "text_notes": text_notes,
        "source_ambiguities": ambiguities,
        "task_md_excerpt": task_md[:3000],
    }
    (out_dir / "data_inventory.json").write_text(json.dumps(inv, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    digest = [
        f"# Experimental Data Inventory Digest (`{inv['case_id']}`)",
        f"- Workbooks (.xlsx): {[(w['file'], w['sheet_count'], list(w['sheets'].keys())) for w in workbooks]}",
        f"- Tables (.csv/.tsv/.txt): {[(t['file'], t['n_rows']) for t in tables]}",
        f"- Raw numeric traces count: {len(raw_traces)}",
        f"- MATLAB scripts: {[m['file'] for m in matlab_scripts]} | JSON datasets: {[j['file'] for j in json_records]}",
        f"- Text/PDF notes: {[n['file'] for n in text_notes]}",
        f"- Contract Keys: {inv['contract_keys']}",
        f"- Initial Ambiguities: {ambiguities}",
    ]
    (out_dir / "data_digest.md").write_text("\n".join(digest) + "\n", encoding="utf-8")
    return inv


def main() -> int:
    parser = argparse.ArgumentParser(description="Profile heterogeneous experiment data files.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/exp")
    args = parser.parse_args()
    inv = profile_inputs(Path(args.input_dir), Path(args.out_dir))
    print(
        f"Profiled case_id={inv['case_id']!r}: workbooks={len(inv['workbooks'])} "
        f"tables={len(inv['tables'])} traces={len(inv['raw_traces'])} matlab={len(inv['matlab_scripts'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
