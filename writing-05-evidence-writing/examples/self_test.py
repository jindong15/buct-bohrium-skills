#!/usr/bin/env python3
"""Zero-dependency self-test for writing-05-evidence-writing."""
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
            "case_id": "self-test-w05",
            "output_contract": {"required_fields": ["manuscript_text", "claim_ledger"]},
        }), encoding="utf-8")
        (in_dir / "papers.json").write_text(json.dumps([
            {
                "key": "li2024pilot",
                "title": "Pilot Polymer Membrane Trial",
                "venue": "bioRxiv preprint",
                "abstract": "In a pilot observational cohort (n = 18), higher free-volume polymer blends were associated with 22% faster CO2 transport without proving direct causality.",
            }
        ], indent=2), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "evidence_writing_toolkit.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out-dir", str(work)])
        assert (work / "evidence_digest.md").is_file()

        good_bundle = {
            "manuscript_text": "Preliminary preprint data (n = 18) suggest that higher free-volume polymer blends are associated with 22% faster CO2 transport [@li2024pilot].",
            "claim_ledger": [{
                "claim_id": "C001",
                "claim_text": "Preliminary preprint data (n = 18) suggest that higher free-volume polymer blends are associated with 22% faster CO2 transport.",
                "cited_keys": ["li2024pilot"],
                "evidence_grade": "Level C",
                "support_verdict": "strong_support",
                "anchors": [{"source_key": "li2024pilot", "location": "papers.json:li2024pilot", "verbatim_quote": "higher free-volume polymer blends were associated with 22% faster CO2 transport"}],
                "rationale": "Preserves observational correlational scope and pilot sample size.",
            }],
        }
        (work / "good.json").write_text(json.dumps(good_bundle, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w05", "status": "success", **good_bundle,
            "sources": [{"file": "papers.json"}], "uncertainty": [], "change_records": [{"action": "claim_grounding"}],
        }), encoding="utf-8")

        run([
            sys.executable, str(SCRIPTS / "evidence_writing_toolkit.py"),
            "--mode", "verify", "--index", str(work / "corpus_index.json"),
            "--bundle", str(work / "good.json"), "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"), "--out", str(work / "rep_ok.json"),
        ], expect=0)

        # Negative test: fake citation + fake quote + causal overclaim from preprint pilot study
        bad_bundle = {
            "manuscript_text": "It is a field consensus that free volume causes faster transport [@li2024pilot; @fake2099].",
            "claim_ledger": [{
                "claim_id": "C001",
                "claim_text": "It is a field consensus that free volume causes faster transport.",
                "cited_keys": ["li2024pilot", "fake2099"],
                "evidence_grade": "Level C",
                "support_verdict": "strong_support",
                "anchors": [{"source_key": "li2024pilot", "location": "p.1", "verbatim_quote": "completely fabricated sentence not in source"}],
            }],
        }
        (work / "bad.json").write_text(json.dumps(bad_bundle, indent=2), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "evidence_writing_toolkit.py"),
            "--mode", "verify", "--index", str(work / "corpus_index.json"),
            "--bundle", str(work / "bad.json"), "--out", str(work / "rep_bad.json"),
        ], expect=1)

    print("ALL WRITING-05 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
