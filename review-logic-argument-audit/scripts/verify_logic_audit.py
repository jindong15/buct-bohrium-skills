#!/usr/bin/env python3
"""
verify_logic_audit.py — Deterministic sentence-level localization, coverage honesty,
false-positive guardrail, and executable-suggestion verifier for challenge-16d4414d.

Pure Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


VALID_CATEGORIES = {"factual_error", "insufficient_evidence", "normative_issue", "advisory_suggestion"}
VALID_SEVERITIES = {"critical", "major", "minor", "advisory"}
VAGUE_FIX_RE = re.compile(
    r"^(?:建议加强逻辑|建议补充论证|建议修改|需要进一步论证|strengthen\s+logic|add\s+more\s+evidence|improve\s+argument)\.?$",
    re.IGNORECASE,
)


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


def verify_logic(map_path: Path, result_path: Path, case_path: Optional[Path] = None) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    cmap = json.loads(map_path.read_text(encoding="utf-8"))
    if not result_path.is_file():
        return {"passed": False, "error_count": 1, "errors": [f"result.json not found at {result_path}"], "warnings": []}
    res = json.loads(result_path.read_text(encoding="utf-8"))
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}

    exp_cid = cmap.get("case_id") or case_data.get("case_id") or case_data.get("id")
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

    # Check silent truncation honesty
    if not cmap.get("full_coverage_verified", True) and str(res.get("status", "")).lower() == "success":
        errors.append("claim_evidence_map reported incomplete/partial coverage; status cannot claim full 'success'.")

    paras = cmap.get("paragraphs") or []
    sent_by_id = {s["sent_id"]: s for p in paras for s in p.get("sentences", [])}
    full_norm = _norm(" ".join(p["text"] for p in paras))

    findings = res.get("findings") or res.get("issues") or res.get("logic_findings") or []
    if not isinstance(findings, list):
        errors.append("'findings' must be a list.")
        findings = []

    sevs: List[str] = []
    for idx, f in enumerate(findings, 1):
        if not isinstance(f, dict):
            errors.append(f"Finding #{idx} must be a JSON object.")
            continue
        loc = str(f.get("sent_id") or f.get("location") or f.get("anchor") or "").strip()
        quote = str(f.get("verbatim_quote") or f.get("quote") or "").strip()
        cat = str(f.get("category") or f.get("defect_type") or "").strip().lower()
        sev = str(f.get("severity") or "").strip().lower()
        fix = str(f.get("actionable_fix") or f.get("recommendation") or f.get("suggestion") or "").strip()

        if not loc or not re.search(r"P\d+-S\d+|S\d+|\d", loc):
            errors.append(f"Finding #{idx} must pinpoint a sentence/paragraph anchor (got '{loc}'); chapter-only anchors are rejected.")

        if cat not in VALID_CATEGORIES:
            errors.append(f"Finding #{idx} invalid category '{cat}'")
        if sev not in VALID_SEVERITIES:
            errors.append(f"Finding #{idx} invalid severity '{sev}'")
        else:
            sevs.append(sev)

        if not quote:
            errors.append(f"Finding #{idx} missing verbatim_quote for source verification.")
        elif full_norm and _norm(quote) not in full_norm:
            errors.append(f"Finding #{idx} verbatim_quote not found in manuscript: '{quote[:80]}...'")

        # Warn if sentence carried a protection flag (control/hypothetical/3rd-party) and was typed as contradiction
        matched_sent = sent_by_id.get(loc)
        if matched_sent and matched_sent.get("protection_flags") and re.search(r"contradict|inconsisten|矛盾", str(f.get("rationale") or ""), re.I):
            warnings.append(
                f"Finding #{idx} at {loc} carries protection flag {matched_sent['protection_flags']}; verify it is not a false positive on control/hypothetical/3rd-party text."
            )

        if len(fix) < 15 or VAGUE_FIX_RE.match(fix):
            errors.append(f"Finding #{idx} actionable_fix is empty or non-executable filler: '{fix}'")

    if len(findings) >= 3 and len(set(sevs)) == 1:
        warnings.append(f"All {len(findings)} findings share identical severity '{sevs[0]}'; verify severity calibration.")

    return {
        "passed": len(errors) == 0,
        "findings_checked": len(findings),
        "sections_indexed": list((cmap.get("section_counts") or {}).keys()),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify sentence-anchored logic & argumentation audit.")
    parser.add_argument("--map", required=True, help="claim_evidence_map.json")
    parser.add_argument("--result", required=True, help="/app/output/result.json")
    parser.add_argument("--case", default=None, help="Optional /input/case.json")
    parser.add_argument("--out", default=None, help="Optional output JSON report")
    args = parser.parse_args()

    rep = verify_logic(Path(args.map), Path(args.result), Path(args.case) if args.case else None)
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
