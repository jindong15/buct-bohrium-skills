#!/usr/bin/env python3
"""
inspect_cleaning_case.py — v3 profiler for raw tabular inputs, encodings/BOM/delimiters,
preamble/comment rows, mojibake tokens, coordinate-accurate XLSX sheets, header units,
data-vs-reference table classification, structured parsed_dictionary extraction,
schema-aware output_contract keys, and digest embedding for data-cleaning-qc-pipeline
(challenge-a0e888fa).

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


MOJIBAKE_PATTERNS = ("Âµ", "Î¼", "Â°", "Â±", "Ã—", "Ã", "ï»¿", "âˆ’", "â€“", "â€”", "â‰¤", "â‰¥")
REF_NAME_RE = re.compile(r"(dict|dictionary|rule|workorder|schema|mapping|codebook|unit_rule|qc_rule|meta)", re.I)
REF_HEADER_KEYS = {"column_name", "field_name", "field", "variable", "metric_name", "description", "allowed_min", "allowed_max", "target_unit", "rule"}
UNIT_PAREN_RE = re.compile(r"\(([^()]+)\)")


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


def _extract_header_units(headers: List[str]) -> Dict[str, str]:
    hu: Dict[str, str] = {}
    for h in headers:
        ms = UNIT_PAREN_RE.findall(str(h))
        if ms:
            cand = ms[-1].strip()
            if cand and cand.lower() not in {"optional", "required", "text", "str", "id"}:
                hu[h] = cand
    return hu


def _cjk_char_ratio(text: str) -> float:
    if not text:
        return 0.0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return cjk / max(1, len(text))


def _bad_ctrl_ratio(text: str) -> float:
    if not text:
        return 0.0
    bad = sum(1 for ch in text if ord(ch) < 32 and ch not in ("\n", "\r", "\t")) + text.count("\ufffd")
    return bad / max(1, len(text))


def _decode_bytes(raw: bytes) -> Tuple[str, str, bool]:
    """Decode bytes preferring UTF-8/UTF-16, then scoring CP1252/Latin-1 vs GB18030 accurately."""
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    if has_bom:
        try:
            return raw.decode("utf-8-sig"), "utf-8-sig", True
        except UnicodeDecodeError:
            pass
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16"), "utf-16", False
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8"), "utf-8", False
    except UnicodeDecodeError:
        pass

    cp_text = raw.decode("cp1252", errors="replace")
    cp_sci_symbols = sum(cp_text.count(s) for s in ("±", "µ", "°", "–", "—", "×", "≤", "≥"))
    gb_ok = False
    gb_text = ""
    try:
        gb_text = raw.decode("gb18030")
        gb_ok = True
    except UnicodeDecodeError:
        gb_ok = False

    if gb_ok and _bad_ctrl_ratio(gb_text) <= 0.005:
        gb_cjk = _cjk_char_ratio(gb_text)
        if gb_cjk >= 0.03 and not (cp_sci_symbols >= 1 and gb_cjk < 0.05):
            if "\ufffd" not in gb_text and cp_text.count("Â") == 0:
                return gb_text, "gb18030", False
            if gb_cjk >= 0.08:
                return gb_text, "gb18030", False

    if _bad_ctrl_ratio(cp_text) <= 0.01:
        return cp_text, "cp1252", False
    return raw.decode("latin-1", errors="replace"), "latin-1", False


def _detect_delimiter(lines: List[str], ext: str) -> str:
    if ext == ".tsv":
        return "\t"
    sample = [ln for ln in lines[:25] if ln.strip() and not ln.lstrip().startswith("#")]
    if not sample:
        return ","
    try:
        dialect = csv.Sniffer().sniff("\n".join(sample), delimiters=",;\t|")
        return dialect.delimiter
    except Exception:
        counts = {d: sum(ln.count(d) for ln in sample[:8]) for d in (",", ";", "\t", "|")}
        best = max(counts.items(), key=lambda kv: kv[1])
        return best[0] if best[1] > 0 else ","


def _excel_col_index(cell_ref: str) -> Optional[int]:
    m = re.match(r"^([A-Za-z]+)", cell_ref.strip())
    if not m:
        return None
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def read_xlsx_sheet(path: Path, sheet_name: Optional[str] = None) -> Tuple[List[str], List[List[str]], List[str]]:
    """Coordinate-accurate pure-stdlib XLSX sheet reader (never shifts columns on skipped blanks)."""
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
            return [], [], []
        chosen_idx = 0
        if sheet_name and sheet_name in sheet_names:
            chosen_idx = sheet_names.index(sheet_name)
        sf = sheet_files[min(chosen_idx, len(sheet_files) - 1)]
        root = ET.fromstring(zf.read(sf))
        raw_rows: List[List[str]] = []
        max_col = 0
        for r_el in root.findall(f".//{ns}row"):
            row_map: Dict[int, str] = {}
            next_col = 0
            for c_el in r_el.findall(f"{ns}c"):
                cref = c_el.attrib.get("r", "")
                cidx = _excel_col_index(cref)
                if cidx is None:
                    cidx = next_col
                next_col = cidx + 1
                t = c_el.attrib.get("t", "")
                if t == "inlineStr":
                    el = c_el.find(f"{ns}is")
                    val = "".join(el.itertext()) if el is not None else ""
                else:
                    v_el = c_el.find(f"{ns}v")
                    raw_v = v_el.text if (v_el is not None and v_el.text is not None) else ""
                    if t == "s" and raw_v.isdigit() and int(raw_v) < len(shared):
                        val = shared[int(raw_v)]
                    elif t == "b":
                        val = "TRUE" if raw_v == "1" else "FALSE"
                    else:
                        val = raw_v
                row_map[cidx] = val
                if cidx + 1 > max_col:
                    max_col = cidx + 1
            if any(str(v).strip() for v in row_map.values()):
                row_list = [row_map.get(i, "") for i in range(max_col)]
                raw_rows.append(row_list)

        raw_rows = [r + [""] * max(0, max_col - len(r)) for r in raw_rows]
        preamble: List[str] = []
        hdr_pos = 0
        while hdr_pos < len(raw_rows) and len([x for x in raw_rows[hdr_pos] if x.strip()]) <= 1 and len(raw_rows) > hdr_pos + 1:
            preamble.append(" ".join(x.strip() for x in raw_rows[hdr_pos] if x.strip()))
            hdr_pos += 1
        if hdr_pos >= len(raw_rows):
            return [], [], preamble
        headers = raw_rows[hdr_pos]
        while headers and not str(headers[-1]).strip():
            headers.pop()
        width = len(headers)
        data_rows = [r[:width] + [""] * max(0, width - len(r)) for r in raw_rows[hdr_pos + 1 :]]
        return headers, data_rows, preamble


def _read_xlsx_preview(path: Path) -> Dict[str, Any]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    sheet_names: List[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "xl/workbook.xml" in zf.namelist():
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_names = [s.attrib.get("name", "") for s in wb.findall(f".//{ns}sheet")]
        if not sheet_names:
            sheet_files = sorted(n for n in zf.namelist() if re.match(r"^xl/worksheets/sheet\d+\.xml$", n))
            sheet_names = [f"Sheet{i+1}" for i in range(len(sheet_files))]
    sheets: Dict[str, Dict[str, Any]] = {}
    for sn in sheet_names:
        headers, data_rows, preamble = read_xlsx_sheet(path, sn)
        sheets[sn] = {
            "row_count": len(data_rows),
            "headers": headers,
            "header_units": _extract_header_units(headers),
            "preamble_lines": preamble,
            "sample_rows": data_rows[:5],
        }
    return sheets


def _classify_table_role(rel_path: str, headers: List[str]) -> str:
    low_name = Path(rel_path).name.lower()
    if REF_NAME_RE.search(low_name):
        return "reference"
    norm_hdrs = {re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in headers if h.strip()}
    if len(norm_hdrs & REF_HEADER_KEYS) >= 2:
        return "reference"
    return "data"


def _profile_delimited(path: Path) -> Dict[str, Any]:
    raw = path.read_bytes()
    text, enc, has_bom = _decode_bytes(raw)
    all_lines = text.splitlines()

    preamble_lines: List[str] = []
    data_start_idx = 0
    while data_start_idx < len(all_lines):
        ln = all_lines[data_start_idx]
        if not ln.strip():
            data_start_idx += 1
            continue
        if ln.lstrip().startswith("#"):
            preamble_lines.append(ln.strip())
            data_start_idx += 1
            continue
        break

    delim = _detect_delimiter(all_lines[data_start_idx:], path.suffix.lower())
    while data_start_idx + 1 < len(all_lines):
        cur_ln = all_lines[data_start_idx]
        nxt_ln = all_lines[data_start_idx + 1]
        if cur_ln.count(delim) == 0 and nxt_ln.count(delim) >= 1:
            preamble_lines.append(cur_ln.strip())
            data_start_idx += 1
        else:
            break

    sliced_text = "\n".join(all_lines[data_start_idx:])
    mojibake_hits = [p for p in MOJIBAKE_PATTERNS if p in text]
    reader = csv.reader(io.StringIO(sliced_text), delimiter=delim)
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    headers = rows[0] if rows else []
    data_rows = rows[1:] if len(rows) > 1 else []
    ragged_rows = [i + data_start_idx + 2 for i, r in enumerate(data_rows) if len(r) != len(headers)]
    return {
        "encoding": enc,
        "has_utf8_bom": has_bom,
        "delimiter": delim,
        "header_row_index": data_start_idx,
        "preamble_lines": preamble_lines,
        "mojibake_markers": mojibake_hits,
        "headers": headers,
        "header_units": _extract_header_units(headers),
        "row_count": len(data_rows),
        "ragged_row_numbers": ragged_rows[:25],
        "sample_rows": data_rows[:5],
    }


def _find_hdr(headers: List[str], patterns: Tuple[str, ...]) -> Optional[int]:
    norm = [re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in headers]
    for pat in patterns:
        for i, nh in enumerate(norm):
            if nh == pat or re.search(pat, nh):
                return i
    return None


def _parse_float_opt(s: str) -> Optional[float]:
    t = s.strip()
    if not t:
        return None
    try:
        v = float(t)
        return v
    except ValueError:
        return None


def _parse_reference_table_rows(tf: Dict[str, Any]) -> Tuple[List[str], List[List[str]]]:
    p = Path(tf["path"])
    if tf.get("format") == "xlsx":
        sheets = tf.get("sheets") or {}
        if not sheets:
            return [], []
        first_sn = next(iter(sheets.keys()))
        hdrs, rows, _ = read_xlsx_sheet(p, first_sn)
        return hdrs, rows[:200]
    raw = p.read_bytes()
    enc = tf.get("encoding", "utf-8-sig")
    text = raw.decode(enc, errors="replace")
    all_lines = text.splitlines()
    start_idx = int(tf.get("header_row_index") or 0)
    delim = tf.get("delimiter", ",")
    parsed = [r for r in csv.reader(io.StringIO("\n".join(all_lines[start_idx:])), delimiter=delim) if any(c.strip() for c in r)]
    if not parsed:
        return [], []
    return parsed[0], parsed[1:201]


def _build_parsed_dictionary(tabular_files: List[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    parsed_dict: Dict[str, Dict[str, Any]] = {}
    ref_previews: List[Dict[str, Any]] = []
    for tf in tabular_files:
        if tf.get("role") != "reference":
            continue
        try:
            hdrs, rows = _parse_reference_table_rows(tf)
        except Exception:
            continue
        if not hdrs:
            continue
        ref_previews.append({"file": tf["file"], "headers": hdrs, "rows": rows[:30]})
        name_i = _find_hdr(hdrs, (r"^column_name$", r"^field_name$", r"^metric_name$", r"^field$", r"^variable$", r"^metric$", r"^name$"))
        if name_i is None:
            continue
        unit_i = _find_hdr(hdrs, (r"^target_unit$", r"^canonical_unit$", r"^unit$", r"unit"))
        min_i = _find_hdr(hdrs, (r"^allowed_min$", r"^min_value$", r"^min$", r"^lower$"))
        max_i = _find_hdr(hdrs, (r"^allowed_max$", r"^max_value$", r"^max$", r"^upper$"))
        pk_i = _find_hdr(hdrs, (r"^primary_key$", r"^is_key$", r"^is_primary_key$", r"^key$"))
        desc_i = _find_hdr(hdrs, (r"^description$", r"^notes?$", r"^meaning$"))
        sent_i = _find_hdr(hdrs, (r"sentinel", r"missing_code"))

        for r in rows:
            if name_i >= len(r):
                continue
            cname = r[name_i].strip()
            if not cname:
                continue
            entry: Dict[str, Any] = {}
            if unit_i is not None and unit_i < len(r) and r[unit_i].strip():
                uval = r[unit_i].strip()
                if uval.lower() not in {"unitless", "none", "n/a", "na", "-"}:
                    entry["unit"] = uval
            if min_i is not None and min_i < len(r):
                mv = _parse_float_opt(r[min_i])
                if mv is not None:
                    entry["min"] = mv
            if max_i is not None and max_i < len(r):
                xv = _parse_float_opt(r[max_i])
                if xv is not None:
                    entry["max"] = xv
            if desc_i is not None and desc_i < len(r) and r[desc_i].strip():
                entry["description"] = r[desc_i].strip()
            if pk_i is not None and pk_i < len(r):
                pv = r[pk_i].strip().lower()
                if pv in {"true", "yes", "1", "y", "pk", "primary_key"}:
                    entry["is_primary_key"] = True
            if sent_i is not None and sent_i < len(r) and r[sent_i].strip():
                svs = [x.strip() for x in re.split(r"[;,|]", r[sent_i]) if x.strip()]
                if svs:
                    entry["sentinel_values"] = svs
            if entry:
                parsed_dict[cname] = {**parsed_dict.get(cname, {}), **entry}
    return parsed_dict, ref_previews


def _extract_required_outputs(case_data: Dict[str, Any], task_md: str) -> List[str]:
    blob = f"{task_md}\n{json.dumps(case_data, ensure_ascii=False)}"
    out: List[str] = []
    for m in re.finditer(r"(/app/output/[A-Za-z0-9_.\-/]+)", blob):
        p = m.group(1).rstrip(".,;)`\"'")
        if p not in out:
            out.append(p)
    return out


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
            try:
                prof = _profile_delimited(p)
                prof["file"] = rel
                prof["path"] = str(p.resolve())
                prof["sha256"] = raw_checksums[rel]
                prof["format"] = ext.lstrip(".")
                prof["role"] = _classify_table_role(rel, prof["headers"])
                tabular_files.append(prof)
                if prof["row_count"] == 0:
                    warnings.append(f"Tabular file {rel} has 0 data rows.")
            except Exception as exc:
                warnings.append(f"Failed to inspect delimited file {rel}: {exc}")
        elif ext == ".xlsx":
            try:
                sheets = _read_xlsx_preview(p)
                first_headers = next((v["headers"] for v in sheets.values()), [])
                first_units = next((v["header_units"] for v in sheets.values()), {})
                role = _classify_table_role(rel, first_headers)
                tabular_files.append({
                    "file": rel,
                    "path": str(p.resolve()),
                    "sha256": raw_checksums[rel],
                    "format": "xlsx",
                    "role": role,
                    "header_units": first_units,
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
                "excerpt": p.read_text(encoding="utf-8", errors="replace")[:16000],
            })

    data_tables = [t["file"] for t in tabular_files if t.get("role") == "data"]
    ref_tables = [t["file"] for t in tabular_files if t.get("role") == "reference"]
    parsed_dictionary, ref_previews = _build_parsed_dictionary(tabular_files)

    profile = {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "input_dir": str(input_dir.resolve()),
        "output_contract_keys": _extract_contract_keys(case_data),
        "output_contract_schema": _extract_contract_schema(case_data),
        "required_output_files": _extract_required_outputs(case_data, task_md),
        "raw_checksums": raw_checksums,
        "data_tables": data_tables,
        "reference_tables": ref_tables,
        "parsed_dictionary": parsed_dictionary,
        "tabular_files": tabular_files,
        "rule_docs": rule_docs,
        "case_metadata": {
            k: v for k, v in case_data.items()
            if k in {
                "case_id", "title", "description", "primary_keys", "key_columns",
                "id_columns", "dedup_keys", "unique_key", "unique_keys",
                "dictionary", "data_dictionary", "unit_rules", "qc_rules",
                "workorder", "cleaning_workorder", "sentinel_values", "keep_policy",
                "metric_column", "per_metric_rules", "date_columns", "input_file", "input_files",
            }
        },
        "task_md_excerpt": task_md[:5000],
        "warnings": warnings,
    }
    (out_dir / "cleaning_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    digest_lines = [
        f"# Data Cleaning & QC Case Profile (`case_id={profile['case_id']}`)",
        f"- Required `output_contract` keys: `{profile['output_contract_keys']}`",
        f"- Required output files: `{profile['required_output_files']}`",
        f"- Data tables: `{data_tables}` | Reference tables: `{ref_tables}`",
        f"- Auto-parsed dictionary entries: `{len(parsed_dictionary)}`",
        f"- Raw files hashed: `{len(raw_checksums)}`",
        "\n## Tabular Files",
    ]
    for tf in tabular_files:
        if tf.get("format") == "xlsx":
            digest_lines.append(f"- `{tf['file']}` (xlsx, role=`{tf['role']}`): sheets={list(tf['sheets'].keys())}, header_units={tf.get('header_units', {})}")
        else:
            digest_lines.append(
                f"- `{tf['file']}` (role=`{tf['role']}`): enc=`{tf['encoding']}`, bom=`{tf['has_utf8_bom']}`, "
                f"delim=`{tf['delimiter']}`, preamble={len(tf.get('preamble_lines') or [])}, "
                f"rows=`{tf['row_count']}`, mojibake=`{tf['mojibake_markers']}`, headers={tf['headers'][:12]}, header_units={tf.get('header_units', {})}"
            )
    if ref_previews:
        digest_lines.append("\n## Reference Tables (Embedded up to 30 rows)")
        for rp in ref_previews:
            digest_lines.append(f"\n### `{rp['file']}`")
            hdrs = rp["headers"]
            digest_lines.append("| " + " | ".join(hdrs) + " |")
            digest_lines.append("|" + "|".join(["---"] * len(hdrs)) + "|")
            for row in rp["rows"]:
                padded = [str(row[i] if i < len(row) else "").replace("|", "\\|") for i in range(len(hdrs))]
                digest_lines.append("| " + " | ".join(padded) + " |")
    digest_lines.append("\n## Dictionary / Rule / Workorder Docs")
    for rd in rule_docs:
        digest_lines.append(f"### `{rd['file']}` ({rd['kind']})")
        if rd.get("kind") == "json" and "data" in rd:
            digest_lines.append("```json\n" + json.dumps(rd["data"], ensure_ascii=False, indent=2)[:2500] + "\n```")
        elif rd.get("excerpt"):
            digest_lines.append("```\n" + rd["excerpt"][:2500] + "\n```")
    if warnings:
        digest_lines.append("\n## Warnings")
        for w in warnings:
            digest_lines.append(f"- {w}")
    (out_dir / "cleaning_digest.md").write_text("\n".join(digest_lines) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect scientific cleaning case, encoding, dictionary & workorder (v3).")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/clean")
    args = parser.parse_args()
    prof = inspect_case(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps({
        "case_id": prof["case_id"],
        "data_tables": prof["data_tables"],
        "reference_tables": prof["reference_tables"],
        "parsed_dictionary_count": len(prof["parsed_dictionary"]),
        "rule_docs": len(prof["rule_docs"]),
        "warnings": prof["warnings"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
