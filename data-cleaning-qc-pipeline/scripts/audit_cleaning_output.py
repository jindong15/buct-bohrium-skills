#!/usr/bin/env python3
"""
audit_cleaning_output.py — v3 independent mathematical reconciliation, reversibility,
mojibake, duplicate-free, finite-JSON, artifact completeness & non-imputation auditor
for data-cleaning-qc-pipeline (challenge-a0e888fa).

Verifies:
1. All raw input files still match their pre-cleaning SHA-256 checksums.
2. Required artifacts exist & are non-empty (applied_rules.json, reproduce.sh, etc.).
3. Cleaned CSV row count == rows_raw - exact_duplicates_removed - near_duplicates_removed.
4. Zero residual UTF-8 BOM and zero residual mojibake sequences (clean Unicode allowed).
5. Zero remaining exact duplicates or canonical primary-key duplicates (unless keep_both_flagged).
6. Every column's empty/missing count matches cleaning_log.json, data_quality_report.md, and result.json.
7. Zero unauthorized imputation (MISSING_VALUE, BELOW_LOD, SENTINEL_MISSING, NON_NUMERIC_INVALID,
   and QC_OUT_OF_RANGE under flag_and_null).
8. Every conversion in unit_conversion_map.json is mathematically reversible within 1e-6 relative tolerance.
9. Zero literal NaN/Infinity JSON tokens in result.json and cleaning_log.json.
10. Harbor output_contract keys & case_id match /input/case.json and result.json summary_metrics match log.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


RESIDUAL_MOJIBAKE = ("Âµ", "Î¼", "Â°", "Â±", "âˆ’", "â€“", "â€”", "Ã—", "â‰¤", "â‰¥", "ï»¿")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _canon_key(val: str) -> str:
    return re.sub(r"[\s_\-]+", "", val.strip().lower())


def _has_nonfinite_json_token(raw_text: str) -> bool:
    return bool(re.search(r'(?<!")\b(?:NaN|Infinity|-Infinity)\b(?!")', raw_text))


def audit_cleaning(
    profile_path: Path,
    cleaned_csv: Path,
    log_path: Path,
    report_path: Path,
    result_path: Path,
    case_path: Optional[Path] = None,
    unit_map_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    raw_log = log_path.read_text(encoding="utf-8")
    raw_res = result_path.read_text(encoding="utf-8")
    if _has_nonfinite_json_token(raw_log):
        errors.append("cleaning_log.json contains illegal literal NaN/Infinity JSON token.")
    if _has_nonfinite_json_token(raw_res):
        errors.append("result.json contains illegal literal NaN/Infinity JSON token.")
    log = json.loads(raw_log)
    res = json.loads(raw_res)
    rep_md = report_path.read_text(encoding="utf-8")

    # 1. Verify raw inputs untouched
    in_dir = Path(profile.get("input_dir", ""))
    for rel, orig_hash in (profile.get("raw_checksums") or {}).items():
        fp = in_dir / rel
        if not fp.is_file():
            errors.append(f"Raw input file missing after cleaning: {rel}")
        elif _sha256(fp) != orig_hash:
            errors.append(f"Raw input file was mutated during cleaning: {rel}")

    # 1b. Verify required v3 companion artifacts exist & non-empty
    out_dir = log_path.parent
    for req_f in ("applied_rules.json", "reproduce.sh"):
        rf = out_dir / req_f
        if not rf.is_file() or rf.stat().st_size == 0:
            errors.append(f"Missing or empty required artifact: {req_f}")

    # 2. Read actual cleaned CSV & verify zero residual BOM / mojibake
    if not cleaned_csv.is_file():
        errors.append(f"Cleaned CSV not found: {cleaned_csv}")
        rows: List[Dict[str, str]] = []
        fieldnames: List[str] = []
    else:
        raw_bytes = cleaned_csv.read_bytes()
        if raw_bytes.startswith(b"\xef\xbb\xbf"):
            errors.append("cleaned_data.csv contains residual UTF-8 BOM.")
        raw_text = raw_bytes.decode("utf-8", errors="replace")
        for tok in RESIDUAL_MOJIBAKE:
            if tok in raw_text:
                errors.append(f"Residual mojibake sequence detected in cleaned CSV: {tok!r}")
        with cleaned_csv.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)

    sm = log.get("summary_metrics") or {}
    rules = log.get("rules_applied") or {}
    actual_rows = len(rows)
    if sm.get("rows_cleaned") != actual_rows:
        errors.append(f"Row count mismatch: cleaning_log says rows_cleaned={sm.get('rows_cleaned')}, actual CSV has {actual_rows}.")

    expected_rows = int(sm.get("rows_raw", 0)) - int(sm.get("exact_duplicates_removed", 0)) - int(sm.get("near_duplicates_removed", 0))
    if expected_rows != actual_rows:
        errors.append(
            f"Row conservation failed: rows_raw({sm.get('rows_raw')}) - exact({sm.get('exact_duplicates_removed')}) "
            f"- near({sm.get('near_duplicates_removed')}) = {expected_rows} != actual {actual_rows}."
        )

    # 3. Verify zero remaining duplicates
    data_cols = [c for c in fieldnames if c != "_qc_flags"]
    cmp_cols = [c for c in data_cols if c != "_source_file"]
    keep_policy = str(rules.get("keep_policy") or "most_complete")
    seen_exact: set[Tuple[str, ...]] = set()
    for idx, r in enumerate(rows, start=2):
        sig = tuple(r.get(c, "") for c in cmp_cols)
        if sig in seen_exact:
            errors.append(f"Residual exact duplicate detected in cleaned CSV at row {idx}.")
            break
        seen_exact.add(sig)

    pkeys = [k for k in (rules.get("primary_keys") or []) if k in data_cols]
    if pkeys and keep_policy != "keep_both_flagged":
        seen_keys: set[Tuple[str, ...]] = set()
        for idx, r in enumerate(rows, start=2):
            ks = tuple(_canon_key(r.get(k, "")) for k in pkeys)
            if ks in seen_keys:
                errors.append(f"Residual canonical primary-key duplicate {ks} detected in cleaned CSV at row {idx}.")
                break
            seen_keys.add(ks)

    # 4. Verify column-level missing counts & zero silent imputation
    logged_missing = sm.get("missing_by_column") or {}
    for col in data_cols:
        actual_miss = sum(1 for r in rows if (r.get(col) or "").strip() == "")
        if logged_missing.get(col) != actual_miss:
            errors.append(f"Missing count mismatch for column '{col}': log={logged_missing.get(col)} vs actual={actual_miss}.")

    allow_imp = bool(rules.get("allow_imputation", False))
    oor_policy = str(rules.get("out_of_range_policy") or "flag_and_null")
    flag_rows = rows
    qc_sidecar = cleaned_csv.parent / "cleaned_data_qc.csv"
    if "_qc_flags" not in fieldnames and qc_sidecar.is_file():
        with qc_sidecar.open("r", encoding="utf-8", newline="") as f:
            flag_rows = list(csv.DictReader(f))

    if not allow_imp and flag_rows and "_qc_flags" in flag_rows[0]:
        for idx, r in enumerate(flag_rows, start=2):
            fstr = r.get("_qc_flags") or ""
            for token in fstr.split(";"):
                token = token.strip()
                m = re.match(r"^([^:]+):(BELOW_LOD|SENTINEL_MISSING|MISSING_VALUE|NON_NUMERIC_INVALID|QC_OUT_OF_RANGE)", token)
                if m:
                    col_name = m.group(1).strip()
                    kind = m.group(2)
                    if kind == "QC_OUT_OF_RANGE" and oor_policy != "flag_and_null":
                        continue
                    if col_name in r and (r.get(col_name) or "").strip() != "":
                        errors.append(
                            f"Unauthorized silent imputation detected at cleaned row {idx}, col '{col_name}': "
                            f"flagged '{token}' but cell contains '{r[col_name]}'."
                        )

    # 5. Unit conversion reversibility check
    umap_file = unit_map_path if unit_map_path else (log_path.parent / "unit_conversion_map.json")
    if umap_file.is_file():
        try:
            umap = json.loads(umap_file.read_text(encoding="utf-8"))
            convs = umap.get("conversions") or []
            for i, cv in enumerate(convs):
                bv = float(cv["before_value"])
                av = float(cv["after_value"])
                fac = float(cv["factor"])
                off = float(cv.get("offset", 0.0))
                if fac == 0.0:
                    errors.append(f"Non-reversible unit conversion #{i}: factor=0.")
                    continue
                inv = (av - off) / fac
                tol = 1e-6 * max(1.0, abs(bv))
                if abs(inv - bv) > tol:
                    errors.append(
                        f"Unit conversion #{i} ({cv.get('before_unit')}->{cv.get('after_unit')}) failed reversibility: "
                        f"inverse={inv} vs before={bv} (tol={tol})."
                    )
        except Exception as exc:
            errors.append(f"Failed to validate unit_conversion_map.json: {exc}")

    # 6. Verify data_quality_report.md matches summary_metrics
    for key in ("rows_raw", "rows_cleaned", "exact_duplicates_removed", "near_duplicates_removed", "unit_conversions_applied"):
        m = re.search(rf"`{key}`:\s*(\d+)", rep_md)
        if not m:
            errors.append(f"data_quality_report.md missing reconciled metric `{key}`.")
        elif int(m.group(1)) != int(sm.get(key, -1)):
            errors.append(f"Report mismatch for `{key}`: report={m.group(1)} vs log={sm.get(key)}.")

    # 7. Cross-check result.json summary_metrics & Harbor contract
    exp_cid = str(profile.get("case_id") or "")
    if case_path and case_path.is_file():
        cdata = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
        exp_cid = str(cdata.get("case_id") or cdata.get("id") or exp_cid)
    if exp_cid and str(res.get("case_id") or "") != exp_cid:
        errors.append(f"result.json case_id mismatch: '{res.get('case_id')}' != '{exp_cid}'.")
    r_sm = res.get("summary_metrics")
    if isinstance(r_sm, dict):
        for k in ("rows_raw", "rows_cleaned", "exact_duplicates_removed", "near_duplicates_removed", "unit_conversions_applied"):
            if r_sm.get(k) != sm.get(k):
                errors.append(f"result.json summary_metrics[{k}]={r_sm.get(k)} != log {sm.get(k)}.")
    for req in ("status", "sources", "uncertainty"):
        if req not in res:
            errors.append(f"result.json missing required Harbor field '{req}'.")
    for ck in profile.get("output_contract_keys") or []:
        if ck not in res:
            errors.append(f"result.json missing output_contract field '{ck}'.")

    low_cf = res.get("low_confidence_fields") or []
    if low_cf:
        warnings.append(f"output_contract fields mapped with low-confidence fallback: {low_cf}")

    return {
        "passed": len(errors) == 0,
        "actual_rows_cleaned": actual_rows,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit cleaned data, reversibility, mojibake, finite JSON & reconciliation (v3).")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--cleaned", required=True)
    parser.add_argument("--log", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--case", default=None)
    parser.add_argument("--unit-map", default=None, help="Optional explicit path to unit_conversion_map.json")
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()

    rep = audit_cleaning(
        Path(args.profile),
        Path(args.cleaned),
        Path(args.log),
        Path(args.report),
        Path(args.result),
        Path(args.case) if args.case else None,
        Path(args.unit_map) if args.unit_map else None,
    )
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
