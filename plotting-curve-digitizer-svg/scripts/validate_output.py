#!/usr/bin/env python3
"""
validate_output.py — Validates data.csv, pure-vector figure.svg (zero <image>,
editable <text>, vector primitives), and /app/output/result.json for S05.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List


def validate_output(output_dir: Path, meta_path: Path, case_json_path: Path | None = None) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    meta = json.loads(meta_path.read_text(encoding="utf-8", errors="replace"))
    case_data = json.loads(case_json_path.read_text(encoding="utf-8", errors="replace")) if (case_json_path and case_json_path.is_file()) else {}

    csv_path = output_dir / "data.csv"
    svg_path = output_dir / "figure.svg"
    res_path = output_dir / "result.json"

    row_counts: Dict[str, int] = {}
    if not csv_path.is_file():
        errors.append("Missing data.csv")
    else:
        with csv_path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            reader = list(csv.reader(fh))
        if not reader or reader[0] != ["series", "x", "y"]:
            errors.append(f"Invalid CSV header: expected ['series', 'x', 'y'], got {reader[0] if reader else []}")
        for r_idx, row in enumerate(reader[1:], 2):
            if len(row) != 3:
                errors.append(f"CSV row {r_idx} does not have 3 columns")
                continue
            try:
                xv, yv = float(row[1]), float(row[2])
                if not (math.isfinite(xv) and math.isfinite(yv)):
                    errors.append(f"Non-finite number in CSV row {r_idx}")
            except ValueError:
                errors.append(f"Non-numeric x/y in CSV row {r_idx}: {row}")
            row_counts[row[0]] = row_counts.get(row[0], 0) + 1
        if not row_counts:
            errors.append("data.csv has zero data rows.")

    raw_series = meta.get("series") or meta.get("curves") or meta.get("datasets") or meta.get("bars") or []
    expected_names = []
    if isinstance(raw_series, list):
        expected_names = [str(s.get("name") or s.get("label") or "") for s in raw_series if isinstance(s, dict)]
    elif isinstance(raw_series, dict):
        expected_names = list(raw_series.keys())
    for sname in expected_names:
        if sname and row_counts.get(sname, 0) == 0:
            errors.append(f"Missing recovered CSV rows for expected series: {sname!r}")

    text_count = 0
    geom_count = 0
    if not svg_path.is_file():
        errors.append("Missing figure.svg")
    else:
        try:
            root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
            for elem in root.iter():
                tag = elem.tag.split("}")[-1].lower()
                if tag == "image":
                    errors.append("Forbidden embedded <image> raster found inside figure.svg!")
                elif tag == "text" and (elem.text or "").strip():
                    text_count += 1
                elif tag in ("polyline", "path", "rect", "line") and elem.attrib.get("data-series"):
                    geom_count += 1
            if text_count == 0:
                errors.append("figure.svg has zero editable <text> elements.")
            if geom_count == 0:
                errors.append("figure.svg has zero data vector primitives (data-series).")
        except ET.ParseError as exc:
            errors.append(f"Invalid SVG XML in figure.svg: {exc}")

    if not res_path.is_file():
        errors.append("Missing result.json")
    else:
        try:
            res = json.loads(res_path.read_text(encoding="utf-8", errors="replace"))
            exp_cid = str(case_data.get("case_id") or meta.get("case_id") or "").strip()
            if exp_cid and str(res.get("case_id") or "").strip() != exp_cid:
                errors.append(f"case_id mismatch: expected {exp_cid!r}, got {res.get('case_id')!r}")
            contract = case_data.get("output_contract") or {}
            req_fields = contract.get("required_fields") or contract.get("mandatory_fields") or []
            inner = res.get("result") if isinstance(res.get("result"), dict) else {}
            if isinstance(req_fields, list):
                for f in req_fields:
                    fn = f.get("name") if isinstance(f, dict) else str(f)
                    if fn not in res and fn not in inner:
                        errors.append(f"Missing output_contract field in result.json: {fn}")
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid result.json: {exc}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warnings": warnings,
        "errors": errors,
        "series_row_counts": row_counts,
        "svg_text_count": text_count,
        "svg_data_primitive_count": geom_count,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate S05 digitized outputs.")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--meta", required=True)
    parser.add_argument("--case-json", default=None)
    args = parser.parse_args()

    rep = validate_output(Path(args.output_dir), Path(args.meta), Path(args.case_json) if args.case_json else None)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
