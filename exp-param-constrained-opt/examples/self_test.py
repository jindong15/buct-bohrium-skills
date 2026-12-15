#!/usr/bin/env python3
"""
self_test.py — Self-contained verification for exp-param-constrained-opt (challenge-ec02b694).
Verifies 3 versioned candidate plans pass deterministic parameter-bound and arithmetic
checks, while rejecting out-of-bounds temperature, budget overruns, and cost miscalculations.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import extract_constraints  # noqa: E402
import optimize_plans  # noqa: E402
import verify_feasible_plans  # noqa: E402


def test_feasible_3_plans_and_guards() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp, work = td / "input", td / "work"
        inp.mkdir()
        work.mkdir()

        case_data = {
            "case_id": "opt-test-01",
            "required_candidate_versions": 3,
            "parameters": [
                {"name": "temp_c", "min": 60, "max": 130, "step": 5, "unit": "C"},
                {"name": "loading_mol_pct", "min": 0.5, "max": 3.0, "step": 0.5, "unit": "mol%"},
                {"name": "solvent", "allowed_values": ["EtOH", "MeCN", "DMSO"]},
            ],
            "pricing": {"cost_per_run": 180.0, "hourly_rate": 250.0, "hours_per_run": 1.5, "fixed_cost": 300.0},
            "budgets": {"max_budget": 4500.0, "max_hours": 12.0},
            "output_contract": {"required_fields": ["candidate_plans", "recommended_plan_id"]},
        }
        (inp / "case.json").write_text(json.dumps(case_data), encoding="utf-8")
        (inp / "task.md").write_text("Propose 3 versioned candidate optimization plans under 4500 RMB and 12 h.\n", encoding="utf-8")

        cm = extract_constraints.extract_constraints(inp, work)
        assert len(cm["parameters"]) == 3

        # Verify deterministic Pareto skeleton generator produces 3 feasible verified plans!
        skel = optimize_plans.generate_candidate_skeletons(cm)
        assert skel["status"] == "feasible" and len(skel["candidate_plans"]) == 3
        skel_res = {
            "case_id": "opt-test-01",
            "result": {
                "recommended_plan_id": skel["recommended_plan_id"],
                "candidate_plans": skel["candidate_plans"],
                "safety_and_expert_signoffs": ["Confirm solvent boiling point"],
                "prospective_disclaimer": skel["prospective_disclaimer"],
            },
            "status": "success",
        }
        assert verify_feasible_plans.verify_plans(cm, skel_res)["passed"]

        def _make_plan(vid: str, n_runs: int, temp: float, strat: str) -> dict:
            hrs = n_runs * 1.5
            tot = n_runs * 180.0 + hrs * 250.0 + 300.0
            return {
                "version_id": vid,
                "search_strategy": strat,
                "stopping_criterion": "Stop when top conversion gain < 1.5% over 2 consecutive batches",
                "run_count": n_runs,
                "booking_hours": hrs,
                "fixed_cost": 300.0,
                "total_cost": tot,
                "runs": [{"temp_c": temp, "loading_mol_pct": 1.5, "solvent": "EtOH"} for _ in range(n_runs)],
            }

        good_res = {
            "case_id": "opt-test-01",
            "result": {
                "recommended_plan_id": "v2_pareto",
                "candidate_plans": [
                    _make_plan("v1_screening", 4, 80, "Fractional screening grid"),
                    _make_plan("v2_pareto", 6, 100, "Sequential Bayesian batch update"),
                    _make_plan("v3_refine", 7, 115, "Local fine step around optimum"),
                ],
                "safety_and_expert_signoffs": ["Confirm solvent boiling point & pressure relief valve before >100C run"],
                "prospective_disclaimer": "Prospective planning estimates under contract rates; not executed lab runs or EHS approval.",
            },
            "status": "success",
        }
        rep_ok = verify_feasible_plans.verify_plans(cm, good_res)
        assert rep_ok["passed"], f"Expected pass, got {rep_ok}"

        # Negative tests: out-of-bounds temp (145 > 130), bad total_cost arithmetic, budget overrun
        bad_res = json.loads(json.dumps(good_res))
        bad_res["result"]["candidate_plans"][0]["runs"][0]["temp_c"] = 145
        bad_res["result"]["candidate_plans"][1]["total_cost"] = 999.0
        bad_res["result"]["candidate_plans"][2] = _make_plan("v3_refine", 10, 115, "Over-budget sweep")
        rep_bad = verify_feasible_plans.verify_plans(cm, bad_res)
        assert not rep_bad["passed"]
        err_blob = "\n".join(rep_bad["errors"])
        assert "> max bound 130" in err_blob
        assert "arithmetic mismatch" in err_blob
        assert "exceeds max_budget" in err_blob

    print("PASS: exp-param-constrained-opt self_test verified 3-plan feasibility & arithmetic bounds.")


if __name__ == "__main__":
    test_feasible_3_plans_and_guards()
