#!/usr/bin/env python3
"""
verify_audit_report.py — Deterministic source-binding, anchor, 4-way defect-type,
severity calibration, and Harbor output_contract verifier for challenge-9e7302fd.

Pure Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


VALID_CATEGORIES = {
    "factual_error",
    "insufficient_evidence",
    "normative_issue",
    "advisory_suggestion",
}
VALID_SEVERITIES = {"critical", "major", "minor", "advisory"}
VAGUE_FIX_RE = re.compile(r"^(?:建议改进|建议补充|需要修改|加强分析|further\s+analysis\s+needed|improve\s+methods)\.?$", re.IGNORECASE)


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


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def verify_report(
    doc_path: Path,
    result_path: Path,
    case_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    doc = json.loads(doc_path.read_text(encoding="utf-8"))
    if not result_path.is_file():
        return {"passed": False, "error_count": 1, "errors": [f"result.json not found at {result_path}"], "warnings": []}
    res = json.loads(result_path.read_text(encoding="utf-8"))
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}

    exp_cid = doc.get("case_id") or case_data.get("case_id") or case_data.get("id")
    if not res.get("case_id"):
        errors.append("Missing required 'case_id' in result.json")
    elif exp_cid and str(res["case_id"]) != str(exp_cid):
        errors.append(f"case_id mismatch: got '{res['case_id']}', expected '{exp_cid}'")

    ckeys = _extract_contract_keys(case_data)
    missing_ck = sorted(k for k in ckeys if k not in res)
    if missing_ck:
        errors.append(f"Missing output_contract fields: {missing_ck}")
    for req in ("status", "sources", "uncertainty"):
        if req not in res:
            errors.append(f"Missing required Harbor honesty field '{req}'")

    # Build source lookup index
    paras = doc.get("paragraphs") or []
    tables = doc.get("tables") or []
    valid_ids = {p["para_id"] for p in paras} | {s["sent_id"] for p in paras for s in p.get("sentences", [])} | {t.get("table_id", "") for t in tables}
    full_norm = _norm_ws(" ".join(p["text"] for p in paras) + " " + json.dumps(tables, ensure_ascii=False))

    findings = res.get("findings") or res.get("issues") or res.get("audit_items") or []
    if not isinstance(findings, list):
        errors.append("'findings' must be a list.")
        findings = []

    severities_seen: List[str] = []
    for idx, f in enumerate(findings, 1):
        if not isinstance(f, dict):
            errors.append(f"Finding #{idx} must be a JSON object.")
            continue
        loc = f.get("location") or f.get("anchor") or f.get("para_id") or f.get("sent_id")
        if not loc:
            errors.append(f"Finding #{idx} missing source location anchor.")
        elif isinstance(loc, str) and valid_ids and not any(vid in loc for vid in valid_ids if vid):
            warnings.append(f"Finding #{idx} location '{loc}' did not match extracted IDs ({sorted(valid_ids)[:6]}).")

        quote = str(f.get("verbatim_quote") or f.get("quote") or "").strip()
        cat = str(f.get("category") or f.get("defect_type") or "").strip().lower()
        sev = str(f.get("severity") or "").strip().lower()
        fix = str(f.get("actionable_fix") or f.get("recommendation") or f.get("suggestion") or "").strip()

        if cat and cat not in VALID_CATEGORIES:
            errors.append(f"Finding #{idx} invalid category '{cat}'; expected one of {sorted(VALID_CATEGORIES)}")
        elif not cat:
            errors.append(f"Finding #{idx} missing 4-way 'category'")

        if sev not in VALID_SEVERITIES:
            errors.append(f"Finding #{idx} invalid severity '{sev}'; expected one of {sorted(VALID_SEVERITIES)}")
        else:
            severities_seen.append(sev)

        # Quote grounding check (skip when defect is explicitly about an omission / not reported)
        if cat == "factual_error" and not quote:
            errors.append(f"Finding #{idx} is 'factual_error' without a 'verbatim_quote' from source.")
        if quote and full_norm and _norm_ws(quote) not in full_norm:
            errors.append(f"Finding #{idx} verbatim_quote not found in actual input text: '{quote[:80]}...'")

        # Anti-conflation check: missing reporting should not be typed critical/factual_error without contradiction
        if cat == "factual_error" and re.search(r"did\s+not\s+report|not\s+reported|未报告|未说明", str(f.get("rationale") or ""), re.I) and "mismatch" not in str(f.get("rationale") or "").lower() and "矛盾" not in str(f.get("rationale") or ""):
            warnings.append(f"Finding #{idx} typed as 'factual_error' but rationale mentions missing reporting; verify whether 'insufficient_evidence' or 'normative_issue' is more accurate.")

        if len(fix) < 12 or VAGUE_FIX_RE.match(fix):
            errors.append(f"Finding #{idx} actionable_fix is missing or too vague: '{fix}'")

    if len(findings) >= 3 and len(set(severities_seen)) == 1:
        warnings.append(f"All {len(findings)} findings share identical severity '{severities_seen[0]}'; verify severity calibration.")

    if not res.get("facet_summary"):
        warnings.append("Missing 'facet_summary' covering all 5 facets (study_design, variable_definitions, statistical_methods, sample_size_power, results_reporting).")
    if doc.get("warnings") and not res.get("needs_human_review"):
        warnings.append("Ingestion emitted document warnings while 'needs_human_review' is empty; verify whether illegible/partial sections should be flagged.")

    return {
        "passed": len(errors) == 0,
        "findings_checked": len(findings),
        "checked_contract_keys": sorted(ckeys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify methodological/statistical audit report.")
    parser.add_argument("--doc", required=True, help="anchored_document.json from extract_method_stats.py")
    parser.add_argument("--result", required=True, help="/app/output/result.json")
    parser.add_argument("--case", default=None, help="Optional /input/case.json")
    parser.add_argument("--out", default=None, help="Optional report output JSON path")
    args = parser.parse_args()

    rep = verify_report(Path(args.doc), Path(args.result), Path(args.case) if args.case else None)
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
