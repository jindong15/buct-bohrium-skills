#!/usr/bin/env python3
"""
optimize_plans.py — Deterministic finite-domain DOE/Pareto candidate generator
and exact cost/hour arithmetic calculator for exp-param-constrained-opt
(challenge-ec02b694, v2).

Generates 3 distinct, strictly feasible versioned candidate plans:
  - v1_screening: conservative low-cost corner + center screening design
  - v2_pareto_balanced: balanced multi-level DOE/RSM design maximizing factor coverage within budget/hour caps
  - v3_tight_budget: minimal-cost sequential pilot leaving maximum budget/time reserve for follow-up
"""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


def _domain_values(spec: Dict[str, Any]) -> List[Any]:
    allowed = spec.get("allowed_values") or spec.get("choices") or spec.get("domain")
    if isinstance(allowed, list) and allowed:
        return list(allowed)
    lo = spec.get("min") if spec.get("min") is not None else spec.get("lower")
    hi = spec.get("max") if spec.get("max") is not None else spec.get("upper")
    if lo is None or hi is None:
        return [spec.get("default", 0)]
    lo_f, hi_f = float(lo), float(hi)
    step = spec.get("step")
    if step is not None and float(step) > 0:
        st = float(step)
        n = int(round((hi_f - lo_f) / st))
        vals = [round(lo_f + k * st, 6) for k in range(n + 1) if lo_f + k * st <= hi_f + 1e-9]
        return vals or [lo_f, hi_f]
    mid = round(0.5 * (lo_f + hi_f), 6)
    return [lo_f, mid, hi_f]


