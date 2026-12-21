#!/usr/bin/env python3
"""Zero-dependency v2 positive (SQLite multi-group, continuous OLS, paired+contingency) & negative self-test."""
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

        # ===== Positive Case A: SQLite 3-group DB with distractor data_dictionary table + 2 exact duplicates =====
        in_a, work_a, out_a = root / "in_a", root / "work_a", root / "out_a"
        in_a.mkdir(); work_a.mkdir(); out_a.mkdir()
        db_path = in_a / "uci_iris_like.db"
        conn = sqlite3.connect(str(db_path))
        cur = conn.cursor()
        # Alphabetically earlier distractor table
        cur.execute("CREATE TABLE data_dictionary (column_name TEXT, description TEXT, unit TEXT);")
        cur.executemany("INSERT INTO data_dictionary VALUES (?, ?, ?);", [
            ("petal_length", "Petal length", "cm"), ("sepal_width", "Sepal width", "cm"),
        ])
        cur.execute("CREATE TABLE measurements (species TEXT, petal_length REAL, sepal_width REAL, petal_width REAL);")
        rows_a = [
            ("setosa", 1.4, 3.5, 0.2), ("setosa", 1.4, 3.5, 0.2), ("setosa", 1.5, 3.4, 0.2), ("setosa", 1.3, 3.2, 0.2), ("setosa", 1.6, 3.6, 0.3), ("setosa", 1.5, 3.7, 0.2),
            ("versicolor", 4.5, 2.8, 1.3), ("versicolor", 4.7, 3.0, 1.5), ("versicolor", 4.4, 2.7, 1.3), ("versicolor", 4.6, 2.9, 1.4), ("versicolor", 4.5, 2.8, 1.3), ("versicolor", 4.8, 3.1, 1.5),
            ("virginica", 5.8, 3.0, 2.0), ("virginica", 6.0, 3.2, 2.2), ("virginica", 5.6, 2.8, 1.9), ("virginica", 5.9, 3.1, 2.1), ("virginica", 6.1, 3.0, 2.3), ("virginica", 5.7, 2.9, 2.0),
        ]
        cur.executemany("INSERT INTO measurements VALUES (?, ?, ?, ?);", rows_a)
        conn.commit()
        conn.close()

        (in_a / "case.json").write_text(json.dumps({
            "case_id": "self-test-stats-v2-group",
            "group_col": "species",
            "target_col": "petal_length",
            "output_contract": {"required_fields": ["case_id", "descriptives", "effect_sizes", "chart_recommendations", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "inspect_stats_case.py"), "--input-dir", str(in_a), "--out-dir", str(work_a)])
        run([sys.executable, str(SCRIPTS / "run_statistical_analysis.py"), "--profile", str(work_a / "stats_profile.json"), "--out-dir", str(out_a), "--seed", "42"])
        run([
            sys.executable, str(SCRIPTS / "validate_stats_result.py"),
            "--profile", str(work_a / "stats_profile.json"),
            "--stats-json", str(out_a / "statistical_results.json"),
            "--report", str(out_a / "statistical_report.md"),
            "--result", str(out_a / "result.json"),
            "--case", str(in_a / "case.json"),
        ], expect=0)

        res_a = json.loads((out_a / "statistical_results.json").read_text(encoding="utf-8"))
        assert res_a["source_metadata"]["table_name"] == "measurements", res_a["source_metadata"]
        assert res_a["exact_duplicate_rows"] == 2
        assert "welch_oneway_anova" in res_a["primary_analysis"]["group_comparison"]
        assert "omega_squared" in res_a["primary_analysis"]["group_comparison"]["oneway_anova"]
        assert len(res_a["primary_analysis"]["multi_feature_group_comparisons"]) == 3
        assert "Deduplicated" in (out_a / "statistical_report.md").read_text(encoding="utf-8")

        # ===== Positive Case B: Continuous multivariable OLS + VIF + duplicate + outlier =====
        in_b, work_b, out_b = root / "in_b", root / "work_b", root / "out_b"
        in_b.mkdir(); work_b.mkdir(); out_b.mkdir()
        csv_lines = ["cement,water,age,strength"]
        data_b = [
            (200, 180, 7, 18.2), (250, 175, 14, 26.5), (300, 165, 28, 38.0), (350, 160, 28, 44.1),
            (400, 155, 56, 54.0), (450, 150, 90, 62.3), (220, 190, 3, 14.0), (280, 170, 14, 30.2),
            (320, 162, 28, 41.5), (380, 158, 60, 51.8), (420, 152, 90, 59.0), (300, 165, 28, 38.0),
            (360, 168, 35, 118.0),  # intentional outlier
        ]
        for row in data_b:
            csv_lines.append(",".join(map(str, row)))
        (in_b / "concrete_like.csv").write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
        (in_b / "case.json").write_text(json.dumps({
            "case_id": "self-test-stats-v2-ols",
            "target_col": "strength",
            "corr_cols": ["cement", "water", "age"],
            "output_contract": {"required_fields": ["case_id", "regression", "correlations", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "inspect_stats_case.py"), "--input-dir", str(in_b), "--out-dir", str(work_b)])
        run([
            sys.executable, str(SCRIPTS / "run_statistical_analysis.py"),
            "--profile", str(work_b / "stats_profile.json"), "--out-dir", str(out_b),
            "--corr-cols", "cement,water,age", "--seed", "42",
        ])
        run([
            sys.executable, str(SCRIPTS / "validate_stats_result.py"),
            "--profile", str(work_b / "stats_profile.json"),
            "--stats-json", str(out_b / "statistical_results.json"),
            "--report", str(out_b / "statistical_report.md"),
            "--result", str(out_b / "result.json"),
            "--case", str(in_b / "case.json"),
        ], expect=0)
        res_b = json.loads((out_b / "statistical_results.json").read_text(encoding="utf-8"))
        ols = res_b["primary_analysis"]["multivariable_ols"]
        assert ols is not None and ols["r2"] is not None and len(ols["coefficients"]) == 3
        assert all(c["vif"] is not None for c in ols["coefficients"])
        assert res_b["outlier_trimmed_sensitivity_analysis"] is not None

        # ===== Positive Case C: Paired + 2x2 Contingency =====
        in_c, work_c, out_c = root / "in_c", root / "work_c", root / "out_c"
        in_c.mkdir(); work_c.mkdir(); out_c.mkdir()
        (in_c / "paired_cont.csv").write_text(
            "arm,response,pre,post\n"
            "ctrl,no,10.0,10.2\nctrl,no,11.1,11.0\nctrl,yes,9.8,10.4\nctrl,no,12.0,11.9\n"
            "ctrl,no,10.5,10.6\ntreat,yes,10.1,14.5\ntreat,yes,9.9,14.2\ntreat,yes,11.2,15.8\n"
            "treat,yes,10.8,15.0\ntreat,no,10.3,12.1\n",
            encoding="utf-8",
        )
        (in_c / "case.json").write_text(json.dumps({
            "case_id": "self-test-stats-v2-paired",
            "group_col": "arm",
            "target_col": "post",
            "paired_cols": ["pre", "post"],
            "contingency_cols": ["arm", "response"],
            "output_contract": {"required_fields": ["case_id", "paired_analysis", "contingency_analysis", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "inspect_stats_case.py"), "--input-dir", str(in_c), "--out-dir", str(work_c)])
        run([
            sys.executable, str(SCRIPTS / "run_statistical_analysis.py"),
            "--profile", str(work_c / "stats_profile.json"), "--out-dir", str(out_c),
            "--paired-cols", "pre,post", "--contingency-cols", "arm,response",
        ])
        run([
            sys.executable, str(SCRIPTS / "validate_stats_result.py"),
            "--profile", str(work_c / "stats_profile.json"),
            "--stats-json", str(out_c / "statistical_results.json"),
            "--report", str(out_c / "statistical_report.md"),
            "--result", str(out_c / "result.json"),
        ], expect=0)
        res_c = json.loads((out_c / "statistical_results.json").read_text(encoding="utf-8"))
        assert res_c["primary_analysis"]["paired_analysis"]["paired_t_test"]["cohens_dz"] is not None
        assert "fisher_exact_p" in res_c["primary_analysis"]["contingency_analysis"]
        assert "odds_ratio_ci95" in res_c["primary_analysis"]["contingency_analysis"]

        # ===== 3 Negative Guards =====
        # (a) Strip effect_size_summary & assumption_checks
        bad_a = json.loads((out_a / "statistical_results.json").read_text(encoding="utf-8"))
        bad_a["primary_analysis"]["group_comparison"].pop("effect_size_summary", None)
        bad_a["primary_analysis"]["group_comparison"].pop("assumption_checks", None)
        p_ba = work_a / "bad_a.json"
        p_ba.write_text(json.dumps(bad_a), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "validate_stats_result.py"), "--profile", str(work_a / "stats_profile.json"),
             "--stats-json", str(p_ba), "--report", str(out_a / "statistical_report.md"), "--result", str(out_a / "result.json")], expect=1)

        # (b) Remove practical significance discussion from report
        bad_rep = work_a / "bad_rep.md"
        bad_rep.write_text((out_a / "statistical_report.md").read_text(encoding="utf-8").replace("Practical Significance", "Summary").replace("practical significance", "summary"), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "validate_stats_result.py"), "--profile", str(work_a / "stats_profile.json"),
             "--stats-json", str(out_a / "statistical_results.json"), "--report", str(bad_rep), "--result", str(out_a / "result.json")], expect=1)

        # (c) Strip deduplicated_sensitivity_analysis when duplicates > 0
        bad_c = json.loads((out_a / "statistical_results.json").read_text(encoding="utf-8"))
        bad_c["deduplicated_sensitivity_analysis"] = None
        p_bc = work_a / "bad_c.json"
        p_bc.write_text(json.dumps(bad_c), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "validate_stats_result.py"), "--profile", str(work_a / "stats_profile.json"),
             "--stats-json", str(p_bc), "--report", str(out_a / "statistical_report.md"), "--result", str(out_a / "result.json")], expect=1)

    print("ALL DATA-STATS-INFERENCE-AUDIT V2 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
