#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for review-method-stats-audit."""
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
            "case_id": "self-test-9e7302fd",
            "output_contract": {"required_fields": ["case_id", "findings", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")
        (in_dir / "paper.md").write_text(
            "# Methods\n\nWe enrolled N = 100 patients divided into treatment (n = 45) and control (n = 50). "
            "Baseline and 4-week paired measurements were compared using an unpaired Student's t-test (p < 0.05).\n\n"
            "# Results\n\nNo power calculation justification was reported in the protocol.",
            encoding="utf-8",
        )
        (in_dir / "tables.json").write_text(json.dumps({
            "tables": [{"table_id": "T01", "rows": [["Group", "Events"], ["Treatment", "12/45 (40.0%)"]]}]
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "extract_method_stats.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        digest = (work / "audit_digest.md").read_text(encoding="utf-8")
        inv = json.loads((work / "stats_inventory.json").read_text(encoding="utf-8"))
        assert "self-test-9e7302fd" in digest and "Arithmetic alerts" in digest and len(digest.encode("utf-8")) <= 3000
        assert any("T01-R2" in a for a in inv["arithmetic_alerts"]), f"Missing table alert: {inv['arithmetic_alerts']}"
        assert inv["method_alerts"], "Expected advisory method_alerts for paired + unpaired t-test"
        assert "paper.md" in (inv.get("source_hashes") or {})

        good = {
            "case_id": "self-test-9e7302fd",
            "facet_summary": {
                "study_design": {"status": "no_defect_verified", "notes": "Pre-post observational comparison verified"},
                "variable_definitions": {"status": "no_defect_verified", "notes": "Group definitions consistent"},
                "statistical_methods": {"status": "defects_found", "notes": "Unpaired t-test on paired measurements (M2)"},
                "sample_size_power": {"status": "defects_found", "notes": "N sum mismatch (M1) and missing power (M3)"},
                "results_reporting": {"status": "defects_found", "notes": "Table T01 percentage error (M4)"},
            },
            "findings": [
                {
                    "issue_id": "M1",
                    "location": "P002-S01",
                    "verbatim_quote": "We enrolled N = 100 patients divided into treatment (n = 45) and control (n = 50).",
                    "facet": "sample_size_power",
                    "category": "factual_error",
                    "severity": "critical",
                    "rationale": "Subgroup counts (45 + 50 = 95) do not sum to N = 100 without explaining 5 excluded/lost subjects.",
                    "actionable_fix": "Account for the missing 5 patients in a participant flow sentence or correct N in P002-S01.",
                },
                {
                    "issue_id": "M2",
                    "location": "P002-S02",
                    "verbatim_quote": "Baseline and 4-week paired measurements were compared using an unpaired Student's t-test (p < 0.05).",
                    "facet": "statistical_methods",
                    "category": "factual_error",
                    "severity": "major",
                    "rationale": "Unpaired t-test violates independence for pre-post paired measurements; exact p-value also omitted.",
                    "actionable_fix": "Re-analyze with paired t-test or Wilcoxon signed-rank test and report exact p-value + 95% CI.",
                },
                {
                    "issue_id": "M3",
                    "location": "P004-S01",
                    "verbatim_quote": "No power calculation justification was reported in the protocol.",
                    "facet": "sample_size_power",
                    "category": "insufficient_evidence",
                    "severity": "minor",
                    "rationale": "Sample size power justification was omitted rather than miscalculated.",
                    "actionable_fix": "State assumed effect size, alpha, and power for N = 100 in Methods P002.",
                },
                {
                    "issue_id": "M4",
                    "location": "T01",
                    "verbatim_quote": "12/45 (40.0%)",
                    "facet": "results_reporting",
                    "category": "factual_error",
                    "severity": "major",
                    "rationale": "12/45 equals 26.7%, contradicting the reported 40.0% in Table T01.",
                    "actionable_fix": "Verify numerator/denominator in Table T01 row 2 and update percentage to 26.7% if 12/45 is exact.",
                },
            ],
            "status": "success",
            "sources": [{"file": "paper.md", "sha256": inv["source_hashes"]["paper.md"]}],
            "uncertainty": [],
            "needs_human_review": [],
            "change_records": [],
        }
        (out / "result.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
        rep = json.loads(run([sys.executable, str(SCRIPTS / "verify_audit_report.py"),
                              "--doc", str(work / "anchored_document.json"), "--result", str(out / "result.json"),
                              "--case", str(in_dir / "case.json")], expect=0).stdout)
        assert rep["warning_count"] == 0, f"Unexpected warnings: {rep['warnings']}"

        # Negative test: fabricated quote must fail rc=1
        bad = dict(good)
        bad["findings"] = [{
            "issue_id": "BAD1", "location": "P02-S01",
            "verbatim_quote": "Nonexistent sentence fabricated from thin air.",
            "category": "factual_error", "severity": "major", "actionable_fix": "建议改进",
        }]
        (work / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_audit_report.py"),
             "--doc", str(work / "anchored_document.json"), "--result", str(work / "bad.json"),
             "--case", str(in_dir / "case.json")], expect=1)

    print("ALL METHOD-STATS-AUDIT SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
