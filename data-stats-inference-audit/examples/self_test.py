#!/usr/bin/env python3
"""Zero-dependency positive (SQLite + CSV) & negative self-test for data-stats-inference-audit."""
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

        # Build an actual temporary SQLite database with 3 groups + 2 exact duplicate rows
        db_path = in_dir / "uci_sample.db"
        conn = sqlite3.connect(str(db_path))
        cur = conn.cursor()
        cur.execute("CREATE TABLE measurements (species TEXT, petal_length REAL, sepal_width REAL);")
        rows = [
            ("setosa", 1.4, 3.5), ("setosa", 1.4, 3.5), ("setosa", 1.5, 3.4), ("setosa", 1.3, 3.2), ("setosa", 1.6, 3.6), ("setosa", 1.5, 3.7),
            ("versicolor", 4.5, 2.8), ("versicolor", 4.7, 3.0), ("versicolor", 4.4, 2.7), ("versicolor", 4.6, 2.9), ("versicolor", 4.5, 2.8), ("versicolor", 4.8, 3.1),
            ("virginica", 5.8, 3.0), ("virginica", 6.0, 3.2), ("virginica", 5.6, 2.8), ("virginica", 5.9, 3.1), ("virginica", 6.1, 3.0), ("virginica", 5.7, 2.9),
        ]
        cur.executemany("INSERT INTO measurements VALUES (?, ?, ?);", rows)
        conn.commit()
        conn.close()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-stats-c0e1e220",
            "group_col": "species",
            "target_col": "petal_length",
            "output_contract": {"required_fields": ["case_id", "primary_analysis", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")

        # 1. Inspect SQLite
        run([sys.executable, str(SCRIPTS / "inspect_stats_case.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        # 2. Run analysis
        run([sys.executable, str(SCRIPTS / "run_statistical_analysis.py"), "--profile", str(work / "stats_profile.json"), "--out-dir", str(out), "--seed", "42"])
        # 3. Validate (must pass rc=0)
        run([
            sys.executable, str(SCRIPTS / "validate_stats_result.py"),
            "--profile", str(work / "stats_profile.json"),
            "--stats-json", str(out / "statistical_results.json"),
            "--report", str(out / "statistical_report.md"),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=0)

        res = json.loads((out / "statistical_results.json").read_text(encoding="utf-8"))
        assert res["exact_duplicate_rows"] == 2
        assert res["deduplicated_sensitivity_analysis"] is not None
        assert len(res["primary_analysis"]["group_comparison"]["post_hoc_pairwise"]) == 3

        # 4. Negative test: strip effect_size_summary & assumption_checks -> must fail rc=1
        bad = json.loads((out / "statistical_results.json").read_text(encoding="utf-8"))
        bad["primary_analysis"]["group_comparison"].pop("effect_size_summary", None)
        bad["primary_analysis"]["group_comparison"].pop("assumption_checks", None)
        bad_path = work / "bad_stats.json"
        bad_path.write_text(json.dumps(bad), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "validate_stats_result.py"),
            "--profile", str(work / "stats_profile.json"),
            "--stats-json", str(bad_path),
            "--report", str(out / "statistical_report.md"),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=1)

    print("ALL DATA-STATS-INFERENCE-AUDIT SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
