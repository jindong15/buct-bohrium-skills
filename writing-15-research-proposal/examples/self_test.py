#!/usr/bin/env python3
"""Zero-dependency self-test for writing-15-research-proposal."""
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
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\n{p.stdout}\n{p.stderr}")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, work, out = root / "in", root / "work", root / "out"
        in_dir.mkdir(); work.mkdir(); out.mkdir()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-w15",
            "constraints": "Complete within 18 months.",
            "output_contract": {"required_fields": ["proposal_text", "milestones", "risk_register"]},
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "proposal_planner_toolkit.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out-dir", str(work)])
        idx = json.loads((work / "proposal_index.json").read_text(encoding="utf-8"))
        assert idx["detected_duration_months"] == 18

        good = {
            "proposal_text": "开题报告：基于已有文献缺口，提出可证伪研究问题 Q1，并在 18 个月周期内完成数据采集、模型验证与论文交付。",
            "max_duration_months": 18,
            "research_questions": ["Q1: Does dual-layer coating reduce fouling rate by >=20% under 2 bar?"],
            "objectives": ["O1: Synthesize and benchmark coated membranes across 3 feed streams."],
            "technical_route": ["Step 1: Coating synthesis -> Step 2: 2-bar flux test -> Step 3: Statistical validation."],
            "expected_deliverables": ["1 benchmark dataset + 1 manuscript"],
            "milestones": [
                {"id": "M1", "title": "Synthesis", "start_month": 1, "end_month": 6, "depends_on": [], "deliverable": "Coated batch"},
                {"id": "M2", "title": "Testing", "start_month": 7, "end_month": 18, "depends_on": ["M1"], "deliverable": "Final report"},
            ],
            "risk_register": [
                {"category": "data", "risk": "Low flux S/N", "trigger_signal": "CV > 15% at Month 8", "impact": "Delays M2 by 2 months", "fallback_plan": "Increase replicate count from 3 to 5", "decision_point": "Month 9 review"},
            ],
        }
        (work / "good.json").write_text(json.dumps(good, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w15", "status": "success",
            "proposal_text": good["proposal_text"], "milestones": good["milestones"], "risk_register": good["risk_register"],
            "sources": [{"file": "case.json"}], "uncertainty": [], "change_records": [{"action": "schedule_verified"}],
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "proposal_planner_toolkit.py"), "--mode", "verify", "--index", str(work / "proposal_index.json"),
             "--bundle", str(work / "good.json"), "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=0)

        # Negative test: over-duration milestone (month 24 > 18) + cyclic dependency + missing fallback
        bad = json.loads(json.dumps(good))
        bad["milestones"][1]["end_month"] = 24
        bad["milestones"][0]["depends_on"] = ["M2"]
        bad["risk_register"][0]["fallback_plan"] = ""
        (work / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "proposal_planner_toolkit.py"), "--mode", "verify", "--index", str(work / "proposal_index.json"), "--bundle", str(work / "bad.json")], expect=1)

    print("ALL WRITING-15 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
