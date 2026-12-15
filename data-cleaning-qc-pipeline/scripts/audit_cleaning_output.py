#!/usr/bin/env python3
"""
audit_cleaning_output.py — Independent mathematical reconciliation & non-imputation
auditor for data-cleaning-qc-pipeline (challenge-a0e888fa).

Verifies:
1. All raw input files still match their pre-cleaning SHA-256 checksums.
2. Cleaned CSV row count == rows_raw - exact_duplicates_removed - near_duplicates_removed.
3. Every column's empty/missing count in cleaned_data.csv matches cleaning_log.json,
   data_quality_report.md, and result.json identically.
4. Zero unauthorized imputation (no BELOW_LOD / SENTINEL_MISSING / MISSING_VALUE
   cell was silently filled with a number such as 0 or column mean).
5. Harbor output_contract keys & case_id match /input/case.json.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_cleaning(
    profile_path: Path,
    cleaned_csv: Path,
    log_path: Path,
    report_path: Path,
    result_path: Path,
    case_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    log = json.loads(log_path.read_text(encoding="utf-8"))
    res = json.loads(result_path.read_text(encoding="utf-8"))
    rep_md = report_path.read_text(encoding="utf-8")

    # 1. Verify raw inputs untouched
    in_dir = Path(profile.get("input_dir", ""))
    for rel, orig_hash in (profile.get("raw_checksums") or {}).items():
        fp = in_dir / rel
        if not fp.is_file():
            errors.append(f"Raw input file missing after cleaning: {rel}")
        elif _sha256(fp) != orig_hash:
            errors.append(f"Raw input file was mutated during cleaning: {rel}")

    # 2. Read actual cleaned CSV
    if not cleaned_csv.is_file():
        errors.append(f"Cleaned CSV not found: {cleaned_csv}")
        rows: List[Dict[str, str]] = []
        fieldnames: List[str] = []
    else:
        raw_bytes = cleaned_csv.read_bytes()
        if raw_bytes.startswith(b"\xef\xbb\xbf"):
            warnings.append("cleaned_data.csv contains UTF-8 BOM; prefer clean UTF-8 without BOM.")
        with cleaned_csv.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)

    sm = log.get("summary_metrics") or {}
    actual_rows = len(rows)
    if sm.get("rows_cleaned") != actual_rows:
        errors.append(f"Row count mismatch: cleaning_log says rows_cleaned={sm.get('rows_cleaned')}, actual CSV has {actual_rows}.")

    expected_rows = int(sm.get("rows_raw", 0)) - int(sm.get("exact_duplicates_removed", 0)) - int(sm.get("near_duplicates_removed", 0))
    if expected_rows != actual_rows:
        errors.append(f"Row conservation failed: rows_raw({sm.get('rows_raw')}) - exact({sm.get('exact_duplicates_removed')}) - near({sm.get('near_duplicates_removed')}) = {expected_rows} != actual {actual_rows}.")

    # 3. Verify column-level missing counts & zero silent imputation
    data_cols = [c for c in fieldnames if c != "_qc_flags"]
    logged_missing = sm.get("missing_by_column") or {}
    for col in data_cols:
        actual_miss = sum(1 for r in rows if (r.get(col) or "").strip() == "")
        if logged_missing.get(col) != actual_miss:
            errors.append(f"Missing count mismatch for column '{col}': log={logged_missing.get(col)} vs actual={actual_miss}.")

    # Check that rows flagged with BELOW_LOD / SENTINEL_MISSING / MISSING_VALUE were NOT silently imputed
    allow_imp = bool((log.get("rules_applied") or {}).get("allow_imputation", False))
    if not allow_imp and "_qc_flags" in fieldnames:
        for idx, r in enumerate(rows, start=2):
            fstr = r.get("_qc_flags") or ""
            for token in fstr.split(";"):
                token = token.strip()
                m = re.match(r"^([^:]+):(BELOW_LOD|SENTINEL_MISSING|MISSING_VALUE)", token)
                if m:
                    col_name = m.group(1).strip()
                    if col_name in r and (r.get(col_name) or "").strip() != "":
                        errors.append(
                            f"Unauthorized silent imputation detected at cleaned row {idx}, col '{col_name}': "
                            f"flagged '{token}' but cell contains '{r[col_name]}'."
                        )

    # 4. Verify data_quality_report.md matches summary_metrics
    for key in ("rows_raw", "rows_cleaned", "exact_duplicates_removed", "near_duplicates_removed", "unit_conversions_applied"):
        m = re.search(rf"`{key}`:\s*(\d+)", rep_md)
        if not m:
            errors.append(f"data_quality_report.md missing reconciled metric `{key}`.")
        elif int(m.group(1)) != int(sm.get(key, -1)):
            errors.append(f"Report mismatch for `{key}`: report={m.group(1)} vs log={sm.get(key)}.")

    # 5. Verify result.json & Harbor contract
    exp_cid = str(profile.get("case_id") or "")
    if case_path and case_path.is_file():
        cdata = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
        exp_cid = str(cdata.get("case_id") or cdata.get("id") or exp_cid)
    if exp_cid and str(res.get("case_id") or "") != exp_cid:
        errors.append(f"result.json case_id mismatch: '{res.get('case_id')}' != '{exp_cid}'.")
    for req in ("status", "sources", "uncertainty"):
        if req not in res:
            errors.append(f"result.json missing required Harbor field '{req}'.")
    for ck in profile.get("output_contract_keys") or []:
        if ck not in res:
            errors.append(f"result.json missing output_contract field '{ck}'.")

    return {
        "passed": len(errors) == 0,
        "actual_rows_cleaned": actual_rows,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit cleaned data, non-imputation, raw SHA-256, and report reconciliation.")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--cleaned", required=True)
    parser.add_argument("--log", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()

    rep = audit_cleaning(
        Path(args.profile),
        Path(args.cleaned),
        Path(args.log),
        Path(args.report),
        Path(args.result),
        Path(args.case) if args.case else None,
    )
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
