#!/usr/bin/env python3
"""
Zero-dependency comprehensive self-test suite for data-multistep-analysis-agent (v2).
Covers:
  1. Original SQLite 3-group + duplicate run -> audit rc=0
  2. --resume-from 3 recovery -> audit rc=0
  3. Negative drift check (tampered target_mean in report) -> audit rc=1
  4. (a) Multi-table DB (data + data_dictionary) + case-different CSV reconciliation
  5. (b) Custom --plan with missing column question -> skipped_missing_column, audit rc=0
  6. (c) Numeric-only Concrete-style dataset -> multi_ols + R^2 in report
  7. (d) Empty-table SQLite -> rc=0, status='partial', error_type='empty_table'
  8. (e) Corrupted .db bytes -> rc=0, error_type='database_connection_failed'
  9. (f) --stop-after 1 -> auto_analysis_plan.json created, stage2_clean.json absent
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
PIPE = str(SCRIPTS / "run_multistep_pipeline.py")
AUDIT = str(SCRIPTS / "audit_pipeline.py")


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def _make_iris_db(db_path: Path, with_dict_table: bool = False) -> None:
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    if with_dict_table:
        cur.execute("CREATE TABLE data_dictionary (field TEXT, description TEXT);")
        cur.executemany("INSERT INTO data_dictionary VALUES (?, ?);", [
            ("species", "Iris taxonomic class"),
            ("petal_length", "Petal length in cm"),
        ])
    cur.execute("CREATE TABLE iris (species TEXT, sepal_length REAL, petal_length REAL);")
    cur.executemany("INSERT INTO iris VALUES (?, ?, ?);", [
        ("setosa", 5.1, 1.4), ("setosa", 5.1, 1.4), ("setosa", 4.9, 1.4), ("setosa", 4.7, 1.3), ("setosa", 5.0, 1.5),
        ("versicolor", 7.0, 4.7), ("versicolor", 6.4, 4.5), ("versicolor", 6.9, 4.9), ("versicolor", 5.5, 4.0), ("versicolor", 6.5, 4.6),
        ("virginica", 6.3, 6.0), ("virginica", 5.8, 5.1), ("virginica", 7.1, 5.9), ("virginica", 6.3, 5.6), ("virginica", 6.5, 5.8),
    ])
    conn.commit()
    conn.close()


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)

        # --- Tests 1-3: Full run, --resume-from 3, negative report tamper ---
        in1, w1, o1 = root / "t1_in", root / "t1_w", root / "t1_o"
        in1.mkdir(); w1.mkdir(); o1.mkdir()
        _make_iris_db(in1 / "iris_bezdek.db")
        (in1 / "case.json").write_text(json.dumps({
            "case_id": "self-test-agent-6aefb2fd",
            "group_col": "species",
            "target_col": "petal_length",
            "output_contract": {"required_fields": ["case_id", "backfilled_metrics", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")

        run([sys.executable, PIPE, "--input-dir", str(in1), "--work-dir", str(w1), "--out-dir", str(o1), "--seed", "42"])
        run([sys.executable, AUDIT, "--work-dir", str(w1), "--out-dir", str(o1), "--case", str(in1 / "case.json")], expect=0)

        run([sys.executable, PIPE, "--input-dir", str(in1), "--work-dir", str(w1), "--out-dir", str(o1), "--resume-from", "3", "--seed", "42"])
        run([sys.executable, AUDIT, "--work-dir", str(w1), "--out-dir", str(o1), "--case", str(in1 / "case.json")], expect=0)

        rep_p = o1 / "analysis_report.md"
        orig = rep_p.read_text(encoding="utf-8")
        s5 = json.loads((w1 / "stage5_report_audit.json").read_text(encoding="utf-8"))
        tmean = str(s5["backfilled_metrics"]["target_mean"])
        rep_p.write_text(orig.replace(f"`target_mean`: {tmean}", "`target_mean`: 999.99"), encoding="utf-8")
        run([sys.executable, AUDIT, "--work-dir", str(w1), "--out-dir", str(o1), "--case", str(in1 / "case.json")], expect=1)

        # --- Test (a): Multi-table DB (with data_dictionary) + CSV snapshot with case mismatch ---
        in_a, wa, oa = root / "ta_in", root / "ta_w", root / "ta_o"
        in_a.mkdir(); wa.mkdir(); oa.mkdir()
        _make_iris_db(in_a / "bundle.db", with_dict_table=True)
        (in_a / "iris_snapshot.csv").write_text(
            "SPECIES,Sepal_Length (cm),Petal_Length (cm)\n"
            + "\n".join(f"{r[0]},{r[1]},{r[2]}" for r in [
                ("setosa", 5.1, 1.4), ("setosa", 5.1, 1.4), ("setosa", 4.9, 1.4), ("setosa", 4.7, 1.3), ("setosa", 5.0, 1.5),
                ("versicolor", 7.0, 4.7), ("versicolor", 6.4, 4.5), ("versicolor", 6.9, 4.9), ("versicolor", 5.5, 4.0), ("versicolor", 6.5, 4.6),
                ("virginica", 6.3, 6.0), ("virginica", 5.8, 5.1), ("virginica", 7.1, 5.9), ("virginica", 6.3, 5.6), ("virginica", 6.5, 5.8),
            ]) + "\n",
            encoding="utf-8",
        )
        (in_a / "case.json").write_text(json.dumps({"case_id": "test-a-reconcile"}), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_a), "--work-dir", str(wa), "--out-dir", str(oa)])
        s1a = json.loads((wa / "stage1_ingest.json").read_text(encoding="utf-8"))
        assert s1a["chosen_source"]["table"] == "iris", f"Expected table 'iris', got {s1a['chosen_source']}"
        assert s1a["cross_source_reconciliation"][0]["status"] == "consistent"
        run([sys.executable, AUDIT, "--work-dir", str(wa), "--out-dir", str(oa), "--case", str(in_a / "case.json")], expect=0)

        # --- Test (b): Plan file with 3 questions, 1 referencing missing column -> skipped_missing_column ---
        wb, ob = root / "tb_w", root / "tb_o"
        wb.mkdir(); ob.mkdir()
        plan_b = root / "plan_b.json"
        plan_b.write_text(json.dumps({
            "source": "bundle.db::iris",
            "group_cols": ["species"],
            "target_cols": ["petal_length"],
            "predictor_cols": ["sepal_length"],
            "questions": [
                {"id": "Q1", "text": "Group compare", "type": "group_compare", "group_col": "species", "target_col": "petal_length"},
                {"id": "Q2", "text": "Missing col test", "type": "correlation", "x_col": "nonexistent_col", "y_col": "petal_length"},
                {"id": "Q3", "text": "Valid corr", "type": "correlation", "x_col": "sepal_length", "y_col": "petal_length"},
            ],
        }), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_a), "--work-dir", str(wb), "--out-dir", str(ob), "--plan", str(plan_b)])
        s3b = json.loads((wb / "stage3_stats.json").read_text(encoding="utf-8"))
        qmap = {q["id"]: q for q in s3b["question_results"]}
        assert qmap["Q2"]["status"] == "skipped_missing_column" and qmap["Q1"]["status"] == "ok" and qmap["Q3"]["status"] == "ok"
        run([sys.executable, AUDIT, "--work-dir", str(wb), "--out-dir", str(ob), "--case", str(in_a / "case.json")], expect=0)

        # --- Test (c): Numeric-only Concrete-like dataset -> multi_ols + R^2 ---
        in_c, wc, oc = root / "tc_in", root / "tc_w", root / "tc_o"
        in_c.mkdir(); wc.mkdir(); oc.mkdir()
        (in_c / "case.json").write_text(json.dumps({"case_id": "test-c-concrete", "target_col": "strength"}), encoding="utf-8")
        lines_c = ["cement,water,age,strength"]
        for i in range(1, 21):
            cem = 200 + i * 12
            wat = 150 + (i % 5) * 8
            age = 7 + (i % 4) * 7
            strength = round(0.08 * cem - 0.12 * wat + 0.35 * age + (i % 3) * 0.7, 2)
            lines_c.append(f"{cem},{wat},{age},{strength}")
        (in_c / "concrete.csv").write_text("\n".join(lines_c) + "\n", encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_c), "--work-dir", str(wc), "--out-dir", str(oc)])
        s3c = json.loads((wc / "stage3_stats.json").read_text(encoding="utf-8"))
        assert s3c["primary"]["multi_ols"]["status"] == "ok"
        rep_c = (oc / "analysis_report.md").read_text(encoding="utf-8")
        assert "R²=" in rep_c and "| Feature | Coef |" in rep_c and "| Predictor | n |" in rep_c
        assert (oc / "figure_q1_regression.svg").is_file() and (oc / "figure_q2_correlation.svg").is_file()
        run([sys.executable, AUDIT, "--work-dir", str(wc), "--out-dir", str(oc), "--case", str(in_c / "case.json")], expect=0)

        # --- Test (d): Empty table DB -> rc=0, result.status='partial', stage1.error_type='empty_table' ---
        in_d, wd, od = root / "td_in", root / "td_w", root / "td_o"
        in_d.mkdir(); wd.mkdir(); od.mkdir()
        conn = sqlite3.connect(str(in_d / "empty.db"))
        conn.execute("CREATE TABLE empty_tbl (a INT, b REAL);")
        conn.commit(); conn.close()
        (in_d / "case.json").write_text(json.dumps({"case_id": "test-d-empty"}), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_d), "--work-dir", str(wd), "--out-dir", str(od)], expect=0)
        assert json.loads((od / "result.json").read_text(encoding="utf-8"))["status"] == "partial"
        assert json.loads((wd / "stage1_ingest.json").read_text(encoding="utf-8"))["error_type"] == "empty_table"

        # --- Test (e): Corrupted .db -> rc=0, error_type='database_connection_failed' ---
        in_e, we, oe = root / "te_in", root / "te_w", root / "te_o"
        in_e.mkdir(); we.mkdir(); oe.mkdir()
        (in_e / "corrupt.db").write_bytes(b"\x00\xffNOT_A_VALID_SQLITE_FILE_HEADER_12345")
        (in_e / "case.json").write_text(json.dumps({"case_id": "test-e-corrupt"}), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_e), "--work-dir", str(we), "--out-dir", str(oe)], expect=0)
        assert json.loads((wd / "stage1_ingest.json").read_text(encoding="utf-8"))["status"] == "failed"
        assert json.loads((we / "stage1_ingest.json").read_text(encoding="utf-8"))["error_type"] == "database_connection_failed"

        # --- Test (f): --stop-after 1 -> auto_analysis_plan.json created, stage2_clean.json absent ---
        wf, of = root / "tf_w", root / "tf_o"
        wf.mkdir(); of.mkdir()
        run([sys.executable, PIPE, "--input-dir", str(in_a), "--work-dir", str(wf), "--out-dir", str(of), "--stop-after", "1"], expect=0)
        assert (wf / "auto_analysis_plan.json").is_file()
        assert not (wf / "stage2_clean.json").exists()

    print("ALL DATA-MULTISTEP-ANALYSIS-AGENT V2 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
