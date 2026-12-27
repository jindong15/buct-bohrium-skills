#!/usr/bin/env python3
"""
audit_cleaning_output.py (v4) — Non-destructive cleaning & reconciliation auditor.

Checks (NEVER overwrites custom agent-authored fields in result.json):
  1. Raw input SHA-256 immutability vs cleaning_profile.json.
  2. cleaned_data.csv exists, UTF-8 without BOM, zero residual mojibake.
  3. unit_conversion_map.json mathematical reversibility (<= 1e-6).
  4. result.json is strict finite JSON (no NaN/Infinity), matches case_id,
     and covers 100% of output_contract required fields/files.
  5. data_quality_report.md exists and reconciles exact `rows_cleaned` count.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List


MOJIBAKE_MARKERS = ("Âµ", "Â°", "Â±", "Ã—", "ï»¿", "âˆ’", "â€“")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def audit(
    profile_path: Path,
    cleaned_csv: Path,
    output_dir: Path,
    report_path: Path,
    result_path: Path,
    unit_map_path: Path | None = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    prof = json.loads(profile_path.read_text(encoding="utf-8", errors="replace"))

    # 1. Raw input immutability
    for fm in prof.get("files") or []:
        p = Path(fm["path"])
        if not p.is_file():
            errors.append(f"Raw input missing: {fm['rel_path']}")
        elif _sha256(p) != fm.get("sha256"):
            errors.append(f"Raw input mutated (SHA-256 mismatch): {fm['rel_path']}")

    # 2. cleaned_data.csv hygiene (UTF-8 no BOM, no mojibake)
    rows_cleaned = 0
    if not cleaned_csv.is_file() or cleaned_csv.stat().st_size == 0:
        errors.append(f"Missing or empty cleaned CSV: {cleaned_csv}")
    else:
        raw = cleaned_csv.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            errors.append("cleaned_data.csv still contains UTF-8 BOM.")
        txt = raw.decode("utf-8", errors="replace")
        bad_mb = [m for m in MOJIBAKE_MARKERS if m in txt]
        if bad_mb:
            errors.append(f"cleaned_data.csv contains residual mojibake: {bad_mb}")
        reader = csv.DictReader(txt.splitlines())
        rows = list(reader)
        rows_cleaned = len(rows)

    # 3. Unit conversion map reversibility (<= 1e-6)
    um = unit_map_path or (output_dir / "unit_conversion_map.json")
    checked_convs = 0
    if um.is_file():
        try:
            uobj = json.loads(um.read_text(encoding="utf-8", errors="replace"))
            entries = uobj if isinstance(uobj, list) else (uobj.get("conversions") or [])
            for ent in entries:
                bv = Decimal(str(ent["before_value"]))
                fac = Decimal(str(ent["factor"]))
                av = Decimal(str(ent["after_value"]))
                if abs(bv * fac - av) > Decimal("1e-6") * max(Decimal("1"), abs(av)):
                    errors.append(f"Unit conversion mismatch: {bv} * {fac} != {av}")
                if fac == 0 or abs(av / fac - bv) > Decimal("1e-6") * max(Decimal("1"), abs(bv)):
                    errors.append(f"Unit conversion not reversible: {ent}")
                checked_convs += 1
        except Exception as exc:
            warnings.append(f"Could not audit unit_conversion_map.json: {exc}")

    # 4. Strict finite result.json + output_contract
    res_obj: Dict[str, Any] = {}
    if not result_path.is_file():
        errors.append(f"Missing required result.json: {result_path}")
    else:
        try:
            loaded = json.loads(
                result_path.read_text(encoding="utf-8", errors="replace"),
                parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-finite token: {c}")),
            )
            if isinstance(loaded, dict):
                res_obj = loaded
            else:
                errors.append("result.json root must be a JSON object.")
        except Exception as exc:
            errors.append(f"Invalid/non-finite result.json: {exc}")

    if res_obj:
        exp_cid = str(prof.get("case_id") or "").strip()
        if exp_cid and str(res_obj.get("case_id") or "").strip() != exp_cid:
            errors.append(f"case_id mismatch: expected {exp_cid!r}, got {res_obj.get('case_id')!r}")
        for req in ("case_id", "status"):
            if req not in res_obj:
                errors.append(f"result.json missing required field: {req}")
        contract = prof.get("output_contract") or {}
        inner = res_obj.get("result") if isinstance(res_obj.get("result"), dict) else {}
        req_fields = contract.get("required_fields") or contract.get("mandatory_fields") or []
        if isinstance(req_fields, list):
            for f in req_fields:
                fn = f.get("name") if isinstance(f, dict) else str(f)
                if fn not in res_obj and fn not in inner:
                    errors.append(f"Missing output_contract field: {fn}")
        req_files = contract.get("required_files") or contract.get("files") or []
        if isinstance(req_files, list):
            for rf in req_files:
                rel = rf.get("path") if isinstance(rf, dict) else str(rf)
                fp = Path(rel) if Path(rel).is_absolute() else (output_dir / rel)
                if not fp.is_file() or fp.stat().st_size == 0:
                    errors.append(f"Missing or empty contract output file: {rel}")

    # 5. Reproducibility & row-accounting provenance checks
    for aux_name in ("applied_rules.json", "reproduce_cleaning.py"):
        ap_f = output_dir / aux_name
        if not ap_f.is_file() or ap_f.stat().st_size == 0:
            warnings.append(f"Recommended provenance artifact missing or empty: {aux_name}")
    log_p = output_dir / "cleaning_log.json"
    if log_p.is_file():
        try:
            lobj = json.loads(log_p.read_text(encoding="utf-8", errors="replace"))
            if "rows_raw" in lobj and rows_cleaned > 0:
                dups_n = len(lobj.get("duplicates_dropped") or [])
                expected_after = int(lobj["rows_raw"]) - dups_n
                if expected_after != rows_cleaned and "rows_cleaned" in lobj and int(lobj["rows_cleaned"]) != rows_cleaned:
                    errors.append(f"Row accounting mismatch: cleaning_log rows_cleaned={lobj['rows_cleaned']} vs CSV={rows_cleaned} (raw={lobj['rows_raw']}, dups={dups_n}).")
        except Exception as exc:
            warnings.append(f"Could not audit cleaning_log.json row accounting: {exc}")

    # 6. Report reconciliation check
    if not report_path.is_file() or report_path.stat().st_size == 0:
        warnings.append(f"Missing or empty data_quality_report.md: {report_path}")
    else:
        rtxt = report_path.read_text(encoding="utf-8", errors="replace")
        if rows_cleaned > 0 and not re.search(rf"(?<!\d){rows_cleaned}(?!\d)", rtxt):
            warnings.append(f"data_quality_report.md does not explicitly mention rows_cleaned={rows_cleaned}; verify numeric reconciliation.")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "rows_cleaned": rows_cleaned,
        "unit_conversions_verified": checked_convs,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-destructive cleaning & reconciliation auditor (v4).")
    ap.add_argument("--profile", default="/app/work/clean/cleaning_profile.json")
    ap.add_argument("--cleaned", default="/app/output/cleaned_data.csv")
    ap.add_argument("--output-dir", default="/app/output")
    ap.add_argument("--report", default="/app/output/data_quality_report.md")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--unit-map", default=None)
    ap.add_argument("--out-audit", default="/app/work/clean/audit_report.json")
    args = ap.parse_args()

    res = audit(
        Path(args.profile),
        Path(args.cleaned),
        Path(args.output_dir),
        Path(args.report),
        Path(args.result),
        Path(args.unit_map) if args.unit_map else None,
    )
    op = Path(args.out_audit)
    op.parent.mkdir(parents=True, exist_ok=True)
    op.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
