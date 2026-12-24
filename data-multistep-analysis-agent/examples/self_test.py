#!/usr/bin/env python3
"""
Zero-dependency comprehensive 14-test self-test suite for data-multistep-analysis-agent (v3).
Covers:
  1.  Original SQLite 3-group + duplicate run -> audit rc=0
  2.  --resume-from 3 recovery -> audit rc=0
  3.  Negative drift check (tampered target_mean in report) -> audit rc=1
  4.  Multi-table DB (data_dictionary + iris) + CSV reconciliation + sql_audit_log.sql
  5.  Dotted column names (sepal.length, petal.length) + 2 group_compare on DIFFERENT targets -> audit rc=0
  6.  Custom regression with subset of predictors in --plan -> audit rc=0
  7.  --resume-from 2 with switched "source" in --plan -> auto-switches source & audit rc=0
  8.  Flexible plan aliases (group, target, predictors) + missing column -> skipped_missing_column, audit rc=0
  9.  UCI Concrete-style numeric-only + row_id + duplicates + outliers -> row_id excluded, multi-OLS VIF/std_beta/F, 3-way sensitivity, audit rc=0
  10. UCI Wine-style integer-coded target (1,2,3) + 6 numeric features -> target categorical, feature_screening BH-FDR, audit rc=0
  11. Sparse .xlsx input -> parsed cleanly, audit rc=0
  12. Empty-table SQLite -> rc=0, status='partial', error_type='empty_table'
  13. Corrupted .db bytes -> rc=0, error_type='database_connection_failed'
  14. --stop-after 1 -> auto_analysis_plan.json created, stage2_clean.json absent
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
PIPE = str(SCRIPTS / "run_multistep_pipeline.py")
AUDIT = str(SCRIPTS / "audit_pipeline.py")


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def _make_iris_db(db_path: Path, with_dict_table: bool = False, dotted: bool = False, extra_table: bool = False) -> None:
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    if with_dict_table:
        cur.execute("CREATE TABLE data_dictionary (field TEXT, description TEXT);")
        cur.executemany("INSERT INTO data_dictionary VALUES (?, ?);", [
            ("species", "Iris taxonomic class"),
            ("petal_length", "Petal length in cm"),
        ])
    c_sep = "sepal.length" if dotted else "sepal_length"
    c_pet = "petal.length" if dotted else "petal_length"
    c_wid = "sepal.width" if dotted else "sepal_width"
    cur.execute(f'CREATE TABLE iris (species TEXT, "{c_sep}" REAL, "{c_wid}" REAL, "{c_pet}" REAL);')
    cur.executemany("INSERT INTO iris VALUES (?, ?, ?, ?);", [
        ("setosa", 5.1, 3.5, 1.4), ("setosa", 5.1, 3.5, 1.4), ("setosa", 4.9, 3.0, 1.4), ("setosa", 4.7, 3.2, 1.3), ("setosa", 5.0, 3.6, 1.5),
        ("versicolor", 7.0, 3.2, 4.7), ("versicolor", 6.4, 3.2, 4.5), ("versicolor", 6.9, 3.1, 4.9), ("versicolor", 5.5, 2.3, 4.0), ("versicolor", 6.5, 2.8, 4.6),
        ("virginica", 6.3, 3.3, 6.0), ("virginica", 5.8, 2.7, 5.1), ("virginica", 7.1, 3.0, 5.9), ("virginica", 6.3, 2.9, 5.6), ("virginica", 6.5, 3.0, 5.8),
    ])
    if extra_table:
        cur.execute("CREATE TABLE alt_measurements (grp TEXT, val REAL);")
        cur.executemany("INSERT INTO alt_measurements VALUES (?, ?);", [
            ("A", 10.1), ("A", 10.4), ("A", 9.8), ("A", 10.2), ("A", 10.0),
            ("B", 15.2), ("B", 14.9), ("B", 15.5), ("B", 15.1), ("B", 15.3),
        ])
    conn.commit()
    conn.close()


def _make_sparse_xlsx(xlsx_path: Path) -> None:
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="data" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    ss_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="5" uniqueCount="5">'
        '<si><t>group</t></si><si><t>x</t></si><si><t>y</t></si>'
        '<si><t>ctrl</t></si><si><t>treat</t></si></sst>'
    )
    # Deliberately omit empty cell B5 in one row to exercise sparse cell refs
    rows_data = [
        (1, [("A", "s", "0"), ("B", "s", "1"), ("C", "s", "2")]),
        (2, [("A", "s", "3"), ("B", "n", "1.0"), ("C", "n", "10.2")]),
        (3, [("A", "s", "3"), ("B", "n", "2.0"), ("C", "n", "10.8")]),
        (4, [("A", "s", "3"), ("B", "n", "3.0"), ("C", "n", "11.1")]),
        (5, [("A", "s", "3"), ("C", "n", "10.5")]),
        (6, [("A", "s", "3"), ("B", "n", "5.0"), ("C", "n", "11.4")]),
        (7, [("A", "s", "4"), ("B", "n", "1.5"), ("C", "n", "18.2")]),
        (8, [("A", "s", "4"), ("B", "n", "2.5"), ("C", "n", "19.0")]),
        (9, [("A", "s", "4"), ("B", "n", "3.5"), ("C", "n", "18.7")]),
        (10, [("A", "s", "4"), ("B", "n", "4.5"), ("C", "n", "19.4")]),
        (11, [("A", "s", "4"), ("B", "n", "5.5"), ("C", "n", "18.9")]),
    ]
    r_xml = []
    for rno, cells in rows_data:
        c_xml = "".join(f'<c r="{col}{rno}" t="{ct}"><v>{val}</v></c>' for col, ct, val in cells)
        r_xml.append(f'<row r="{rno}">{c_xml}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(r_xml)}</sheetData></worksheet>'
    )
    with zipfile.ZipFile(str(xlsx_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)

        # --- Tests 1-3: Full SQLite 3-group run, --resume-from 3, negative report tamper ---
        in1, w1, o1 = root / "t1_in", root / "t1_w", root / "t1_o"
        in1.mkdir(); w1.mkdir(); o1.mkdir()
        _make_iris_db(in1 / "iris_bezdek.db")
        (in1 / "case.json").write_text(json.dumps({
            "case_id": "self-test-agent-6aefb2fd",
            "group_col": "species",
            "target_col": "petal_length",
            "output_contract": {"required_fields": ["case_id", "backfilled_metrics", "status", "sources", "uncertainty", "sql_queries", "cleaning_rules", "sensitivity_report"]},
        }), encoding="utf-8")

        run([sys.executable, PIPE, "--input-dir", str(in1), "--work-dir", str(w1), "--out-dir", str(o1), "--seed", "42"])
        run([sys.executable, AUDIT, "--work-dir", str(w1), "--out-dir", str(o1), "--case", str(in1 / "case.json")], expect=0)
        assert (o1 / "sql_audit_log.sql").is_file() and (o1 / "cleaning_rules.json").is_file()
        assert (o1 / "cleaned_dataset_no_outliers.csv").is_file()

        run([sys.executable, PIPE, "--input-dir", str(in1), "--work-dir", str(w1), "--out-dir", str(o1), "--resume-from", "3", "--seed", "42"])
        run([sys.executable, AUDIT, "--work-dir", str(w1), "--out-dir", str(o1), "--case", str(in1 / "case.json")], expect=0)

        rep_p = o1 / "analysis_report.md"
        orig = rep_p.read_text(encoding="utf-8")
        s5 = json.loads((w1 / "stage5_report_audit.json").read_text(encoding="utf-8"))
        tmean = str(s5["backfilled_metrics"]["target_mean"])
        rep_p.write_text(orig.replace(f"`target_mean`: {tmean}", "`target_mean`: 999.99"), encoding="utf-8")
        run([sys.executable, AUDIT, "--work-dir", str(w1), "--out-dir", str(o1), "--case", str(in1 / "case.json")], expect=1)

        # --- Test 4: Multi-table DB (with data_dictionary) + CSV snapshot reconciliation + sql_audit_log ---
        in_a, wa, oa = root / "ta_in", root / "ta_w", root / "ta_o"
        in_a.mkdir(); wa.mkdir(); oa.mkdir()
        _make_iris_db(in_a / "bundle.db", with_dict_table=True, extra_table=True)
        (in_a / "iris_snapshot.csv").write_text(
            "SPECIES,Sepal_Length (cm),Sepal_Width (cm),Petal_Length (cm)\n"
            + "\n".join(f"{r[0]},{r[1]},{r[2]},{r[3]}" for r in [
                ("setosa", 5.1, 3.5, 1.4), ("setosa", 5.1, 3.5, 1.4), ("setosa", 4.9, 3.0, 1.4), ("setosa", 4.7, 3.2, 1.3), ("setosa", 5.0, 3.6, 1.5),
                ("versicolor", 7.0, 3.2, 4.7), ("versicolor", 6.4, 3.2, 4.5), ("versicolor", 6.9, 3.1, 4.9), ("versicolor", 5.5, 2.3, 4.0), ("versicolor", 6.5, 2.8, 4.6),
                ("virginica", 6.3, 3.3, 6.0), ("virginica", 5.8, 2.7, 5.1), ("virginica", 7.1, 3.0, 5.9), ("virginica", 6.3, 2.9, 5.6), ("virginica", 6.5, 3.0, 5.8),
            ]) + "\n",
            encoding="utf-8",
        )
        (in_a / "case.json").write_text(json.dumps({"case_id": "test-4-reconcile"}), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_a), "--work-dir", str(wa), "--out-dir", str(oa)])
        s1a = json.loads((wa / "stage1_ingest.json").read_text(encoding="utf-8"))
        assert s1a["chosen_source"]["table"] == "iris", f"Expected table 'iris', got {s1a['chosen_source']}"
        assert s1a["cross_source_reconciliation"][0]["status"] == "consistent"
        assert (oa / "sql_audit_log.sql").is_file()
        run([sys.executable, AUDIT, "--work-dir", str(wa), "--out-dir", str(oa), "--case", str(in_a / "case.json")], expect=0)

        # --- Test 5: Dotted column names + 2 group_compare on DIFFERENT targets -> audit rc=0 ---
        in_dot, w_dot, o_dot = root / "tdot_in", root / "tdot_w", root / "tdot_o"
        in_dot.mkdir(); w_dot.mkdir(); o_dot.mkdir()
        _make_iris_db(in_dot / "iris_dotted.db", dotted=True)
        (in_dot / "case.json").write_text(json.dumps({"case_id": "test-5-dotted"}), encoding="utf-8")
        plan_dot = root / "plan_dot.json"
        plan_dot.write_text(json.dumps({
            "source": "iris_dotted.db::iris",
            "group_cols": ["species"],
            "target_cols": ["petal.length"],
            "questions": [
                {"id": "Q1", "text": "Compare petal.length", "type": "group_compare", "group_col": "species", "target_col": "petal.length"},
                {"id": "Q2", "text": "Compare sepal.length", "type": "group_compare", "group_col": "species", "target_col": "sepal.length"},
            ],
        }), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_dot), "--work-dir", str(w_dot), "--out-dir", str(o_dot), "--plan", str(plan_dot)])
        run([sys.executable, AUDIT, "--work-dir", str(w_dot), "--out-dir", str(o_dot), "--case", str(in_dot / "case.json")], expect=0)

        # --- Test 6: Custom regression with subset of predictors in --plan -> audit rc=0 ---
        plan_sub = root / "plan_sub.json"
        plan_sub.write_text(json.dumps({
            "source": "iris_dotted.db::iris",
            "questions": [
                {"id": "Q1", "text": "Subset OLS", "type": "regression", "target_col": "petal.length", "predictor_cols": ["sepal.length", "sepal.width"]},
            ],
        }), encoding="utf-8")
        w6, o6 = root / "t6_w", root / "t6_o"
        w6.mkdir(); o6.mkdir()
        run([sys.executable, PIPE, "--input-dir", str(in_dot), "--work-dir", str(w6), "--out-dir", str(o6), "--plan", str(plan_sub)])
        run([sys.executable, AUDIT, "--work-dir", str(w6), "--out-dir", str(o6), "--case", str(in_dot / "case.json")], expect=0)

        # --- Test 7: --resume-from 2 with switched "source" in --plan -> auto-switches & audit rc=0 ---
        plan_sw = root / "plan_sw.json"
        plan_sw.write_text(json.dumps({
            "source": "bundle.db::alt_measurements",
            "group_cols": ["grp"],
            "target_cols": ["val"],
            "questions": [
                {"id": "Q1", "text": "Compare val by grp", "type": "group_compare", "group": "grp", "target": "val"},
            ],
        }), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_a), "--work-dir", str(wa), "--out-dir", str(oa), "--plan", str(plan_sw), "--resume-from", "2"])
        s1_sw = json.loads((wa / "stage1_ingest.json").read_text(encoding="utf-8"))
        assert s1_sw["chosen_source"]["table"] == "alt_measurements", f"Auto-switch failed: {s1_sw['chosen_source']}"
        run([sys.executable, AUDIT, "--work-dir", str(wa), "--out-dir", str(oa), "--case", str(in_a / "case.json")], expect=0)

        # --- Test 8: Flexible plan aliases + missing column -> skipped_missing_column, audit rc=0 ---
        w8, o8 = root / "t8_w", root / "t8_o"
        w8.mkdir(); o8.mkdir()
        plan_8 = root / "plan_8.json"
        plan_8.write_text(json.dumps({
            "source": "bundle.db::iris",
            "questions": [
                {"id": "Q1", "text": "Alias group compare", "type": "group_compare", "group": "species", "outcome": "petal_length"},
                {"id": "Q2", "text": "Missing col test", "type": "correlation", "x_col": "nonexistent_col", "y_col": "petal_length"},
                {"id": "Q3", "text": "Alias corr", "type": "correlation", "predictors": ["sepal_length", "sepal_width"], "target": "petal_length"},
            ],
        }), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_a), "--work-dir", str(w8), "--out-dir", str(o8), "--plan", str(plan_8)])
        s3_8 = json.loads((w8 / "stage3_stats.json").read_text(encoding="utf-8"))
        qmap = {q["id"]: q for q in s3_8["question_results"]}
        assert qmap["Q2"]["status"] == "skipped_missing_column" and qmap["Q1"]["status"] == "ok" and qmap["Q3"]["status"] == "ok"
        run([sys.executable, AUDIT, "--work-dir", str(w8), "--out-dir", str(o8), "--case", str(in_a / "case.json")], expect=0)

        # --- Test 9: Concrete-style numeric-only + row_id + duplicates + outliers -> OLS VIF/std_beta/F, 3-way sensitivity ---
        in_c, wc, oc = root / "tc_in", root / "tc_w", root / "tc_o"
        in_c.mkdir(); wc.mkdir(); oc.mkdir()
        (in_c / "case.json").write_text(json.dumps({"case_id": "test-9-concrete"}), encoding="utf-8")
        lines_c = ["row_id,cement,water,age,strength"]
        for i in range(1, 23):
            cem = 200 + i * 12
            wat = 150 + (i % 5) * 8
            age = 7 + (i % 4) * 7
            strength = round(0.08 * cem - 0.12 * wat + 0.35 * age + (i % 3) * 0.7, 2)
            if i == 22:
                strength = 180.0  # clear outlier
            lines_c.append(f"{i},{cem},{wat},{age},{strength}")
        # Add an exact duplicate row (row_id identical)
        lines_c.append(lines_c[2])
        (in_c / "concrete.csv").write_text("\n".join(lines_c) + "\n", encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_c), "--work-dir", str(wc), "--out-dir", str(oc)])
        s1c = json.loads((wc / "stage1_ingest.json").read_text(encoding="utf-8"))
        assert "row_id" not in s1c["numeric_columns"], "row_id must be excluded as id role!"
        s3c = json.loads((wc / "stage3_stats.json").read_text(encoding="utf-8"))
        ols_c = s3c["primary"]["multi_ols"]
        assert ols_c["status"] == "ok" and ols_c.get("f_stat") is not None
        assert any(cr.get("vif") is not None and cr.get("std_beta") is not None for cr in ols_c["coefficients"][1:])
        assert s3c["outlier_trimmed_sensitivity"] is not None
        rep_c = (oc / "analysis_report.md").read_text(encoding="utf-8")
        assert "Std Beta" in rep_c and "VIF" in rep_c and "Outlier-Trimmed" in rep_c
        assert (oc / "figure_q1_regression.svg").is_file() and (oc / "figure_q2_correlation.svg").is_file()
        run([sys.executable, AUDIT, "--work-dir", str(wc), "--out-dir", str(oc), "--case", str(in_c / "case.json")], expect=0)

        # --- Test 10: Wine-style integer-coded target (1,2,3) + 6 numeric features -> feature_screening BH-FDR ---
        in_wn, w_wn, o_wn = root / "twn_in", root / "twn_w", root / "twn_o"
        in_wn.mkdir(); w_wn.mkdir(); o_wn.mkdir()
        (in_wn / "case.json").write_text(json.dumps({"case_id": "test-10-wine"}), encoding="utf-8")
        lines_wn = ["target,alcohol,malic_acid,flavanoids,color_intensity,hue,proline"]
        for cls in (1, 2, 3):
            for k in range(8):
                lines_wn.append(f"{cls},{11.5+cls+k*0.1:.2f},{1.5+cls*0.4+k*0.05:.2f},{3.2-cls*0.7+k*0.08:.2f},{2.0+cls*1.6+k*0.15:.2f},{1.2-cls*0.15+k*0.02:.2f},{400+cls*260+k*20}")
        (in_wn / "wine.csv").write_text("\n".join(lines_wn) + "\n", encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_wn), "--work-dir", str(w_wn), "--out-dir", str(o_wn)])
        s1wn = json.loads((w_wn / "stage1_ingest.json").read_text(encoding="utf-8"))
        assert "target" in s1wn["categorical_columns"], f"Expected Wine 'target' to be categorical, got {s1wn['column_roles']}"
        s3wn = json.loads((w_wn / "stage3_stats.json").read_text(encoding="utf-8"))
        assert len(s3wn["primary"]["feature_screening"]) == 6
        assert "p_bh_fdr" in s3wn["primary"]["feature_screening"][0]
        run([sys.executable, AUDIT, "--work-dir", str(w_wn), "--out-dir", str(o_wn), "--case", str(in_wn / "case.json")], expect=0)

        # --- Test 11: Sparse .xlsx input -> parsed cleanly, audit rc=0 ---
        in_x, wx, ox = root / "tx_in", root / "tx_w", root / "tx_o"
        in_x.mkdir(); wx.mkdir(); ox.mkdir()
        _make_sparse_xlsx(in_x / "experiment.xlsx")
        (in_x / "case.json").write_text(json.dumps({"case_id": "test-11-xlsx"}), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_x), "--work-dir", str(wx), "--out-dir", str(ox)])
        s1x = json.loads((wx / "stage1_ingest.json").read_text(encoding="utf-8"))
        assert s1x["chosen_source"]["kind"] == "xlsx" and s1x["rows_raw"] == 10
        assert s1x["null_counts"]["x"] == 1
        run([sys.executable, AUDIT, "--work-dir", str(wx), "--out-dir", str(ox), "--case", str(in_x / "case.json")], expect=0)

        # --- Test 12: Empty table DB -> rc=0, result.status='partial', stage1.error_type='empty_table' ---
        in_d, wd, od = root / "td_in", root / "td_w", root / "td_o"
        in_d.mkdir(); wd.mkdir(); od.mkdir()
        conn = sqlite3.connect(str(in_d / "empty.db"))
        conn.execute("CREATE TABLE empty_tbl (a INT, b REAL);")
        conn.commit(); conn.close()
        (in_d / "case.json").write_text(json.dumps({"case_id": "test-12-empty"}), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_d), "--work-dir", str(wd), "--out-dir", str(od)], expect=0)
        assert json.loads((od / "result.json").read_text(encoding="utf-8"))["status"] == "partial"
        assert json.loads((wd / "stage1_ingest.json").read_text(encoding="utf-8"))["error_type"] == "empty_table"

        # --- Test 13: Corrupted .db -> rc=0, error_type='database_connection_failed' ---
        in_e, we, oe = root / "te_in", root / "te_w", root / "te_o"
        in_e.mkdir(); we.mkdir(); oe.mkdir()
        (in_e / "corrupt.db").write_bytes(b"\x00\xffNOT_A_VALID_SQLITE_FILE_HEADER_12345")
        (in_e / "case.json").write_text(json.dumps({"case_id": "test-13-corrupt"}), encoding="utf-8")
        run([sys.executable, PIPE, "--input-dir", str(in_e), "--work-dir", str(we), "--out-dir", str(oe)], expect=0)
        assert json.loads((we / "stage1_ingest.json").read_text(encoding="utf-8"))["error_type"] == "database_connection_failed"

        # --- Test 14: --stop-after 1 -> auto_analysis_plan.json created, stage2_clean.json absent ---
        wf, of = root / "tf_w", root / "tf_o"
        wf.mkdir(); of.mkdir()
        run([sys.executable, PIPE, "--input-dir", str(in_a), "--work-dir", str(wf), "--out-dir", str(of), "--stop-after", "1"], expect=0)
        assert (wf / "auto_analysis_plan.json").is_file()
        assert not (wf / "stage2_clean.json").exists()

    print("ALL 14 DATA-MULTISTEP-ANALYSIS-AGENT V3 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
