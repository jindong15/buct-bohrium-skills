#!/usr/bin/env python3
"""
audit_feasibility_review.py — Anti-rubber-stamp completeness & Harbor contract
auditor for exp-plan-feasibility-audit (challenge-2e2c5820).

Blocks:
- Missing any of the 7 required constraint categories on any plan version.
- Rubber-stamping a plan as 'feasible' when hard blockers, missing_info, or
  unmet conditions exist.
- Labeling 'conditionally_feasible' without explicit prerequisite conditions.
- Missing prospective-planning disclaimer or Harbor output_contract fields.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


REQUIRED_CATEGORIES = (
    "hypotheses_and_variables",
    "controls",
    "equipment_and_materials",
    "time_and_cost_arithmetic",
    "parameter_ranges",
    "risks_and_fallbacks",
    "ethics_and_safety",
)


def audit_review(context_path: Path, matrix_path: Path, result_path: Path, case_path: Optional[Path] = None) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    ctx = json.loads(context_path.read_text(encoding="utf-8"))
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    res = json.loads(result_path.read_text(encoding="utf-8"))

    assessments = matrix.get("assessments") or []
    exp_plans = ctx.get("candidate_plans") or []
    if exp_plans and len(assessments) < len(exp_plans):
        errors.append(f"Reviewed only {len(assessments)} of {len(exp_plans)} candidate plans.")

    for a in assessments:
        vid = a.get("version_id", "unknown")
        verdict = a.get("verdict")
        checks = a.get("category_checks") or {}
        for cat in REQUIRED_CATEGORIES:
            if cat not in checks:
                errors.append(f"Plan {vid} missing mandatory review category '{cat}'.")
        statuses = {c.get("status") for c in checks.values()}
        has_fail = "fail" in statuses or bool(a.get("hard_blockers"))
        has_cond_or_miss = bool(statuses & {"conditional", "missing_info"}) or bool(a.get("prerequisite_conditions"))

        if verdict == "feasible" and (has_fail or has_cond_or_miss):
            errors.append(f"Rubber-stamp violation on {vid}: verdict='feasible' despite blockers/missing_info/conditions ({statuses}).")
        if verdict != "infeasible" and has_fail:
            errors.append(f"Blocker bypass on {vid}: verdict='{verdict}' despite hard fail ({a.get('hard_blockers')}).")
        if verdict == "conditionally_feasible" and not (a.get("prerequisite_conditions") or []):
            errors.append(f"Vague verdict on {vid}: 'conditionally_feasible' has zero explicit prerequisite_conditions.")

    if not matrix.get("prospective_disclaimer"):
        errors.append("Missing prospective_disclaimer separating planning scenarios from real approvals/quotes.")

    exp_cid = str(ctx.get("case_id") or "")
    if case_path and case_path.is_file():
        cdata = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
        exp_cid = str(cdata.get("case_id") or cdata.get("id") or exp_cid)
    if exp_cid and str(res.get("case_id") or "") != exp_cid:
        errors.append(f"result.json case_id mismatch: '{res.get('case_id')}' != '{exp_cid}'.")
    for req in ("status", "sources", "uncertainty"):
        if req not in res:
            errors.append(f"result.json missing required Harbor field '{req}'.")
    for ck in ctx.get("output_contract_keys") or []:
        if ck not in res:
            errors.append(f"result.json missing output_contract field '{ck}'.")

    return {"passed": len(errors) == 0, "plans_audited": len(assessments), "error_count": len(errors), "warning_count": len(warnings), "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit 7-category feasibility review for completeness & anti-rubber-stamping.")
    parser.add_argument("--context", required=True)
    parser.add_argument("--matrix", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()
    rep = audit_review(Path(args.context), Path(args.matrix), Path(args.result), Path(args.case) if args.case else None)
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
