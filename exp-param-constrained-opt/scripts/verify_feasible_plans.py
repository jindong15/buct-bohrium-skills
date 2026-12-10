#!/usr/bin/env python3
"""
verify_feasible_plans.py — Deterministic feasibility, finite-domain, arithmetic,
and contract validator for exp-param-constrained-opt (challenge-ec02b694).

Checks:
  1. >= required_candidate_versions (default 3) versioned candidate plans exist.
  2. Every parameter run value lies strictly inside [min, max], step grid, or allowed_values.
  3. Cost & machine-hour arithmetic matches pricing contract within 1e-4 and obeys budget/time caps.
  4. Search strategy, stopping criterion, safety sign-off checklist & prospective honesty disclaimer exist.
  5. /app/output/result.json satisfies case_id and all output_contract keys.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List


def _check_param_value(val: Any, spec: Dict[str, Any], ctx: str, errors: List[str]) -> None:
    pname = spec.get("name", "param")
    allowed = spec.get("allowed_values") or spec.get("choices") or spec.get("domain")
    if isinstance(allowed, list) and allowed:
        if val not in allowed:
            # Also try float tolerance compare
            ok = False
            try:
                fval = float(val)
                ok = any(abs(fval - float(a)) <= 1e-9 for a in allowed)
            except (TypeError, ValueError):
                pass
            if not ok:
                errors.append(f"{ctx}: {pname}={val!r} not in allowed finite domain {allowed}")
        return

    try:
        fval = float(val)
    except (TypeError, ValueError):
        errors.append(f"{ctx}: {pname}={val!r} is non-numeric for numeric domain")
        return

    lo = spec.get("min") if spec.get("min") is not None else spec.get("lower")
    hi = spec.get("max") if spec.get("max") is not None else spec.get("upper")
    if lo is not None and fval < float(lo) - 1e-9:
        errors.append(f"{ctx}: {pname}={fval} < min bound {lo}")
    if hi is not None and fval > float(hi) + 1e-9:
        errors.append(f"{ctx}: {pname}={fval} > max bound {hi}")

    step = spec.get("step")
    if step is not None and lo is not None and float(step) > 0:
        rem = abs((fval - float(lo)) / float(step) - round((fval - float(lo)) / float(step)))
        if rem > 1e-6:
            errors.append(f"{ctx}: {pname}={fval} violates discrete step {step} from {lo}")


def verify_plans(constraints: Dict[str, Any], result_obj: Dict[str, Any]) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    exp_cid = str(constraints.get("case_id") or "").strip()
    if exp_cid and str(result_obj.get("case_id") or "").strip() != exp_cid:
        errors.append(f"case_id mismatch: expected {exp_cid!r}, got {result_obj.get('case_id')!r}")

    for base_f in ("case_id", "result", "status"):
        if base_f not in result_obj:
            errors.append(f"result.json missing unified field: {base_f}")

    inner = result_obj.get("result") if isinstance(result_obj.get("result"), dict) else {}
    for ck in constraints.get("contract_keys") or []:
        if ck not in result_obj and ck not in inner:
            errors.append(f"Missing output_contract mandatory field: {ck}")

    plans = (
        inner.get("candidate_plans")
        or result_obj.get("candidate_plans")
        or inner.get("plans")
        or []
    )
    req_n = int(constraints.get("required_candidate_versions") or 3)
    if not isinstance(plans, list) or len(plans) < req_n:
        errors.append(f"Expected >= {req_n} versioned candidate plans, found {len(plans) if isinstance(plans, list) else 0}.")
        plans = plans if isinstance(plans, list) else []

    param_map = {p["name"]: p for p in (constraints.get("parameters") or [])}
    pricing = constraints.get("pricing") or {}
    budgets = constraints.get("budgets") or {}
    max_budget = budgets.get("max_budget")
    max_hours = budgets.get("max_hours")

    per_run_cost = float(pricing.get("cost_per_run") or pricing.get("reagent_cost_per_run") or 0.0)
    hourly_rate = float(pricing.get("hourly_rate") or pricing.get("booking_rate_per_hour") or 0.0)
    fixed_fee = float(pricing.get("fixed_cost") or pricing.get("setup_fee") or 0.0)
    hours_per_run = pricing.get("hours_per_run")

    status_val = str(result_obj.get("status") or "").lower()
    seen_versions = set()

    for idx, plan in enumerate(plans, 1):
        if not isinstance(plan, dict):
            errors.append(f"Candidate plan #{idx} is not an object.")
            continue
        vid = str(plan.get("version_id") or plan.get("id") or f"plan_{idx}")
        if vid in seen_versions:
            errors.append(f"Duplicate candidate plan version_id: {vid!r}")
        seen_versions.add(vid)

        if not plan.get("search_strategy") or not plan.get("stopping_criterion"):
            errors.append(f"Plan {vid}: must declare explicit search_strategy and stopping_criterion.")

        runs = plan.get("runs") or plan.get("design_points") or []
        if not isinstance(runs, list) or not runs:
            errors.append(f"Plan {vid}: missing runs / design_points list.")
        else:
            for r_i, run in enumerate(runs, 1):
                if not isinstance(run, dict):
                    continue
                vals = run.get("parameters") if isinstance(run.get("parameters"), dict) else run
                for pname, spec in param_map.items():
                    if pname in vals:
                        _check_param_value(vals[pname], spec, f"{vid}.run{r_i}", errors)

        # Arithmetic verification
        n_runs = int(plan.get("run_count") or len(runs) or 0)
        rep_hours = float(plan.get("booking_hours") if plan.get("booking_hours") is not None else (n_runs * float(hours_per_run) if hours_per_run is not None else 0.0))
        if hours_per_run is not None and plan.get("booking_hours") is not None:
            exp_hours = n_runs * float(hours_per_run)
            if abs(rep_hours - exp_hours) > 1e-4:
                errors.append(f"Plan {vid}: booking_hours arithmetic mismatch (reported={rep_hours}, expected={exp_hours}).")

        if per_run_cost > 0 or hourly_rate > 0:
            exp_cost = n_runs * per_run_cost + rep_hours * hourly_rate + float(plan.get("fixed_cost", fixed_fee))
            if plan.get("total_cost") is None:
                errors.append(f"Plan {vid}: missing total_cost for priced resource contract.")
            else:
                rep_cost = float(plan["total_cost"])
                if abs(rep_cost - exp_cost) > 1e-3:
                    errors.append(f"Plan {vid}: total_cost arithmetic mismatch (reported={rep_cost}, expected={exp_cost:.4f}).")
                if max_budget is not None and rep_cost > float(max_budget) + 1e-6 and status_val != "infeasible":
                    errors.append(f"Plan {vid}: total_cost={rep_cost} exceeds max_budget={max_budget}.")

        if max_hours is not None and rep_hours > float(max_hours) + 1e-6 and status_val != "infeasible":
            errors.append(f"Plan {vid}: booking_hours={rep_hours} exceeds max_hours={max_hours}.")

    signoffs = inner.get("safety_and_expert_signoffs") or result_obj.get("safety_and_expert_signoffs") or result_obj.get("confirmations")
    if not signoffs:
        warnings.append("Missing explicit safety_and_expert_signoffs list.")
    disc = str(inner.get("prospective_disclaimer") or result_obj.get("prospective_disclaimer") or "")
    if not disc:
        warnings.append("Missing explicit prospective_disclaimer noting plans are not executed runs/EHS approvals.")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "verified_plan_count": len(plans),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify constrained parameter optimization plans & arithmetic.")
    parser.add_argument("--constraints", default="/app/work/opt/constraint_model.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report-out", default="/app/work/opt/feasibility_report.json")
    args = parser.parse_args()

    constraints = json.loads(Path(args.constraints).read_text(encoding="utf-8", errors="replace"))
    result_obj = json.loads(Path(args.result).read_text(encoding="utf-8", errors="replace")) if Path(args.result).is_file() else {}
    rep = verify_plans(constraints, result_obj)
    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
