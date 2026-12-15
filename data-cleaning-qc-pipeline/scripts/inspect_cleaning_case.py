#!/usr/bin/env python3
"""
inspect_cleaning_case.py — Profiles raw tabular inputs, encodings/BOM/delimiters,
mojibake unit tokens, data dictionaries, per-metric QC rules, and explicit cleaning
workorders for data-cleaning-qc-pipeline (challenge-a0e888fa).

Pure Python 3.8+ stdlib. Never mutates input files; records SHA-256 checksums.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


MOJIBAKE_PATTERNS = ("Âµ", "Î¼", "Â°", "Ã", "ï»¿", "â€“", "â€”")
CANDIDATE_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1")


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


def _decode_bytes(raw: bytes) -> Tuple[str, str, bool]:
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    for enc in CANDIDATE_ENCODINGS:
        try:
            text = raw.decode(enc)
            return text, enc, has_bom
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1-fallback", has_bom


def _detect_delimiter(sample_text: str, ext: str) -> str:
    if ext == ".tsv":
        return "\t"
    lines = [ln for ln in sample_text.splitlines()[:20] if ln.strip()]
    if not lines:
        return ","
    try:
        dialect = csv.Sniffer().sniff("\n".join(lines), delimiters=",;\t|")
        return dialect.delimiter
    except Exception:
        counts = {d: sum(ln.count(d) for ln in lines[:5]) for d in (",", ";", "\t", "|")}
        best = max(counts.items(), key=lambda kv: kv[1])
        return best[0] if best[1] > 0 else ","


def _read_xlsx_preview(path: Path) -> Dict[str, Any]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    sheets: Dict[str, Dict[str, Any]] = {}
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
        for idx, sf in enumerate(sheet_files):
            sname = sheet_names[idx] if idx < len(sheet_names) and sheet_names[idx] else f"Sheet{idx + 1}"
            root = ET.fromstring(zf.read(sf))
            rows: List[List[str]] = []
            for r in root.findall(f".//{ns}row"):
                vals: List[str] = []
                for c in r.findall(f"{ns}c"):
                    t = c.attrib.get("t", "")
                    if t == "inlineStr":
                        el = c.find(f"{ns}is")
                        vals.append("".join(el.itertext()) if el is not None else "")
                    else:
                        v = c.find(f"{ns}v")
                        raw = v.text if (v is not None and v.text is not None) else ""
                        if t == "s" and raw.isdigit() and int(raw) < len(shared):
                            vals.append(shared[int(raw)])
                        else:
                            vals.append(raw)
                if any(x.strip() for x in vals):
                    rows.append(vals)
            headers = rows[0] if rows else []
            sheets[sname] = {"row_count": max(0, len(rows) - 1), "headers": headers, "sample_rows": rows[1:6]}
    return sheets


def _profile_delimited(path: Path) -> Dict[str, Any]:
    raw = path.read_bytes()
    text, enc, has_bom = _decode_bytes(raw)
    delim = _detect_delimiter(text, path.suffix.lower())
    mojibake_hits = [p for p in MOJIBAKE_PATTERNS if p in text]
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    headers = rows[0] if rows else []
    data_rows = rows[1:] if len(rows) > 1 else []
    ragged_rows = [i + 2 for i, r in enumerate(data_rows) if len(r) != len(headers)]
    return {
        "encoding": enc,
        "has_utf8_bom": has_bom,
        "delimiter": delim,
        "mojibake_markers": mojibake_hits,
        "headers": headers,
        "row_count": len(data_rows),
        "ragged_row_numbers": ragged_rows[:25],
        "sample_rows": data_rows[:5],
    }


def inspect_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    raw_checksums: Dict[str, str] = {}
    tabular_files: List[Dict[str, Any]] = []
    rule_docs: List[Dict[str, Any]] = []
    warnings: List[str] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(input_dir))
        raw_checksums[rel] = _sha256(p)
        if p.name in {"case.json", "input.json", "task.md"}:
            continue
        ext = p.suffix.lower()
        if ext in {".csv", ".tsv"}:
            prof = _profile_delimited(p)
            prof["file"] = rel
            prof["path"] = str(p.resolve())
            prof["sha256"] = raw_checksums[rel]
            tabular_files.append(prof)
            if prof["row_count"] == 0:
                warnings.append(f"Tabular file {rel} has 0 data rows.")
        elif ext == ".xlsx":
            try:
                sheets = _read_xlsx_preview(p)
                tabular_files.append({
                    "file": rel,
                    "path": str(p.resolve()),
                    "sha256": raw_checksums[rel],
                    "format": "xlsx",
                    "sheets": sheets,
                })
            except Exception as exc:
                warnings.append(f"Failed to inspect XLSX {rel}: {exc}")
        elif ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                rule_docs.append({"file": rel, "path": str(p.resolve()), "kind": "json", "data": obj})
            except Exception as exc:
                warnings.append(f"Failed to parse JSON {rel}: {exc}")
        elif ext in {".md", ".txt", ".yaml", ".yml"}:
            rule_docs.append({
                "file": rel,
                "path": str(p.resolve()),
                "kind": ext.lstrip("."),
                "excerpt": p.read_text(encoding="utf-8", errors="replace")[:12000],
            })

    profile = {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "output_contract_keys": _extract_contract_keys(case_data),
        "raw_checksums": raw_checksums,
        "tabular_files": tabular_files,
        "rule_docs": rule_docs,
        "case_metadata": {
            k: v for k, v in case_data.items()
            if k in {
                "case_id", "title", "description", "primary_keys", "key_columns",
                "dictionary", "data_dictionary", "unit_rules", "qc_rules",
                "workorder", "cleaning_workorder", "sentinel_values", "keep_policy",
            }
        },
        "task_md_excerpt": task_md[:4000],
        "warnings": warnings,
    }
    (out_dir / "cleaning_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    digest_lines = [
        f"# Data Cleaning & QC Case Profile (`case_id={profile['case_id']}`)",
        f"- Required `output_contract` keys: `{profile['output_contract_keys']}`",
        f"- Raw files hashed: `{len(raw_checksums)}`",
        "\n## Tabular Files",
    ]
    for tf in tabular_files:
        if tf.get("format") == "xlsx":
            digest_lines.append(f"- `{tf['file']}` (xlsx): sheets={list(tf['sheets'].keys())}")
        else:
            digest_lines.append(
                f"- `{tf['file']}`: enc=`{tf['encoding']}`, bom=`{tf['has_utf8_bom']}`, "
                f"delim=`{tf['delimiter']}`, rows=`{tf['row_count']}`, mojibake=`{tf['mojibake_markers']}`, "
                f"headers={tf['headers'][:10]}"
            )
    digest_lines.append("\n## Dictionary / Rule / Workorder Files")
    for rd in rule_docs:
        digest_lines.append(f"- `{rd['file']}` ({rd['kind']})")
    if warnings:
        digest_lines.append("\n## Warnings")
        for w in warnings:
            digest_lines.append(f"- {w}")
    (out_dir / "cleaning_digest.md").write_text("\n".join(digest_lines) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect scientific cleaning case, encoding, dictionary & workorder.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/clean")
    args = parser.parse_args()
    prof = inspect_case(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps({
        "case_id": prof["case_id"],
        "tabular_files": len(prof["tabular_files"]),
        "rule_docs": len(prof["rule_docs"]),
        "warnings": prof["warnings"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
