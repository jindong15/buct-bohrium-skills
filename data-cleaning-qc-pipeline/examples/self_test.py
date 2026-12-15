#!/usr/bin/env python3
"""Zero-dependency positive & negative self-test for data-cleaning-qc-pipeline."""
from __future__ import annotations

import csv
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
            "case_id": "self-test-clean-a0e888fa",
            "primary_keys": ["sample_id"],
            "workorder": {
                "numeric_columns": ["conc", "ph"],
                "unit_column": "unit",
                "value_column": "conc",
                "target_unit": "mg/L",
                "qc_bounds": {"ph": {"min": 0.0, "max": 14.0}, "conc": {"min": 0.0, "max": 10000.0}},
                "keep_policy": "most_complete",
            },
            "output_contract": {"required_fields": ["case_id", "cleaned_data_path", "summary_metrics", "status", "sources", "uncertainty"]},
        }, ensure_ascii=False), encoding="utf-8")

        # Write dirty CSV with UTF-8 BOM, mojibake unit (Âµg/mL), exact dup, near dup, -999, <LOD, true 0, invalid pH=18
        dirty_csv = (
            "sample_id;conc;unit;ph\n"
            "S-001;12.5;Âµg/mL;7.1\n"
            "S-001;12.5;Âµg/mL;7.1\n"
            " s_001 ;12.5;mg/L;7.1\n"
            "S-002;500;ug/L;6.8\n"
            "S-003;<LOD;mg/L;7.0\n"
            "S-004;-999;mg/L;7.2\n"
            "S-005;0;mg/L;18.5\n"
        )
        (in_dir / "raw_table.csv").write_bytes(b"\xef\xbb\xbf" + dirty_csv.encode("utf-8"))

        # 1. Inspect
        run([sys.executable, str(SCRIPTS / "inspect_cleaning_case.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])

        # 2. Clean
        run([sys.executable, str(SCRIPTS / "run_cleaning_pipeline.py"), "--profile", str(work / "cleaning_profile.json"), "--out-dir", str(out)])

        # 3. Audit (must pass rc=0)
        run([
            sys.executable, str(SCRIPTS / "audit_cleaning_output.py"),
            "--profile", str(work / "cleaning_profile.json"),
            "--cleaned", str(out / "cleaned_data.csv"),
            "--log", str(out / "cleaning_log.json"),
            "--report", str(out / "data_quality_report.md"),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=0)

        with (out / "cleaned_data.csv").open("r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 5, f"Expected 5 cleaned rows, got {len(rows)}"
        by_id = {r["sample_id"]: r for r in rows}
        assert by_id["S-002"]["conc"] == "0.5" and by_id["S-002"]["unit"] == "mg/L"
        assert by_id["S-003"]["conc"] == "" and "BELOW_LOD" in by_id["S-003"]["_qc_flags"]
        assert by_id["S-004"]["conc"] == "" and "SENTINEL_MISSING" in by_id["S-004"]["_qc_flags"]
        assert by_id["S-005"]["conc"] == "0" and by_id["S-005"]["ph"] == "" and "QC_OUT_OF_RANGE" in by_id["S-005"]["_qc_flags"]

        # 4. Negative test A: tamper data_quality_report.md row count -> must fail rc=1
        bad_rep = work / "bad_report.md"
        bad_rep.write_text((out / "data_quality_report.md").read_text(encoding="utf-8").replace("`rows_cleaned`: 5", "`rows_cleaned`: 99"), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "audit_cleaning_output.py"),
            "--profile", str(work / "cleaning_profile.json"),
            "--cleaned", str(out / "cleaned_data.csv"),
            "--log", str(out / "cleaning_log.json"),
            "--report", str(bad_rep),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=1)

        # 5. Negative test B: silently impute <LOD to 0 in cleaned CSV -> must fail rc=1
        bad_csv = work / "bad_cleaned.csv"
        bad_csv.write_text((out / "cleaned_data.csv").read_text(encoding="utf-8").replace("S-003,,mg/L,7", "S-003,0,mg/L,7"), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "audit_cleaning_output.py"),
            "--profile", str(work / "cleaning_profile.json"),
            "--cleaned", str(bad_csv),
            "--log", str(out / "cleaning_log.json"),
            "--report", str(out / "data_quality_report.md"),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=1)

    print("ALL DATA-CLEANING-QC-PIPELINE SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
