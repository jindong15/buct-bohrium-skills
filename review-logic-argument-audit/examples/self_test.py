#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for review-logic-argument-audit."""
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
            "case_id": "self-test-16d4414d",
            "output_contract": {"required_fields": ["case_id", "findings", "cross_section_checks", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")
        (in_dir / "manuscript.md").write_text(
            "# Introduction\n\nWe aim to test both efficacy and renal safety across 12 weeks.\n\n"
            "Previous studies [5] claimed that compound X directly improves GFR.\n\n"
            "# Methods\n\nThis was a cross-sectional observational survey.\n\n"
            "# Discussion\n\nTherefore, compound X causes long-term clinical remission.",
            encoding="utf-8",
        )

        run([sys.executable, str(SCRIPTS / "build_claim_evidence_map.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        digest = (work / "logic_digest.md").read_text(encoding="utf-8")
        assert "Protected `P002-S01`" in digest and len(digest.encode("utf-8")) <= 3000

        good = {
            "case_id": "self-test-16d4414d",
            "findings": [
                {
                    "sent_id": "P004-S01",
                    "section": "Discussion",
                    "verbatim_quote": "Therefore, compound X causes long-term clinical remission.",
                    "category": "factual_error",
                    "severity": "critical",
                    "rationale": "Cross-sectional observational design (P003-S01) cannot support causal remission claim.",
                    "actionable_fix": "Replace 'causes long-term clinical remission' in P004-S01 with 'is cross-sectionally associated with'.",
                },
                {
                    "sent_id": "P001-S01",
                    "section": "Introduction",
                    "verbatim_quote": "We aim to test both efficacy and renal safety across 12 weeks.",
                    "category": "insufficient_evidence",
                    "severity": "major",
                    "rationale": "Introduction commits to 12-week renal safety evaluation, which is omitted in Methods and Results.",
                    "actionable_fix": "Either report 12-week renal safety endpoints in Results or narrow P001-S01 to cross-sectional efficacy.",
                },
            ],
            "cross_section_checks": [{"check": "Intro_promises_vs_Results", "status": "gap_found"}],
            "status": "success",
            "sources": [{"file": "manuscript.md"}],
            "uncertainty": [],
            "change_records": [],
        }
        (out / "result.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_logic_audit.py"),
             "--map", str(work / "claim_evidence_map.json"), "--result", str(out / "result.json"),
             "--case", str(in_dir / "case.json")], expect=0)

        # Negative test: vague suggestion + chapter-only anchor MUST fail rc=1
        bad = dict(good)
        bad["findings"] = [{
            "sent_id": "Discussion",
            "verbatim_quote": "Therefore, compound X causes long-term clinical remission.",
            "category": "factual_error", "severity": "major",
            "actionable_fix": "建议加强逻辑",
        }]
        (work / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_logic_audit.py"),
             "--map", str(work / "claim_evidence_map.json"), "--result", str(work / "bad.json"),
             "--case", str(in_dir / "case.json")], expect=1)

    print("ALL LOGIC-ARGUMENT-AUDIT SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