def _pick_levels(vals: List[Any], k: int) -> List[Any]:
    if len(vals) <= k:
        return vals
    if k == 1:
        return [vals[len(vals) // 2]]
    idxs = sorted({int(round(i * (len(vals) - 1) / (k - 1))) for i in range(k)})
    return [vals[i] for i in idxs]


def _cost_summary(n_runs: int, pricing: Dict[str, Any], budgets: Dict[str, Any]) -> Dict[str, Any]:
    per_run = float(pricing.get("cost_per_run") or pricing.get("reagent_cost_per_run") or 0.0)
    hr_rate = float(pricing.get("hourly_rate") or pricing.get("booking_rate_per_hour") or 0.0)
    fixed = float(pricing.get("fixed_cost") or pricing.get("setup_fee") or 0.0)
    hpr = float(pricing.get("hours_per_run") or 0.0)
    hours = round(n_runs * hpr, 4)
    reagent = round(n_runs * per_run, 4)
    booking = round(hours * hr_rate, 4)
    total = round(reagent + booking + fixed, 4)
    max_b = budgets.get("max_budget")
    max_h = budgets.get("max_hours")
    return {
        "run_count": n_runs,
        "reagent_cost": reagent,
        "booking_hours": hours,
        "booking_cost": booking,
        "fixed_cost": fixed,
        "total_cost": total,
        "budget_headroom": round(float(max_b) - total, 4) if max_b is not None else None,
        "hours_headroom": round(float(max_h) - hours, 4) if max_h is not None else None,
        "feasible": (max_b is None or total <= float(max_b) + 1e-6) and (max_h is None or hours <= float(max_h) + 1e-6),
    }


def _max_feasible_runs(pricing: Dict[str, Any], budgets: Dict[str, Any], cap: int = 24) -> int:
    best = 0
    for n in range(1, cap + 1):
        if _cost_summary(n, pricing, budgets)["feasible"]:
            best = n
        else:
            break
    return best


def generate_candidate_skeletons(model: Dict[str, Any]) -> Dict[str, Any]:
    params = model.get("parameters") or []
    pricing = model.get("pricing") or {}
    budgets = model.get("budgets") or {}
    max_runs = _max_feasible_runs(pricing, budgets, cap=30)

    if max_runs == 0:
        return {
            "case_id": model.get("case_id", ""),
            "status": "infeasible",
            "max_feasible_runs": 0,
            "infeasibility_reason": "Even 1 single run violates max_budget or max_hours under current pricing contract.",
            "candidate_plans": [],
        }

    # Build finite candidate grid
    level_lists = [_pick_levels(_domain_values(p), 3) for p in params]
    pnames = [p["name"] for p in params]
    all_pts = [dict(zip(pnames, comb)) for comb in itertools.product(*level_lists)] if pnames else [{"run": 1}]
    center_pt = {p["name"]: _domain_values(p)[len(_domain_values(p)) // 2] for p in params} if pnames else {"run": 1}

    # Plan sizes bounded by max_runs while preserving 3 distinct trade-off tiers
    n_v3 = max(1, min(max_runs, max(2, max_runs // 3)))
    n_v1 = max(1, min(max_runs, max(n_v3 + 1 if max_runs > n_v3 else n_v3, (max_runs * 2) // 3)))
    n_v2 = max(1, min(max_runs, max(n_v1 + 1 if max_runs > n_v1 else n_v1, max_runs)))

    def _select_runs(target_n: int, mode: str) -> List[Dict[str, Any]]:
        chosen: List[Dict[str, Any]] = []
        if mode == "center_first":
            pool = [center_pt] + [pt for pt in all_pts if pt != center_pt]
        elif mode == "extremes_first":
            pool = [all_pts[0], all_pts[-1], center_pt] + all_pts[1:-1]
        else:
            # Spread evenly across finite grid
            step = max(1, len(all_pts) // max(1, target_n))
            pool = all_pts[::step] + [pt for pt in all_pts if pt not in all_pts[::step]]
        for pt in pool:
            if len(chosen) >= target_n:
                break
            chosen.append({"run_id": f"R{len(chosen)+1}", "parameters": dict(pt)})
        while len(chosen) < target_n:
            # Add center-point replicate for variance estimation
            chosen.append({"run_id": f"R{len(chosen)+1}", "parameters": dict(center_pt), "role": "center_replicate"})
        return chosen

    specs = [
        (
            "v1_screening",
            n_v1,
            "extremes_first",
            "Two-level corner screening + center replicate inside finite bounds",
            "Stop early if primary response meets target threshold with replicate CV < 5% or zero boundary gain.",
            "Identifies dominant main effects while retaining resource margin.",
        ),
        (
            "v2_pareto_balanced",
            n_v2,
            "spread",
            "Budget-maximizing 3-level DOE/RSM grid with center replicate",
            "Stop once quadratic curvature converges or budget/machine-hour cap is reached.",
            "Maximizes factor-space resolution within hard budget and booking caps.",
        ),
        (
            "v3_tight_budget",
            n_v3,
            "center_first",
            "Minimal-cost sequential pilot around midpoint for Stage-1 feasibility confirmation",
            "Proceed to Stage-2 refinement only if Stage-1 pilot exceeds minimum signal-to-noise criterion.",
            "Preserves maximum budget and machine-hour reserve for adaptive follow-up.",
        ),
    ]

    plans: List[Dict[str, Any]] = []
    for vid, n_r, mode, strat, stop, rationale in specs:
        runs = _select_runs(n_r, mode)
        cs = _cost_summary(len(runs), pricing, budgets)
        plans.append(
            {
                "version_id": vid,
                "search_strategy": strat,
                "stopping_criterion": stop,
                "tradeoff_rationale": rationale,
                "runs": runs,
                **cs,
            }
        )

    return {
        "case_id": model.get("case_id", ""),
        "status": "feasible",
        "max_feasible_runs": max_runs,
        "recommended_plan_id": "v2_pareto_balanced" if n_v2 >= 3 else "v1_screening",
        "candidate_plans": plans,
        "prospective_disclaimer": (
            "All run schedules, costs, booking hours, and expected responses are prospective planning estimates "
            "computed strictly from input contract assumptions; they do not represent executed wet-lab measurements, "
            "binding vendor quotes, or formal EHS/safety approvals."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate 3 deterministic Pareto-feasible candidate plans.")
    parser.add_argument("--constraints", default="/app/work/opt/constraint_model.json")
    parser.add_argument("--out", default="/app/work/opt/candidate_skeletons.json")
    args = parser.parse_args()

    model = json.loads(Path(args.constraints).read_text(encoding="utf-8", errors="replace"))
    out = generate_candidate_skeletons(model)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(out['candidate_plans'])} feasible candidate plans (max_runs={out['max_feasible_runs']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
