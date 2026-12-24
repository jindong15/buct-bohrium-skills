#!/usr/bin/env python3
"""Zero-dependency v3 comprehensive positive & negative self-test for data-stats-inference-audit."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
INSPECT = str(SCRIPTS / "inspect_stats_case.py")
RUN = str(SCRIPTS / "run_statistical_analysis.py")
VALIDATE = str(SCRIPTS / "validate_stats_result.py")


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)

        # ===== Test 1: SQLite Iris-like 3-group + data_dictionary + CSV parity + --target-cols + sql_audit_log =====
        in1, w1, o1 = root / "in1", root / "w1", root / "o1"
        in1.mkdir(); w1.mkdir(); o1.mkdir()
        db1 = in1 / "iris.db"
        conn = sqlite3.connect(str(db1))
        cur = conn.cursor()
        cur.execute("CREATE TABLE data_dictionary (column_name TEXT, unit TEXT, description TEXT);")
        cur.executemany("INSERT INTO data_dictionary VALUES (?, ?, ?);", [
            ("sepal_len", "cm", "Sepal length"),
            ("petal_len", "cm", "Petal length"),
        ])
        cur.execute("CREATE TABLE iris (species TEXT, sepal_len REAL, petal_len REAL, extra_feat REAL);")
        iris_rows = [
            ("setosa", 5.1, 1.4, 0.2), ("setosa", 5.1, 1.4, 0.2), ("setosa", 4.9, 1.4, 0.2), ("setosa", 4.7, 1.3, 0.2), ("setosa", 5.0, 1.5, 0.3),
            ("versicolor", 7.0, 4.7, 1.4), ("versicolor", 6.4, 4.5, 1.5), ("versicolor", 6.9, 4.9, 1.5), ("versicolor", 5.5, 4.0, 1.3), ("versicolor", 6.5, 4.6, 1.5),
            ("virginica", 6.3, 6.0, 2.5), ("virginica", 5.8, 5.1, 1.9), ("virginica", 7.1, 5.9, 2.1), ("virginica", 6.3, 5.6, 1.8), ("virginica", 6.5, 5.8, 2.2),
        ]
        cur.executemany("INSERT INTO iris VALUES (?, ?, ?, ?);", iris_rows)
        conn.commit(); conn.close()
        (in1 / "iris_snapshot.csv").write_text(
            "species,sepal_len,petal_len,extra_feat\n" + "\n".join(f"{a},{b},{c},{d}" for a, b, c, d in iris_rows) + "\n",
            encoding="utf-8",
        )
        (in1 / "case.json").write_text(json.dumps({
            "case_id": "test-1-iris-v3",
            "group_col": "species",
            "target_col": "petal_len",
            "output_contract": {"required_fields": ["case_id", "status", "sources", "uncertainty", "sql_log", "descriptives", "effect_size"]},
        }), encoding="utf-8")

        run([sys.executable, INSPECT, "--input-dir", str(in1), "--out-dir", str(w1)])
        prof1 = json.loads((w1 / "stats_profile.json").read_text(encoding="utf-8"))
        assert prof1["snapshot_parity"]["row_count_match"] is True
        assert prof1["dictionary_units"]["petal_len"]["unit"] == "cm"

        run([sys.executable, RUN, "--profile", str(w1 / "stats_profile.json"), "--out-dir", str(o1), "--target-cols", "sepal_len,petal_len", "--seed", "42"])
        run([sys.executable, VALIDATE, "--profile", str(w1 / "stats_profile.json"), "--stats-json", str(o1 / "statistical_results.json"),
             "--report", str(o1 / "statistical_report.md"), "--result", str(o1 / "result.json"), "--case", str(in1 / "case.json")], expect=0)
        st1 = json.loads((o1 / "statistical_results.json").read_text(encoding="utf-8"))
        scr_feats = {x["feature"] for x in st1["primary_analysis"]["multi_feature_group_comparisons"]}
        assert scr_feats == {"sepal_len", "petal_len"}, f"--target-cols filter not honored: {scr_feats}"
        assert (o1 / "sql_audit_log.sql").is_file() and (o1 / "reproduce.sh").is_file()
        rep1 = (o1 / "statistical_report.md").read_text(encoding="utf-8")
        assert "Per-Group Summary & Normality Table" in rep1 and "`cm`" in rep1

        # ===== Test 2: Concrete-style continuous + row_id + duplicates + outlier -> OLS residual diagnostics + HC3 + 3-way sens =====
        in2, w2, o2 = root / "in2", root / "w2", root / "o2"
        in2.mkdir(); w2.mkdir(); o2.mkdir()
        lines2 = ["row_id,cement (kg/m3),water (kg/m3),age (d),strength (MPa)"]
        for i in range(1, 25):
            cem = 200 + i * 11
            wat = 145 + (i % 5) * 9
            age = 7 + (i % 4) * 14
            st_v = round(0.08 * cem - 0.11 * wat + 0.32 * age + (i % 3) * 0.8, 2)
            if i == 24:
                st_v = 190.0  # clear outlier
            lines2.append(f"{i},{cem},{wat},{age},{st_v}")
        lines2.append(lines2[2])  # exact duplicate
        (in2 / "concrete.csv").write_text("\n".join(lines2) + "\n", encoding="utf-8")
        (in2 / "case.json").write_text(json.dumps({"case_id": "test-2-concrete-v3"}), encoding="utf-8")

        run([sys.executable, INSPECT, "--input-dir", str(in2), "--out-dir", str(w2)])
        run([sys.executable, RUN, "--profile", str(w2 / "stats_profile.json"), "--out-dir", str(o2)])
        run([sys.executable, VALIDATE, "--profile", str(w2 / "stats_profile.json"), "--stats-json", str(o2 / "statistical_results.json"),
             "--report", str(o2 / "statistical_report.md"), "--result", str(o2 / "result.json"), "--case", str(in2 / "case.json")], expect=0)
        st2 = json.loads((o2 / "statistical_results.json").read_text(encoding="utf-8"))
        assert "row_id" in st2["source_metadata"]["id_columns"]
        assert "row_id" not in st2["primary_analysis"]["descriptives"]
        ols2 = st2["primary_analysis"]["multivariable_ols"]
        assert ols2["residual_diagnostics"]["breusch_pagan"]["p_value"] is not None
        assert ols2["residual_diagnostics"]["max_cooks_d"] >= 0.0
        assert all("se_hc3" in cf and "p_hc3" in cf for cf in ols2["coefficients"])
        assert st2["deduplicated_sensitivity_analysis"] is not None and st2["outlier_trimmed_sensitivity_analysis"] is not None

        # ===== Test 3: Wine-style integer-coded `y` (1,2,3) -> sorted multi-feature screening =====
        in3, w3, o3 = root / "in3", root / "w3", root / "o3"
        in3.mkdir(); w3.mkdir(); o3.mkdir()
        lines3 = ["y,alcohol,flavanoids,color_intensity,proline,hue"]
        for cls in (1, 2, 3):
            for k in range(8):
                lines3.append(f"{cls},{11.5+cls+k*0.1:.2f},{3.2-cls*0.7+k*0.08:.2f},{2.0+cls*1.5+k*0.12:.2f},{400+cls*250+k*15},{1.2-cls*0.15+k*0.02:.2f}")
        (in3 / "wine.csv").write_text("\n".join(lines3) + "\n", encoding="utf-8")
        (in3 / "case.json").write_text(json.dumps({"case_id": "test-3-wine-v3"}), encoding="utf-8")
        run([sys.executable, INSPECT, "--input-dir", str(in3), "--out-dir", str(w3)])
        prof3 = json.loads((w3 / "stats_profile.json").read_text(encoding="utf-8"))
        assert "y" in prof3["tabular_sources"][0]["categorical_columns"], prof3["tabular_sources"][0]
        run([sys.executable, RUN, "--profile", str(w3 / "stats_profile.json"), "--out-dir", str(o3)])
        run([sys.executable, VALIDATE, "--profile", str(w3 / "stats_profile.json"), "--stats-json", str(o3 / "statistical_results.json"),
             "--report", str(o3 / "statistical_report.md"), "--result", str(o3 / "result.json")], expect=0)
        st3 = json.loads((o3 / "statistical_results.json").read_text(encoding="utf-8"))
        etas = [x["eta_squared"] for x in st3["primary_analysis"]["multi_feature_group_comparisons"]]
        assert etas == sorted(etas, reverse=True) and len(etas) == 5

        # ===== Test 4: Paired + 2x2 Contingency (Fisher exact + OR 95% CI) =====
        in4, w4, o4 = root / "in4", root / "w4", root / "o4"
        in4.mkdir(); w4.mkdir(); o4.mkdir()
        (in4 / "paired_cont.csv").write_text(
            "arm,outcome,pre,post\n"
            "ctrl,no,10.0,10.2\nctrl,no,11.1,11.0\nctrl,no,9.8,10.1\nctrl,yes,10.5,11.8\nctrl,no,10.2,10.3\n"
            "treat,yes,10.1,13.5\ntreat,yes,9.9,13.2\ntreat,yes,10.4,14.1\ntreat,yes,10.0,12.9\ntreat,no,10.3,10.5\n",
            encoding="utf-8",
        )
        (in4 / "case.json").write_text(json.dumps({"case_id": "test-4-paired-cont"}), encoding="utf-8")
        run([sys.executable, INSPECT, "--input-dir", str(in4), "--out-dir", str(w4)])
        run([sys.executable, RUN, "--profile", str(w4 / "stats_profile.json"), "--out-dir", str(o4),
             "--paired-cols", "pre,post", "--contingency-cols", "arm,outcome"])
        run([sys.executable, VALIDATE, "--profile", str(w4 / "stats_profile.json"), "--stats-json", str(o4 / "statistical_results.json"),
             "--report", str(o4 / "statistical_report.md"), "--result", str(o4 / "result.json")], expect=0)
        st4 = json.loads((o4 / "statistical_results.json").read_text(encoding="utf-8"))
        assert "fisher_exact_p" in st4["primary_analysis"]["contingency_analysis"]
        assert st4["primary_analysis"]["paired_analysis"]["n"] == 10

        # ===== Test 5: Empty table & corrupted DB -> rc=0, status='partial' =====
        in_e, w_e, o_e = root / "in_e", root / "w_e", root / "o_e"
        in_e.mkdir(); w_e.mkdir(); o_e.mkdir()
        (in_e / "corrupt.db").write_bytes(b"\x00\xffNOT_A_VALID_SQLITE_DB")
        (in_e / "case.json").write_text(json.dumps({"case_id": "test-5-corrupt"}), encoding="utf-8")
        run([sys.executable, INSPECT, "--input-dir", str(in_e), "--out-dir", str(w_e)])
        run([sys.executable, RUN, "--profile", str(w_e / "stats_profile.json"), "--out-dir", str(o_e)], expect=0)
        assert json.loads((o_e / "result.json").read_text(encoding="utf-8"))["status"] == "partial"

        # ===== Test 6: --sync-result + Negative report drift check =====
        patch_p = root / "patch.json"
        patch_p.write_text(json.dumps({"case_id": "HIJACK", "extra_verified": True}), encoding="utf-8")
        run([sys.executable, RUN, "--out-dir", str(o1), "--sync-result", str(patch_p)], expect=0)
        synced = json.loads((o1 / "result.json").read_text(encoding="utf-8"))
        assert synced["case_id"] == "test-1-iris-v3" and synced["extra_verified"] is True

        bad_rep = w1 / "bad_report.md"
        tmean = str(st1["primary_analysis"]["descriptives"]["petal_len"]["mean"])
        bad_rep.write_text(rep1.replace(f"`target_mean`: {tmean}", "`target_mean`: 999.99"), encoding="utf-8")
        run([sys.executable, VALIDATE, "--profile", str(w1 / "stats_profile.json"), "--stats-json", str(o1 / "statistical_results.json"),
             "--report", str(bad_rep), "--result", str(o1 / "result.json")], expect=1)

    print("ALL DATA-STATS-INFERENCE-AUDIT V3 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
