#!/usr/bin/env python3
"""Zero-dependency self-test for writing-10-results-discussion."""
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
            "case_id": "self-test-w10",
            "output_contract": {"required_fields": ["results_text", "discussion_text", "data_to_text_map"]},
        }), encoding="utf-8")
        (in_dir / "stats.csv").write_text(
            "Group,Mean_Response_ms,SD,p_vs_control\nControl,42.5,3.1,1.0\nTreated,61.8,4.2,0.008\nPlacebo_Low,44.1,3.5,0.41\n",
            encoding="utf-8",
        )
        (in_dir / "refs.bib").write_text(
            "@article{chen2023,\n  author = {Chen, Wei},\n  title = {Membrane Dynamics},\n  year = {2023}\n}\n",
            encoding="utf-8",
        )

        run([sys.executable, str(SCRIPTS / "results_discussion_toolkit.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out-dir", str(work)])
        assert (work / "results_digest.md").is_file()

        good = {
            "results_text": (
                "The Treated group exhibited a mean response of 61.8 +/- 4.2 ms compared with 42.5 +/- 3.1 ms in Control "
                "(Table 1, p = 0.008). By contrast, Placebo_Low showed 44.1 +/- 3.5 ms, which did not differ significantly from Control (p = 0.41)."
            ),
            "discussion_text": (
                "The observed increase in the Treated cohort is consistent with prior observations [@chen2023]. "
                "We hypothesize that enhanced interfacial transport may underlie this difference, although direct causal validation remains needed. "
                "Limitation: single-center sample size and absence of longitudinal measurements."
            ),
            "data_to_text_map": [
                {"statement": "Treated mean 61.8 ms (p = 0.008)", "metric_value": "61.8 +/- 4.2 (p = 0.008)", "unit": "ms", "source_anchor": "stats.csv:Treated", "statistical_support": "p = 0.008"},
            ],
            "limitations": ["Single-center cohort", "No longitudinal follow-up"],
        }
        (work / "good.json").write_text(json.dumps(good, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w10", "status": "success", **good,
            "sources": [{"file": "stats.csv"}, {"file": "refs.bib"}], "uncertainty": [], "change_records": [{"action": "rd_synthesis"}],
        }), encoding="utf-8")

        run([
            sys.executable, str(SCRIPTS / "results_discussion_toolkit.py"),
            "--mode", "verify", "--ledger", str(work / "data_ledger.json"),
            "--bundle", str(work / "good.json"), "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"), "--out", str(work / "rep_ok.json"),
        ], expect=0)

        # Negative test: fabricated metric 99.7% in Results + speculative hypothesis inside Results + causal overclaim!
        bad = {
            "results_text": "Treated reached 99.7% improvement. We speculate this proves that the pathway causes irreversibly superior survival [@fake2099].",
            "discussion_text": "Brief note.",
            "data_to_text_map": [{"statement": "bad", "metric_value": "99.7", "source_anchor": "stats.csv"}],
        }
        (work / "bad.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "results_discussion_toolkit.py"),
            "--mode", "verify", "--ledger", str(work / "data_ledger.json"),
            "--bundle", str(work / "bad.json"), "--out", str(work / "rep_bad.json"),
        ], expect=1)

    print("ALL WRITING-10 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
