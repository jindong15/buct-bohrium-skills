#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-09-methods-experiments (v2)."""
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
            "case_id": "self-test-w09-v2",
            "output_contract": {"required_fields": ["manuscript_text", "parameter_table", "gaps_and_author_confirmation"]},
        }), encoding="utf-8")
        # Include YAML config, CLI flag in run.sh, CSV dataset summary, and Chinese notes (omitting GPU hardware)
        (in_dir / "config.yaml").write_text("learning_rate: 1e-3\nbatch_size: 32\nepochs: 50\nseed: 42\n", encoding="utf-8")
        (in_dir / "run.sh").write_text("python train.py --lr 5e-4 --weight-decay=0.01\n", encoding="utf-8")
        (in_dir / "train.log").write_text("python=3.11\nlearning_rate = 5e-4\n训练集与验证集、测试集划分 80/10/10\n", encoding="utf-8")
        (in_dir / "metrics.csv").write_text("epoch,loss,acc\n1,0.42,0.81\n2,0.21,0.90\n", encoding="utf-8")

        digest_p = work / "agent_digest.md"
        run([
            sys.executable, str(SCRIPTS / "methods_fact_auditor.py"),
            "--mode", "extract", "--input-dir", str(in_dir),
            "--digest-out", str(digest_p), "--out", str(work / "ledger.json"),
        ])
        ledger = json.loads((work / "ledger.json").read_text(encoding="utf-8"))
        assert any(c["parameter"] == "learning_rate" for c in ledger["config_conflicts"])
        assert any(f["full_key"] == "--weight-decay" and f["value"] == "0.01" for f in ledger["extracted_facts"])
        assert any(c["file"] == "metrics.csv" and c["row_count"] == 2 for c in ledger["csv_summaries"])
        assert "dataset_split" not in ledger["missing_repro_slots"]
        assert "hardware" in ledger["missing_repro_slots"]
        assert digest_p.is_file() and len(digest_p.read_bytes()) <= 3000

        manuscript_text = (
            "We trained the model with batch_size 32, weight_decay 0.01, and 50 epochs using random seed 42 under Python 3.11. "
            "The dataset was split into 80/10/10 train/val/test partitions across metrics.csv (2 logged epochs). "
            "Note: learning_rate shows a conflict between config.yaml (1e-3) and train.log (5e-4), and GPU hardware is unreported."
        )
        ms_path = out / "methods_and_experiments.md"
        ms_path.write_text(manuscript_text + "\n", encoding="utf-8")

        good_meta = {
            "manuscript_text": manuscript_text,
            "parameter_table": [
                {"name": "batch_size", "value": "32", "unit": "samples", "scope": "training", "source_file": "config.yaml", "source_ref": "line 2"},
                {"name": "weight_decay", "value": "0.01", "unit": "-", "scope": "optimizer", "source_file": "run.sh", "source_ref": "line 1"},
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
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w09-v2", "status": "success", **good_meta,
            "sources": [{"file": "config.yaml"}, {"file": "run.sh"}, {"file": "train.log"}],
            "uncertainty": ["learning_rate conflict", "hardware unreported"], "change_records": [],
        }, indent=2), encoding="utf-8")

        # Verify direct --manuscript + --result mode (without --bundle!)
        run([
            sys.executable, str(SCRIPTS / "methods_fact_auditor.py"), "--mode", "verify",
            "--ledger", str(work / "ledger.json"), "--manuscript", str(ms_path),
            "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"),
            "--out", str(work / "ok.json"),
        ], expect=0)

        # Negative test: contradicting batch_size (64 vs config 32) caught!
        bad = json.loads(json.dumps(good_meta))
        bad["parameter_table"][0]["value"] = "64"
        (work / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "methods_fact_auditor.py"), "--mode", "verify",
            "--ledger", str(work / "ledger.json"), "--bundle", str(work / "bad.json"),
            "--out", str(work / "bad_rep.json"),
        ], expect=1)

    print("ALL WRITING-09 V2 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
