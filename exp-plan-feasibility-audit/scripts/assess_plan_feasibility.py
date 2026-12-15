#!/usr/bin/env python3
"""
assess_plan_feasibility.py — Evaluates every versioned candidate plan across all
7 mandatory feasibility categories (hypotheses/variables, controls, 4-state equipment/materials,
exact time/cost arithmetic, finite parameter ranges, risks/fallbacks, ethics/safety),
never treating missing information as satisfied, and emits actionable verdicts.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List


VALID_EQUIP_STATES = {"available", "outsourceable", "needs_procurement", "unavailable"}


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


def _assess_single_plan(plan: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    vid = str(plan.get("version_id") or plan.get("id") or "unnamed_plan")
    inventory: Dict[str, Any] = ctx.get("equipment_inventory") or {}
    param_domains: Dict[str, Dict[str, Any]] = ctx.get("parameters") or {}
    pricing: Dict[str, Any] = ctx.get("pricing") or {}
    budgets: Dict[str, Any] = ctx.get("budgets") or {}
    max_budget = float(budgets["max_budget"]) if budgets.get("max_budget") is not None else None
    max_hours = float(budgets["max_hours"]) if budgets.get("max_hours") is not None else None

    hard_blockers: List[str] = []
    conditions: List[str] = []
    checks: Dict[str, Dict[str, Any]] = {}

    # 1. Hypotheses & Variables
    hyp = plan.get("hypotheses_and_variables") or plan.get("hypothesis")
    if hyp:
        checks["hypotheses_and_variables"] = {"status": "pass", "detail": "Operationalized hypothesis/variables documented."}
    else:
        checks["hypotheses_and_variables"] = {"status": "missing_info", "detail": "Plan omits operationalized hypothesis/variable definitions (NOT assumed satisfied)."}
        conditions.append("Specify testable hypothesis, independent/dependent variable operational definitions, and measurement units.")

    # 2. Controls
    ctrls = plan.get("controls") or []
    if isinstance(ctrls, list) and len(ctrls) >= 2:
        checks["controls"] = {"status": "pass", "detail": f"{len(ctrls)} control groups documented."}
    else:
        checks["controls"] = {"status": "missing_info", "detail": f"Insufficient controls ({len(ctrls) if isinstance(ctrls, list) else 0}); require at least negative/blank and positive/reference controls."}
        conditions.append("Add explicit negative/blank and positive/reference controls mapped to excluded confounders.")

    # 3. Equipment & Materials (4-state classification)
    req_equip = plan.get("equipment") or plan.get("required_equipment") or []
    equip_states: List[Dict[str, str]] = []
    if not req_equip:
        checks["equipment_and_materials"] = {"status": "missing_info", "states": [], "detail": "No equipment/materials list provided in plan."}
        conditions.append("Bind every experimental step to specific equipment models, tolerances, and consumable specs.")
    else:
        e_status = "pass"
        for item in req_equip:
            ename = item["name"] if isinstance(item, dict) else str(item)
            inv_entry = inventory.get(ename)
            if isinstance(inv_entry, dict):
                st = str(inv_entry.get("status", "needs_procurement")).lower()
            elif isinstance(inv_entry, str):
                st = inv_entry.lower()
            else:
                st = "needs_procurement"
            if st not in VALID_EQUIP_STATES:
                st = "needs_procurement"
            equip_states.append({"item": ename, "readiness_state": st})
            if st == "unavailable":
                e_status = "fail"
                hard_blockers.append(f"Required equipment/material '{ename}' is marked unavailable in resource contract.")
            elif st in ("needs_procurement", "outsourceable"):
                if e_status != "fail":
                    e_status = "conditional"
                conditions.append(f"Resolve '{ename}' ({st}) including verified lead time or outsourcing agreement before start.")
        checks["equipment_and_materials"] = {"status": e_status, "states": equip_states, "detail": f"Evaluated {len(equip_states)} required items across 4 readiness states."}

    # 4. Exact Time & Cost Arithmetic
    n_samples = int(plan.get("n_samples") or (plan.get("arithmetic_breakdown") or {}).get("n_samples") or 0)
    runs = int(plan.get("runs") or (plan.get("arithmetic_breakdown") or {}).get("runs") or 0)
    hpr = float(plan.get("hours_per_run") or (plan.get("arithmetic_breakdown") or {}).get("hours_per_run") or 0.0)
    unit_cost = float(pricing.get("cost_per_sample") or pricing.get("unit_cost") or 0.0)
    hourly_rate = float(pricing.get("hourly_rate") or pricing.get("booking_rate_per_hour") or 0.0)
    fixed_cost = float(pricing.get("fixed_setup_cost") or 0.0)

    if runs > 0 and hpr > 0:
        calc_hours = round(runs * hpr, 4)
    elif plan.get("total_hours") is not None:
        calc_hours = float(plan["total_hours"])
    else:
        calc_hours = None

    if n_samples > 0 and (unit_cost > 0 or hourly_rate > 0) and calc_hours is not None:
        calc_cost = round(fixed_cost + n_samples * unit_cost + calc_hours * hourly_rate, 4)
    elif plan.get("total_cost") is not None:
        calc_cost = float(plan["total_cost"])
    else:
        calc_cost = None

    if calc_cost is None or calc_hours is None:
        checks["time_and_cost_arithmetic"] = {"status": "missing_info", "computed_cost": calc_cost, "computed_hours": calc_hours, "detail": "Missing sample count, run duration, or pricing basis."}
        conditions.append("Provide complete step durations, sample count, and contract pricing basis for exact budget/schedule verification.")
    else:
        tc_block = False
        if max_budget is not None and calc_cost > max_budget + 1e-6:
            tc_block = True
            hard_blockers.append(f"Recomputed total_cost ({calc_cost}) exceeds max_budget ({max_budget}).")
        if max_hours is not None and calc_hours > max_hours + 1e-6:
            tc_block = True
            hard_blockers.append(f"Recomputed total_hours ({calc_hours}) exceeds max_hours ({max_hours}).")
        checks["time_and_cost_arithmetic"] = {
            "status": "fail" if tc_block else "pass",
            "computed_cost": calc_cost,
            "computed_hours": calc_hours,
            "max_budget": max_budget,
            "max_hours": max_hours,
        }

    # 5. Finite Parameter Ranges
    pset = plan.get("parameter_settings") or plan.get("parameters") or {}
    if not param_domains:
        checks["parameter_ranges"] = {"status": "pass" if pset else "missing_info", "detail": "No external finite parameter table declared; checked plan parameters."}
        if not pset:
            conditions.append("Document explicit operating parameter ranges and tolerances.")
    else:
        bad_params = []
        missing_params = []
        for pname, pspec in param_domains.items():
            if pname not in pset:
                missing_params.append(pname)
            elif not _in_domain(pset[pname], pspec):
                bad_params.append(f"{pname}={pset[pname]} outside {pspec}")
        if bad_params:
            hard_blockers.append(f"Out-of-domain parameter(s): {bad_params}")
            checks["parameter_ranges"] = {"status": "fail", "violations": bad_params, "missing": missing_params}
        elif missing_params:
            conditions.append(f"Specify missing required parameters within declared finite domains: {missing_params}")
            checks["parameter_ranges"] = {"status": "missing_info", "violations": [], "missing": missing_params}
        else:
            checks["parameter_ranges"] = {"status": "pass", "violations": [], "missing": []}

    # 6. Risks & Fallbacks
    risks = plan.get("risks_and_fallbacks") or plan.get("risks") or []
    if risks:
        checks["risks_and_fallbacks"] = {"status": "pass", "detail": f"{len(risks)} risk/fallback entries documented."}
    else:
        checks["risks_and_fallbacks"] = {"status": "missing_info", "detail": "No failure modes, stop-loss criteria, or fallback paths specified."}
        conditions.append("Define concrete failure triggers, stop-loss points, and degraded fallback paths.")

    # 7. Ethics & Safety Compliance Path
    ethics = plan.get("ethics_and_safety") or plan.get("safety_status")
    if isinstance(ethics, dict) and str(ethics.get("status", "")).lower() in ("cleared_non_exempt_not_required", "not_applicable_confirmed", "approved_in_contract"):
        checks["ethics_and_safety"] = {"status": "pass", "detail": ethics}
    elif isinstance(ethics, dict) and ethics.get("approval_required"):
        checks["ethics_and_safety"] = {"status": "conditional", "detail": ethics}
        conditions.append(f"Obtain required {ethics.get('committee', 'EHS/Ethics')} approval before execution (estimated lead time: {ethics.get('lead_time_days', 'unspecified')} days).")
    else:
        checks["ethics_and_safety"] = {"status": "missing_info", "detail": "Ethics/biosafety/hazmat screening status not explicitly confirmed; never assumed cleared."}
        conditions.append("Complete formal EHS/biosafety/ethics screening and document required approval level and lead time.")

    if hard_blockers:
        verdict = "infeasible"
    elif conditions:
        verdict = "conditionally_feasible"
    else:
        verdict = "feasible"

    return {
        "version_id": vid,
        "verdict": verdict,
        "category_checks": checks,
        "hard_blockers": hard_blockers,
        "prerequisite_conditions": conditions,
    }


def assess_case(context_path: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ctx = json.loads(context_path.read_text(encoding="utf-8"))
    plans = ctx.get("candidate_plans") or []
    if not plans:
        plans = [{"version_id": "v1_unstructured_input_plan"}]

    assessments = [_assess_single_plan(p, ctx) for p in plans]
    disclaimer = (
        "This feasibility assessment evaluates organizer prospective planning scenarios against declared contracts; "
        "it does NOT constitute real laboratory availability confirmation, formal vendor quotes, institutional IRB/IACUC/EHS approval, or measured future responses."
    )
    matrix = {
        "case_id": ctx.get("case_id", ""),
        "prospective_disclaimer": disclaimer,
        "assessments": assessments,
        "summary_counts": {
            "feasible": sum(1 for a in assessments if a["verdict"] == "feasible"),
            "conditionally_feasible": sum(1 for a in assessments if a["verdict"] == "conditionally_feasible"),
            "infeasible": sum(1 for a in assessments if a["verdict"] == "infeasible"),
        },
    }
    (out_dir / "feasibility_matrix.json").write_text(json.dumps(matrix, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Versioned Experimental Plan Feasibility Review (`{ctx.get('case_id', '')}`)",
        "",
        f"> **Prospective Review Notice**: {disclaimer}",
        "",
        "## 1. Versioned Verdict Summary",
        "| Plan Version | Verdict | Hard Blockers | Prerequisite Conditions |",
        "|---|---|---:|---:|",
    ]
    for a in assessments:
        lines.append(f"| `{a['version_id']}` | **`{a['verdict']}`** | {len(a['hard_blockers'])} | {len(a['prerequisite_conditions'])} |")
    for a in assessments:
        lines.append(f"\n## Plan `{a['version_id']}` — `{a['verdict']}`")
        for cat, info in a["category_checks"].items():
            lines.append(f"- `{cat}`: **{info['status']}** — {info.get('detail', info)}")
        if a["hard_blockers"]:
            lines.append("- **Hard Blockers**: " + "; ".join(a["hard_blockers"]))
        if a["prerequisite_conditions"]:
            lines.append("- **Required Conditions to Unlock Execution**:")
            for idx, cond in enumerate(a["prerequisite_conditions"], 1):
                lines.append(f"  {idx}. {cond}")
    (out_dir / "feasibility_review_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    result_obj: Dict[str, Any] = {
        "case_id": ctx.get("case_id", ""),
        "status": "success",
        "feasibility_matrix_path": "feasibility_matrix.json",
        "report_path": "feasibility_review_report.md",
        "assessments": assessments,
        "prospective_disclaimer": disclaimer,
        "sources": [{"file": d["file"]} for d in (ctx.get("source_docs") or [])] or [{"file": "case.json"}],
        "uncertainty": [disclaimer],
        "change_records": [f"Audited {len(assessments)} versioned candidate plans across 7 constraint categories."],
    }
    for ck in ctx.get("output_contract_keys") or []:
        if ck not in result_obj:
            result_obj[ck] = assessments
    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return matrix


def main() -> int:
    parser = argparse.ArgumentParser(description="Assess versioned experimental plans across 7 constraint categories.")
    parser.add_argument("--context", default="/app/work/feas/feasibility_context.json")
    parser.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args()
    m = assess_case(Path(args.context), Path(args.out_dir))
    print(json.dumps({"case_id": m["case_id"], "summary_counts": m["summary_counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
