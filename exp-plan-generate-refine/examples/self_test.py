#!/usr/bin/env python3
"""Zero-dependency positive & negative self-test for exp-plan-generate-refine."""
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
            "case_id": "self-test-exp-cf1995b5",
            "objective": "Optimize catalyst calcination temperature and pH for dye degradation.",
            "required_candidate_versions": 3,
            "parameters": [
                {"name": "temp_C", "values": [300, 450, 600]},
                {"name": "pH", "min": 4.0, "max": 9.0, "step": 0.5},
            ],
            "pricing": {"cost_per_sample": 15.0, "hourly_rate": 40.0, "fixed_setup_cost": 50.0},
            "budgets": {"max_budget": 500.0, "max_hours": 8.0},
            "output_contract": {"required_fields": ["case_id", "candidate_plans", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "inspect_plan_case.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        run([sys.executable, str(SCRIPTS / "generate_versioned_plans.py"), "--context", str(work / "plan_context.json"), "--out-dir", str(out)])
        run([
            sys.executable, str(SCRIPTS / "verify_versioned_plans.py"),
            "--context", str(work / "plan_context.json"),
            "--plans", str(out / "versioned_plans.json"),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=0)

        # Negative test: inject out-of-domain temperature (999) and over-budget cost -> MUST fail rc=1
        bad = json.loads((out / "versioned_plans.json").read_text(encoding="utf-8"))
        bad["candidate_plans"][0]["parameter_settings"]["temp_C"] = 999
        bad["candidate_plans"][0]["total_cost"] = 9999.0
        bad_p = work / "bad_plans.json"
        bad_p.write_text(json.dumps(bad), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "verify_versioned_plans.py"),
            "--context", str(work / "plan_context.json"),
            "--plans", str(bad_p),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=1)

    print("ALL EXP-PLAN-GENERATE-REFINE SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
