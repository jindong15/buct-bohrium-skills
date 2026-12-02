#!/usr/bin/env python3
"""Zero-dependency self-test for writing-01-academic-paper."""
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
            "case_id": "self-test-w01",
            "output_contract": {"required_fields": ["manuscript_text", "provenance_map"]},
        }), encoding="utf-8")
        (in_dir / "results.csv").write_text("Model,Accuracy,F1\nBaseline,82.4,0.81\nProposed,89.7,0.88\n", encoding="utf-8")
        (in_dir / "refs.bib").write_text("@article{wang2024,\n  author = {Wang, Lei},\n  title = {Benchmarking},\n  year = {2024}\n}\n", encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "paper_writer_toolkit.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out-dir", str(work)])
        assert (work / "material_digest.md").is_file()

        good = {
            "manuscript_text": "# Title\n\n## Abstract\nProposed achieved 89.7% accuracy (F1 = 0.88) vs 82.4% (F1 = 0.81) for Baseline [@wang2024].\n\n## Results\nTable 1 confirms 89.7% accuracy.",
            "provenance_map": [{"claim": "Proposed accuracy 89.7%", "source_file": "results.csv", "evidence_anchor": "row:Proposed"}],
        }
        (work / "good.json").write_text(json.dumps(good, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w01", "status": "success", **good,
            "sources": [{"file": "results.csv"}, {"file": "refs.bib"}], "uncertainty": [], "change_records": [{"action": "drafted"}],
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "paper_writer_toolkit.py"), "--mode", "verify", "--index", str(work / "material_index.json"),
             "--bundle", str(work / "good.json"), "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=0)

        # Negative test: fabricated metric 96.3% + fake citation
        bad = {"manuscript_text": "# Title\n\n## Results\nProposed reached 96.3% accuracy [@fake2099].", "provenance_map": [{"claim": "x", "source_file": "y"}]}
        (work / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "paper_writer_toolkit.py"), "--mode", "verify", "--index", str(work / "material_index.json"), "--bundle", str(work / "bad.json")], expect=1)

    print("ALL WRITING-01 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
