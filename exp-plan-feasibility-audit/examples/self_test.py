#!/usr/bin/env python3
"""Zero-dependency positive & anti-rubber-stamp negative self-test for exp-plan-feasibility-audit."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, work, out = root / "in", root / "work", root / "out"
        in_dir.mkdir(); work.mkdir(); out.mkdir()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-feas-2e2c5820",
            "parameters": {"temp_C": {"values": [25, 37, 50]}},
            "pricing": {"cost_per_sample": 10.0, "hourly_rate": 30.0, "fixed_setup_cost": 20.0},
            "budgets": {"max_budget": 300.0, "max_hours": 6.0},
            "equipment_inventory": {"UV_Vis": "available", "HPLC": "needs_procurement", "TEM": "unavailable"},
            "candidate_plans": [
                {
                    "version_id": "v1_ready",
                    "hypotheses_and_variables": {"h1": "Absorbance increases with temp"},
                    "controls": ["blank", "positive_std"],
                    "equipment": ["UV_Vis"],
                    "n_samples": 10, "runs": 2, "hours_per_run": 1.5,
                    "parameter_settings": {"temp_C": 37},
                    "risks_and_fallbacks": ["Blank drift -> recalibrate"],
                    "ethics_and_safety": {"status": "not_applicable_confirmed"},
                },
                {
                    "version_id": "v2_conditional",
                    "hypotheses_and_variables": {"h1": "HPLC quantification"},
                    "controls": ["blank", "positive_std"],
                    "equipment": ["HPLC"],
                    "n_samples": 10, "runs": 2, "hours_per_run": 1.5,
                    "parameter_settings": {"temp_C": 50},
                    "risks_and_fallbacks": ["Column clog -> flush"],
                    "ethics_and_safety": {"approval_required": True, "committee": "EHS", "lead_time_days": 14},
                },
                {
                    "version_id": "v3_infeasible",
                    "hypotheses_and_variables": {"h1": "TEM imaging"},
                    "controls": ["blank"],
                    "equipment": ["TEM"],
                    "n_samples": 40, "runs": 5, "hours_per_run": 2.0,
                    "parameter_settings": {"temp_C": 999},
                    "risks_and_fallbacks": [],
                },
            ],
            "output_contract": {"required_fields": ["case_id", "assessments", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "inspect_feasibility_case.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        run([sys.executable, str(SCRIPTS / "assess_plan_feasibility.py"), "--context", str(work / "feasibility_context.json"), "--out-dir", str(out)])
        run([
            sys.executable, str(SCRIPTS / "audit_feasibility_review.py"),
            "--context", str(work / "feasibility_context.json"),
            "--matrix", str(out / "feasibility_matrix.json"),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=0)

        mat = json.loads((out / "feasibility_matrix.json").read_text(encoding="utf-8"))
        verdicts = {a["version_id"]: a["verdict"] for a in mat["assessments"]}
        assert verdicts == {"v1_ready": "feasible", "v2_conditional": "conditionally_feasible", "v3_infeasible": "infeasible"}, f"Unexpected verdicts: {verdicts}"

        # Negative test: rubber-stamp infeasible v3 as 'feasible' -> audit MUST fail rc=1
        mat["assessments"][2]["verdict"] = "feasible"
        bad_m = work / "bad_matrix.json"
        bad_m.write_text(json.dumps(mat), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "audit_feasibility_review.py"),
            "--context", str(work / "feasibility_context.json"),
            "--matrix", str(bad_m),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=1)

    print("ALL EXP-PLAN-FEASIBILITY-AUDIT SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
