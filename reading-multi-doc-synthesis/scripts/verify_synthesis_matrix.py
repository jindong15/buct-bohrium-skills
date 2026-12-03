#!/usr/bin/env python3
"""
verify_synthesis_matrix.py — Deterministic provenance, 6-axis comparability gate,
document coverage, and Harbor output_contract verifier for challenge-95061011.

Pure Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


REQUIRED_COMPARABILITY_AXES = {"task", "metric", "units", "material", "pollutant", "budget"}


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return keys


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def verify_matrix(index_path: Path, result_path: Path, case_path: Optional[Path] = None) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    idx_data = json.loads(index_path.read_text(encoding="utf-8"))
    if not result_path.is_file():
        return {"passed": False, "error_count": 1, "errors": [f"result.json not found at {result_path}"], "warnings": []}
    res = json.loads(result_path.read_text(encoding="utf-8"))
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}

    exp_cid = idx_data.get("case_id") or case_data.get("case_id") or case_data.get("id")
    if not res.get("case_id"):
        errors.append("Missing required 'case_id'")
    elif exp_cid and str(res["case_id"]) != str(exp_cid):
        errors.append(f"case_id mismatch: '{res['case_id']}' != '{exp_cid}'")

    ckeys = _extract_contract_keys(case_data)
    missing_ck = sorted(k for k in ckeys if k not in res)
    if missing_ck:
        errors.append(f"Missing output_contract fields: {missing_ck}")
    for req in ("status", "sources", "uncertainty"):
        if req not in res:
            errors.append(f"Missing required Harbor honesty field '{req}'")

    # Document lookup
    doc_ids = set(idx_data.get("document_ids") or [])
    paras = idx_data.get("paragraphs") or []
    para_lookup = {(p["source_document_id"], p["paragraph_id"]): p["text"] for p in paras}

    matrix = res.get("comparison_matrix") or res.get("matrix") or []
    if not isinstance(matrix, list) or not matrix:
        errors.append("Missing or empty 'comparison_matrix'.")
        matrix = []

    covered_docs: Set[str] = set()
    for r_i, row in enumerate(matrix, 1):
        if not isinstance(row, dict):
            errors.append(f"Matrix row #{r_i} must be an object.")
            continue
        did = row.get("source_document_id") or row.get("doc_id") or row.get("source_id")
        pid = row.get("paragraph_id") or row.get("para_id")
        if not did:
            errors.append(f"Matrix row #{r_i} missing 'source_document_id'.")
            continue
        if doc_ids and did not in doc_ids:
            errors.append(f"Matrix row #{r_i} references unknown source_document_id '{did}'.")
        covered_docs.add(str(did))

        if not pid:
            errors.append(f"Matrix row #{r_i} ({did}) missing 'paragraph_id'.")
        elif (str(did), str(pid)) not in para_lookup:
            errors.append(f"Matrix row #{r_i} provenance ({did}, {pid}) not found in corpus_paragraphs.json.")
        else:
            quote = str(row.get("verbatim_quote") or row.get("quote") or "").strip()
            if quote and _norm(quote) not in _norm(para_lookup[(str(did), str(pid))]):
                errors.append(f"Matrix row #{r_i} quote does not match paragraph ({did}, {pid}).")

    # Multi-document completeness check
    if len(doc_ids) >= 2 and len(covered_docs) < len(doc_ids):
        missing_docs = sorted(doc_ids - covered_docs)
        errors.append(f"Single-paper collapse / incomplete multi-doc coverage: missing {missing_docs}")

    # Comparability gate check
    comp_checks = res.get("comparability_checks") or res.get("comparability") or []
    if not comp_checks:
        errors.append("Missing 'comparability_checks': must explicitly evaluate comparability (task/metric/units/material/pollutant/budget) before synthesis.")
    else:
        checked_text = json.dumps(comp_checks, ensure_ascii=False).lower()
        missing_axes = sorted(ax for ax in REQUIRED_COMPARABILITY_AXES if ax not in checked_text)
        if missing_axes:
            warnings.append(f"comparability_checks may not explicitly mention axis/axes: {missing_axes}")

    # Unreported numerical 0 suspicion check
    if isinstance(matrix, list):
        for r_i, row in enumerate(matrix, 1):
            if isinstance(row, dict):
                for k, v in row.items():
                    if v is None:
                        warnings.append(f"Row #{r_i} field '{k}' is null; prefer explicit 'not_reported' so it is not confused with numeric 0.")

    return {
        "passed": len(errors) == 0,
        "corpus_documents": sorted(doc_ids),
        "covered_documents": sorted(covered_docs),
        "matrix_rows": len(matrix),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify multi-document comparison matrix & comparability gates.")
    parser.add_argument("--index", required=True, help="corpus_paragraphs.json")
    parser.add_argument("--result", required=True, help="/app/output/result.json")
    parser.add_argument("--case", default=None, help="/input/case.json")
    parser.add_argument("--out", default=None, help="Optional output validation JSON")
    args = parser.parse_args()

    rep = verify_matrix(Path(args.index), Path(args.result), Path(args.case) if args.case else None)
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
