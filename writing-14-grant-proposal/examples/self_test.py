#!/usr/bin/env python3
"""Zero-dependency self-test for writing-14-grant-proposal."""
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
            "case_id": "self-test-w14",
            "output_contract": {"required_fields": ["proposal_text", "alignment_matrix", "missing_applicant_evidence"]},
        }), encoding="utf-8")
        (in_dir / "organizer-workorder.json").write_text(json.dumps({"duration_months": 36, "note": "External papers only; applicant evidence missing."}), encoding="utf-8")
        (in_dir / "refs.bib").write_text("@article{liu2024,\n  author = {Liu, Ming},\n  title = {Catalyst Stability},\n  year = {2024}\n}\n", encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "grant_proposal_toolkit.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out-dir", str(work)])
        assert (work / "grant_digest.md").is_file()

        good = {
            "proposal_text": "立项依据：针对现有催化剂寿命受限问题 [@liu2024]，本项目拟开展界面稳定性机制研究（拟开展），区别于文献的静态表征，提出原位谱学耦合动力学建模方案。",
            "seven_elements": {
                "rationale": "Addresses lifetime bottleneck in @liu2024.",
                "scientific_questions": ["Q1: How does interfacial reconstruction govern decay?"],
                "objectives": ["G1: Quantify reconstruction kinetics under operating bias."],
                "innovations": ["Coupled operando spectroscopy + kinetic model vs static ex-situ methods in @liu2024."],
                "technical_route": ["R1: Operando Raman -> kinetic fitting -> validation."],
                "foundation_feasibility": "External prior work [@liu2024] confirms feasibility; applicant lab preliminary data not provided in /input.",
                "deliverables_schedule": ["M1 (Year 1-3): Verified kinetic model + stability benchmark."],
            },
            "alignment_matrix": [{
                "goal_id": "G1", "objective": "Quantify kinetics", "content": "Operando tracking",
                "route_step": "Raman + modeling", "fallback_plan": "Use ex-situ quenched snapshots if S/N is low",
                "metric": "R^2 >= 0.90 across 3 bias regimes", "status_tag": "proposed",
            }],
            "missing_applicant_evidence": ["Applicant preliminary data and lab instrument inventory not supplied in /input."],
        }
        (work / "good.json").write_text(json.dumps(good, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w14", "status": "partial",
            "proposal_text": good["proposal_text"], "alignment_matrix": good["alignment_matrix"],
            "missing_applicant_evidence": good["missing_applicant_evidence"],
            "sources": [{"file": "refs.bib"}, {"file": "organizer-workorder.json"}],
            "uncertainty": good["missing_applicant_evidence"], "change_records": [{"action": "7_element_aligned"}],
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "grant_proposal_toolkit.py"), "--mode", "verify", "--index", str(work / "grant_index.json"),
             "--bundle", str(work / "good.json"), "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=0)

        # Negative test: hype cliché '国际领先' + broken alignment row
        bad = json.loads(json.dumps(good))
        bad["proposal_text"] += " 本项目达到国际领先水平，填补国内外空白。"
        bad["alignment_matrix"][0]["metric"] = ""
        (work / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "grant_proposal_toolkit.py"), "--mode", "verify", "--index", str(work / "grant_index.json"), "--bundle", str(work / "bad.json")], expect=1)

    print("ALL WRITING-14 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
