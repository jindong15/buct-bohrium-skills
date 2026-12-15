#!/usr/bin/env python3
"""Zero-dependency 5-stage SQLite + resume + negative drift self-test for data-multistep-analysis-agent."""
from __future__ import annotations

import json
import sqlite3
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

        # Real temporary SQLite DB with 3 groups + 1 exact duplicate row
        db = in_dir / "iris_bezdek.db"
        conn = sqlite3.connect(str(db))
        cur = conn.cursor()
        cur.execute("CREATE TABLE iris (species TEXT, sepal_length REAL, petal_length REAL);")
        cur.executemany("INSERT INTO iris VALUES (?, ?, ?);", [
            ("setosa", 5.1, 1.4), ("setosa", 5.1, 1.4), ("setosa", 4.9, 1.4), ("setosa", 4.7, 1.3), ("setosa", 5.0, 1.5),
            ("versicolor", 7.0, 4.7), ("versicolor", 6.4, 4.5), ("versicolor", 6.9, 4.9), ("versicolor", 5.5, 4.0), ("versicolor", 6.5, 4.6),
            ("virginica", 6.3, 6.0), ("virginica", 5.8, 5.1), ("virginica", 7.1, 5.9), ("virginica", 6.3, 5.6), ("virginica", 6.5, 5.8),
        ])
        conn.commit()
        conn.close()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-agent-6aefb2fd",
            "group_col": "species",
            "target_col": "petal_length",
            "output_contract": {"required_fields": ["case_id", "backfilled_metrics", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")

        # 1. Full 5-stage run
        run([sys.executable, str(SCRIPTS / "run_multistep_pipeline.py"), "--input-dir", str(in_dir), "--work-dir", str(work), "--out-dir", str(out), "--seed", "42"])
        # 2. Audit full run (must pass rc=0)
        run([sys.executable, str(SCRIPTS / "audit_pipeline.py"), "--work-dir", str(work), "--out-dir", str(out), "--case", str(in_dir / "case.json")], expect=0)

        # 3. Test --resume-from 3 recovery
        run([sys.executable, str(SCRIPTS / "run_multistep_pipeline.py"), "--input-dir", str(in_dir), "--work-dir", str(work), "--out-dir", str(out), "--resume-from", "3", "--seed", "42"])
        run([sys.executable, str(SCRIPTS / "audit_pipeline.py"), "--work-dir", str(work), "--out-dir", str(out), "--case", str(in_dir / "case.json")], expect=0)

        # 4. Negative test: introduce numeric drift in analysis_report.md -> audit MUST fail rc=1
        rep_p = out / "analysis_report.md"
        orig = rep_p.read_text(encoding="utf-8")
        s5 = json.loads((work / "stage5_report_audit.json").read_text(encoding="utf-8"))
        tmean = str(s5["backfilled_metrics"]["target_mean"])
        rep_p.write_text(orig.replace(f"`target_mean`: {tmean}", "`target_mean`: 999.99"), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "audit_pipeline.py"), "--work-dir", str(work), "--out-dir", str(out), "--case", str(in_dir / "case.json")], expect=1)

    print("ALL DATA-MULTISTEP-ANALYSIS-AGENT SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
