#!/usr/bin/env python3
"""
validate_contract.py — Deterministic Harbor output_contract & provenance auditor
for Reading 01 (Literature Document Parsing).

Validates /app/output/result.json against /input/case.json:
  - Exact case_id match and valid UTF-8 JSON
  - Presence of EVERY key declared in case.json's output_contract
  - Presence of required Harbor metadata: status, sources, uncertainty, change_records
  - Valid 1-based page anchors (within actual PDF page bounds) on extracted elements
  - Detection of unflagged CID / replacement-character corruption in final output
  - Verification that referenced rendered PNG/PDF previews exist and are non-empty
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


VALID_STATUSES = {
    "success",
    "completed",
    "partial",
    "partial_success",
    "unparseable",
    "unable_to_determine",
    "refused",
    "failed",
}
GARBLE_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        if isinstance(oc.get("required_fields"), list):
            for k in oc["required_fields"]:
                if isinstance(k, str):
                    keys.add(k)
        if isinstance(oc.get("properties"), dict):
            keys.update(oc["properties"].keys())
        if isinstance(oc.get("required"), list):
            for k in oc["required"]:
                if isinstance(k, str):
                    keys.add(k)
        if isinstance(oc.get("fields"), dict):
            keys.update(oc["fields"].keys())
        elif isinstance(oc.get("fields"), list):
            for item in oc["fields"]:
                if isinstance(item, str):
                    keys.add(item)
                elif isinstance(item, dict) and isinstance(item.get("name"), str):
                    keys.add(item["name"])
        # Direct key->spec mapping when not wrapped in JSON-schema keys
        meta_keys = {"required_fields", "properties", "required", "fields", "type", "description", "schema", "format", "artifacts"}
        direct_keys = [k for k in oc.keys() if k not in meta_keys]
        if direct_keys and not keys:
            keys.update(direct_keys)
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                keys.add(item)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                keys.add(item["name"])
    return keys


def _walk_check_pages_and_garble(
    obj: Any,
    max_pages: Optional[int],
    path: str,
    errors: List[str],
    warnings: List[str],
    garble_hits: List[Dict[str, Any]],
) -> None:
    if isinstance(obj, dict):
        if "page" in obj and isinstance(obj["page"], int):
            p = obj["page"]
            if p < 1 or (max_pages is not None and p > max_pages):
                errors.append(f"Invalid page number {p} at {path}.page (valid range: 1..{max_pages})")
        if "page_span" in obj and isinstance(obj["page_span"], list):
            for p in obj["page_span"]:
                if isinstance(p, int) and (p < 1 or (max_pages is not None and p > max_pages)):
                    errors.append(f"Invalid page_span value {p} at {path}.page_span (valid range: 1..{max_pages})")
        for k, v in obj.items():
            # Skip raw diagnostic samples inside uncertainty/audit logs when flagging unflagged garble
            next_path = f"{path}.{k}"
            _walk_check_pages_and_garble(v, max_pages, next_path, errors, warnings, garble_hits)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _walk_check_pages_and_garble(item, max_pages, f"{path}[{idx}]", errors, warnings, garble_hits)
    elif isinstance(obj, str):
        if GARBLE_RE.search(obj) and "uncertainty" not in path and "quality" not in path and "raw" not in path:
            garble_hits.append({"path": path, "sample": obj[:120]})


def validate_result(
    result_path: Path,
    case_path: Optional[Path] = None,
    parsed_doc_path: Optional[Path] = None,
    output_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not result_path.is_file():
        return {"passed": False, "errors": [f"result.json not found at {result_path}"], "warnings": []}

    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"passed": False, "errors": [f"Invalid JSON in {result_path}: {exc}"], "warnings": []}

    if not isinstance(result, dict):
        return {"passed": False, "errors": ["Root of result.json must be a JSON object."], "warnings": []}

    case_data: Dict[str, Any] = {}
    if case_path and case_path.is_file():
        try:
            case_data = json.loads(case_path.read_text(encoding="utf-8"))
        except Exception as exc:
            warnings.append(f"Could not parse case.json ({case_path}): {exc}")

    # 1. case_id check
    expected_case_id = case_data.get("case_id") or case_data.get("id")
    if "case_id" not in result or not result.get("case_id"):
        errors.append("Missing required top-level field: 'case_id'")
    elif expected_case_id and str(result["case_id"]) != str(expected_case_id):
        errors.append(f"case_id mismatch: result has '{result['case_id']}', expected '{expected_case_id}'")

    # 2. output_contract keys check
    contract_keys = _extract_contract_keys(case_data)
    missing_contract = sorted(k for k in contract_keys if k not in result)
    if missing_contract:
        errors.append(f"Missing output_contract fields: {missing_contract}")

    # 3. Harbor mandatory honesty & traceability fields
    for field in ("status", "sources", "uncertainty"):
        if field not in result:
            errors.append(f"Missing required Harbor honesty/provenance field: '{field}'")
    if "change_records" not in result and "change_log" not in result:
        warnings.append("Recommended Harbor field 'change_records' is missing.")

    status_val = str(result.get("status", "")).lower().strip()
    if status_val and status_val not in VALID_STATUSES:
        warnings.append(f"Non-standard status value '{result.get('status')}'; expected one of {sorted(VALID_STATUSES)}")

    # 4. Page bounds & unflagged garble scan
    max_pages: Optional[int] = None
    if parsed_doc_path and parsed_doc_path.is_file():
        try:
            pdoc = json.loads(parsed_doc_path.read_text(encoding="utf-8"))
            max_pages = pdoc.get("extraction_metadata", {}).get("num_pages") or len(pdoc.get("pages", []))
        except Exception:
            max_pages = None

    garble_hits: List[Dict[str, Any]] = []
    _walk_check_pages_and_garble(result, max_pages, "$", errors, warnings, garble_hits)
    if garble_hits:
        warnings.append(
            f"Detected {len(garble_hits)} unflagged garbled/CID/PUA text occurrences in result.json "
            f"(first at {garble_hits[0]['path']}); verify via rendered crop or log in 'uncertainty'."
        )

    # 5. Check referenced preview / artifact files exist
    base_dir = output_dir or result_path.parent
    artifacts = result.get("artifacts") or result.get("previews") or []
    if isinstance(artifacts, list):
        for art in artifacts:
            rel = art.get("path") if isinstance(art, dict) else (art if isinstance(art, str) else None)
            if not rel:
                continue
            cand = Path(rel)
            if not cand.is_absolute():
                cand = base_dir / rel
            if not cand.is_file() or cand.stat().st_size == 0:
                errors.append(f"Referenced artifact/preview missing or empty: {rel}")

    return {
        "passed": len(errors) == 0,
        "result_path": str(result_path),
        "case_id": result.get("case_id"),
        "checked_contract_keys": sorted(contract_keys),
        "max_pages_checked": max_pages,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate result.json against Harbor output_contract.")
    parser.add_argument("--result", required=True, help="Path to /app/output/result.json")
    parser.add_argument("--case", default=None, help="Path to /input/case.json")
    parser.add_argument("--parsed-doc", default=None, help="Optional parsed_document.json for page-bound checks")
    parser.add_argument("--out", default=None, help="Optional JSON report path")
    args = parser.parse_args()

    report = validate_result(
        result_path=Path(args.result),
        case_path=Path(args.case) if args.case else None,
        parsed_doc_path=Path(args.parsed_doc) if args.parsed_doc else None,
    )
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
