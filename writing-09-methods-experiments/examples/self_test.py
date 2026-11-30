#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-09-methods-experiments."""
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
            "case_id": "self-test-w09",
            "output_contract": {"required_fields": ["manuscript_text", "parameter_table", "gaps_and_author_confirmation"]},
        }), encoding="utf-8")
        # Deliberately include a cross-file conflict on learning_rate (1e-3 in config vs 5e-4 in run.log) and omit GPU hardware
        (in_dir / "config.yaml").write_text("learning_rate: 1e-3\nbatch_size: 32\nepochs: 50\nseed: 42\n", encoding="utf-8")
        (in_dir / "train.log").write_text("python=3.11\nlearning_rate = 5e-4\ntrain split = 80%, val = 10%, test = 10%\n", encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "methods_fact_auditor.py"), "--mode", "extract", "--input-dir", str(in_dir), "--out", str(work / "ledger.json")])
        ledger = json.loads((work / "ledger.json").read_text(encoding="utf-8"))
        assert any(c["parameter"] == "learning_rate" for c in ledger["config_conflicts"])
        assert "hardware" in ledger["missing_repro_slots"]

        good = {
            "manuscript_text": (
                "We trained the model with batch_size 32 for 50 epochs using random seed 42 under Python 3.11. "
                "The dataset was split into 80% train, 10% validation, and 10% test. "
                "Note: learning_rate shows a conflict between config.yaml (1e-3) and train.log (5e-4), and GPU hardware is unreported."
            ),
            "parameter_table": [
                {"name": "batch_size", "value": "32", "unit": "samples", "scope": "training", "source_file": "config.yaml", "source_ref": "line 2"},
                {"name": "epochs", "value": "50", "unit": "epochs", "scope": "training", "source_file": "config.yaml", "source_ref": "line 3"},
                {"name": "seed", "value": "42", "unit": "-", "scope": "reproducibility", "source_file": "config.yaml", "source_ref": "line 4"},
                {"name": "learning_rate", "value": "conflict", "unit": "-", "scope": "optimizer", "source_file": "config.yaml", "source_ref": "1e-3 vs train.log 5e-4"},
            ],
            "gaps_and_author_confirmation": [
                {"item": "learning_rate conflict", "detail": "config.yaml specifies 1e-3 whereas train.log logs 5e-4; confirm final value."},
                {"item": "hardware unreported", "detail": "GPU/CPU specifications are absent from provided artifacts."},
            ],
            "limitations": ["Single seed (42) without multi-seed variance evaluation."],
        }
        (work / "good.json").write_text(json.dumps(good, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w09", "status": "success", **good,
            "sources": [{"file": "config.yaml"}, {"file": "train.log"}],
            "uncertainty": ["learning_rate conflict", "hardware unreported"], "change_records": [],
        }, indent=2), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "methods_fact_auditor.py"), "--mode", "verify",
             "--ledger", str(work / "ledger.json"), "--bundle", str(work / "good.json"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"), "--out", str(work / "ok.json")], expect=0)

        # Negative test: contradicting batch_size (64 vs config 32) caught!
        bad = json.loads(json.dumps(good))
        bad["parameter_table"][0]["value"] = "64"
        (work / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "methods_fact_auditor.py"), "--mode", "verify",
             "--ledger", str(work / "ledger.json"), "--bundle", str(work / "bad.json"), "--out", str(work / "bad_rep.json")], expect=1)

    print("ALL WRITING-09 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
