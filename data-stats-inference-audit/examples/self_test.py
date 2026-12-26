#!/usr/bin/env python3
"""Offline self-test for data-stats-inference-audit v4 (Co-Pilot statistical toolkit)."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import inspect_stats_case as isc  # noqa: E402
import stats_toolkit as st  # noqa: E402
import validate_stats_result as vsr  # noqa: E402


def run_tests() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        in1, wk1, out1 = td / "in1", td / "wk1", td / "out1"
        in1.mkdir(); wk1.mkdir(); out1.mkdir()

        db_p = in1 / "wine.sqlite"
        con = sqlite3.connect(db_p)
        con.execute("CREATE TABLE wine (row_id INTEGER, target INTEGER, f1 REAL, f2 REAL)")
        rows_raw = []
        rid = 1
        for cls_i, b1, b2 in ((0, 10.0, 2.0), (1, 13.0, 2.1), (2, 16.0, 5.0)):
            for k in range(12):
                r = (rid, cls_i, b1 + k * 0.1, b2 + k * 0.05)
                con.execute("INSERT INTO wine VALUES (?, ?, ?, ?)", r)
                rows_raw.append({"row_id": str(r[0]), "target": str(r[1]), "f1": str(r[2]), "f2": str(r[3])})
                rid += 1
        con.execute("CREATE TABLE data_dictionary (column TEXT, unit TEXT)")
        con.execute("INSERT INTO data_dictionary VALUES ('f1', 'mg/L')")
        con.commit(); con.close()
        (in1 / "case.json").write_text(json.dumps({"case_id": "stats-v4-01", "output_contract": {"required_fields": ["key_finding"]}}), encoding="utf-8")

        prof = isc.inspect_stats_case(in1)
        assert prof["has_sqlite"] and len(prof["reference_tables"]) == 1
        assert "target" in prof["data_tables"][0]["categorical_columns"]
        assert prof["data_tables"][0]["id_columns"] == ["row_id"]
        assert prof["combined_units"]["f1"] == "mg/L"
        st.write_strict_json(wk1 / "stats_profile.json", prof)

        with st.SQLAuditConnection(db_p, out1 / "sql_audit_log.sql") as db:
            wrows = db.query_dicts("SELECT * FROM wine")
        scr = st.screen_features(wrows, "target", ["f1", "f2"])
        assert len(scr) == 2 and scr[0]["eta2"] >= scr[1]["eta2"] and scr[0]["p_bh"] < 1e-4

        ols = st.ols_regression(wrows, "f1", ["f2", "target"])
        assert ols["r2"] > 0.9 and ols["residual_diagnostics"]["breusch_pagan_p"] is not None
        assert all(c["se_hc3"] > 0 for c in ols["coefficients"])

        pt = st.paired_test([10.0, 11.0, 12.0, 13.0, 14.0], [9.0, 10.2, 11.1, 12.0, 13.2])
        assert pt["p_t"] < 0.01 and pt["cohens_dz"] > 1.0
        fi = st.fisher_2x2(12, 2, 3, 11)
        assert fi["odds_ratio"] > 5.0 and len(fi["or_ci95"]) == 2

        st.write_strict_json(out1 / "statistical_results.json", {"screening": scr, "ols": ols})
        reg = st.BackfillRegistry()
        reg.register("OLS R2", ols["r2"], ["ols", "r2"])
        reg.save(out1 / "backfill_manifest.json")
        (out1 / "statistical_report.md").write_text(f"# Statistical Report\n- OLS R2 = {ols['r2']:.6f}\n- Practical significance noted.\n", encoding="utf-8")
        st.write_strict_json(out1 / "result.json", {"case_id": "stats-v4-01", "status": "success", "key_finding": "verified", "custom_keep": 1})

        val = vsr.validate(wk1 / "stats_profile.json", out1)
        assert val["passed"] and val["backfill_checked"] == 1, f"Validation failed: {val}"

        # Negative guard 1: backfill drift caught
        (out1 / "statistical_report.md").write_text("# Drifted\n- OLS R2 = 0.0123\n", encoding="utf-8")
        v_bad = vsr.validate(wk1 / "stats_profile.json", out1)
        assert not v_bad["passed"] and any("drift" in e.lower() for e in v_bad["errors"])

        # Negative guard 2: raw NaN token caught
        (out1 / "statistical_results.json").write_text('{"x": NaN}', encoding="utf-8")
        v_nan = vsr.validate(wk1 / "stats_profile.json", out1)
        assert not v_nan["passed"] and any("non-finite" in e.lower() for e in v_nan["errors"])

    print("PASS: data-stats-inference-audit v4 self_test (SQLite+dict, Wine class, sorted screening, OLS+HC3+BP+VIF, paired/Fisher 2x2, zero-drift backfill, 2 negative guards)!")


if __name__ == "__main__":
    run_tests()
