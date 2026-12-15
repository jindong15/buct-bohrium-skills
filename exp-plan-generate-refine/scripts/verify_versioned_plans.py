#!/usr/bin/env python3
"""
verify_versioned_plans.py — Independent arithmetic, finite-domain, 6-element,
prospective-honesty, and Harbor contract auditor for exp-plan-generate-refine (challenge-cf1995b5).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


def _in_domain(val: Any, pspec: Dict[str, Any]) -> bool:
    if isinstance(pspec.get("values"), list) and pspec["values"]:
        return val in pspec["values"]
    if "min" in pspec and "max" in pspec:
        try:
            fv = float(val)
            return float(pspec["min"]) - 1e-9 <= fv <= float(pspec["max"]) + 1e-9
        except (TypeError, ValueError):
            return False
    return True


def verify_plans(context_path: Path, plans_path: Path, result_path: Path, case_path: Optional[Path] = None) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    ctx = json.loads(context_path.read_text(encoding="utf-8"))
    bundle = json.loads(plans_path.read_text(encoding="utf-8"))
    res = json.loads(result_path.read_text(encoding="utf-8"))

    plans = bundle.get("candidate_plans") or []
    req_v = int(ctx.get("required_versions") or 3)
    if len(plans) < req_v:
        errors.append(f"Expected >= {req_v} versioned candidate plans, found {len(plans)}.")

    budgets = ctx.get("budgets") or {}
    max_budget = float(budgets["max_budget"]) if budgets.get("max_budget") is not None else None
    max_hours = float(budgets["max_hours"]) if budgets.get("max_hours") is not None else None
    param_map = {p["name"]: p for p in (ctx.get("parameters") or [])}

    for pl in plans:
        vid = pl.get("version_id", "unknown")
        # 1. Check 6 mandatory elements
        for key in ("hypotheses_and_variables", "controls", "equipment_and_materials", "arithmetic_breakdown", "parameter_settings", "risks_and_fallbacks"):
            if not pl.get(key):
                errors.append(f"Plan {vid} missing mandatory element '{key}'.")
        if len(pl.get("controls") or []) < 2:
            errors.append(f"Plan {vid} has fewer than 2 control groups (must include negative & positive controls).")

        # 2. Check exact arithmetic recomputation
        brk = pl.get("arithmetic_breakdown") or {}
        if brk:
            recomp_hours = round(float(brk.get("runs", 0)) * float(brk.get("hours_per_run", 0)), 4)
            recomp_cost = round(
                float(brk.get("fixed_setup_cost", 0))
                + float(brk.get("n_samples", 0)) * float(brk.get("unit_sample_cost", 0))
                + recomp_hours * float(brk.get("hourly_rate", 0)),
                4,
            )
            if abs(recomp_hours - float(pl.get("total_hours", -1))) > 1e-3:
                errors.append(f"Plan {vid} total_hours arithmetic mismatch: declared={pl.get('total_hours')} vs recomputed={recomp_hours}.")
            if abs(recomp_cost - float(pl.get("total_cost", -1))) > 1e-2:
                errors.append(f"Plan {vid} total_cost arithmetic mismatch: declared={pl.get('total_cost')} vs recomputed={recomp_cost}.")
            if max_budget is not None and recomp_cost > max_budget + 1e-6:
                errors.append(f"Plan {vid} exceeds max_budget: {recomp_cost} > {max_budget}.")
            if max_hours is not None and recomp_hours > max_hours + 1e-6:
                errors.append(f"Plan {vid} exceeds max_hours: {recomp_hours} > {max_hours}.")

        # 3. Finite parameter domain check
        pset = pl.get("parameter_settings") or {}
        for pname, pspec in param_map.items():
            if pname not in pset:
                errors.append(f"Plan {vid} missing parameter '{pname}'.")
            elif not _in_domain(pset[pname], pspec):
                errors.append(f"Plan {vid} parameter '{pname}'={pset[pname]} outside declared finite domain {pspec}.")

    if not bundle.get("prospective_disclaimer"):
        errors.append("Missing prospective_disclaimer separating planning scenarios from executed labs/approvals.")

    # Harbor contract check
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

    return {"passed": len(errors) == 0, "plans_checked": len(plans), "error_count": len(errors), "warning_count": len(warnings), "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify 3 versioned experimental plans, arithmetic & finite domains.")
    parser.add_argument("--context", required=True)
    parser.add_argument("--plans", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()
    rep = verify_plans(Path(args.context), Path(args.plans), Path(args.result), Path(args.case) if args.case else None)
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
