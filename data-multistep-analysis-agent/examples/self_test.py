#!/usr/bin/env python3
"""Offline dual-env self-test for data-multistep-analysis-agent v5."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=False)


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)

        # ---- CASE 1: Concrete-like continuous multivariable SQLite + dict + 25 exact duplicates ----
        in1, wk1, out1 = td / "in1", td / "wk1", td / "out1"
        in1.mkdir()
        db1 = in1 / "concrete.db"
        conn = sqlite3.connect(str(db1))
        conn.execute("CREATE TABLE data_dictionary (field_name TEXT, unit TEXT)")
        conn.execute("INSERT INTO data_dictionary VALUES ('strength', 'MPa')")
        conn.execute("CREATE TABLE concrete_data (cement REAL, slag REAL, water REAL, age REAL, strength REAL)")
        rows = []
        for i in range(60):
            cem = 180 + i * 5.0
            slag = (i % 6) * 30.0
            wat = 210 - (i % 7) * 5.0
            age = 7 + (i % 4) * 21.0
            strg = round(12.0 + 0.08 * cem + 0.04 * slag - 0.14 * wat + 0.25 * age + (i % 5) * 0.7, 3)
            rows.append((cem, slag, wat, age, strg))
        rows.extend(rows[:5])  # exact duplicates
        conn.executemany("INSERT INTO concrete_data VALUES (?, ?, ?, ?, ?)", rows)
        conn.commit()
        conn.close()
        (in1 / "case.json").write_text(json.dumps({"case_id": "agent-v5-concrete", "output_contract": {"required_fields": ["summary_metrics"]}}), encoding="utf-8")

        p = _run([sys.executable, str(SCRIPTS / "run_multistep_pipeline.py"), "--input-dir", str(in1), "--work-dir", str(wk1), "--out-dir", str(out1)])
        assert p.returncode == 0, f"Concrete pipeline failed:\n{p.stdout}\n{p.stderr}"
        s3 = json.loads((wk1 / "stage3_stats.json").read_text(encoding="utf-8"))
        assert s3["primary"]["multivariable_ols"]["r2"] > 0.90
        assert "se_hc3" in s3["primary"]["multivariable_ols"]["coefficients"][0]
        assert s3["deduplicated_sensitivity"]["row_count"] == 60
        assert (out1 / "sql_audit_log.sql").is_file() and (out1 / "cleaned_dataset_dedup.csv").is_file() and (out1 / "reproduce.sh").is_file()

        a1 = _run([sys.executable, str(SCRIPTS / "audit_pipeline.py"), "--work-dir", str(wk1), "--out-dir", str(out1), "--case", str(in1 / "case.json")])
        assert a1.returncode == 0, f"Concrete audit failed:\n{a1.stdout}\n{a1.stderr}"

        # Resume from stage 3 check
        pr = _run([sys.executable, str(SCRIPTS / "run_multistep_pipeline.py"), "--input-dir", str(in1), "--work-dir", str(wk1), "--out-dir", str(out1), "--resume-from", "3"])
        assert pr.returncode == 0, pr.stderr

        # Negative drift check on backfill_manifest.json
        bm_p = wk1 / "backfill_manifest.json"
        bm = json.loads(bm_p.read_text(encoding="utf-8"))
        bm["target_mean"]["value"] = 99999.0
        bm_p.write_text(json.dumps(bm), encoding="utf-8")
        ab = _run([sys.executable, str(SCRIPTS / "audit_pipeline.py"), "--work-dir", str(wk1), "--out-dir", str(out1)])
        assert ab.returncode != 0 and "drift" in ab.stdout.lower()

        # ---- CASE 2: Wine/Iris-like 3-class integer-coded SQLite w/ id col & dotted column name ----
        in2, wk2, out2 = td / "in2", td / "wk2", td / "out2"
        in2.mkdir()
        db2 = in2 / "wine_iris.sqlite"
        conn = sqlite3.connect(str(db2))
        conn.execute('CREATE TABLE samples (id INTEGER, target INTEGER, "sepal.length" REAL, "petal.length" REAL)')
        grows = []
        idx = 1
        for cls, sl, pl in ((0, 5.0, 1.4), (1, 5.9, 4.3), (2, 6.6, 5.5)):
            for j in range(12):
                grows.append((idx, cls, round(sl + (j - 5.5) * 0.06, 3), round(pl + (j - 5.5) * 0.08, 3)))
                idx += 1
        conn.executemany("INSERT INTO samples VALUES (?, ?, ?, ?)", grows)
        conn.commit()
        conn.close()
        (in2 / "case.json").write_text(json.dumps({"case_id": "agent-v5-grouped"}), encoding="utf-8")

        p2 = _run([sys.executable, str(SCRIPTS / "run_multistep_pipeline.py"), "--input-dir", str(in2), "--work-dir", str(wk2), "--out-dir", str(out2)])
        assert p2.returncode == 0, f"Grouped pipeline failed:\n{p2.stdout}\n{p2.stderr}"
        s1_2 = json.loads((wk2 / "stage1_ingest.json").read_text(encoding="utf-8"))
        assert "id" in s1_2["id_columns_excluded"] and "target" in s1_2["categorical_columns"]
        a2 = _run([sys.executable, str(SCRIPTS / "audit_pipeline.py"), "--work-dir", str(wk2), "--out-dir", str(out2), "--case", str(in2 / "case.json")])
        assert a2.returncode == 0, f"Grouped audit failed:\n{a2.stdout}\n{a2.stderr}"

    print("PASS: data-multistep-analysis-agent v5 self_test (Concrete OLS+HC3+3-track + Wine/Iris int-class+dotted col + resume-from 3 + drift guard)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
