#!/usr/bin/env python3
"""Offline self-test for data-multistep-analysis-agent v4 (Co-Pilot toolkit)."""

from __future__ import annotations

import csv
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import inspect_workspace as iw  # noqa: E402
import sci_toolkit as stk  # noqa: E402
import verify_deliverables as vd  # noqa: E402


def _write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def run_tests() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)

        # ---- TEST 1: Multivariable regression + exact duplicates + sentinel + dotted name ----
        in1, wk1, out1 = td / "in1", td / "wk1", td / "out1"
        in1.mkdir(); wk1.mkdir(); out1.mkdir()
        rows1 = []
        for i in range(40):
            x1 = float(i % 10) + 1.0
            x2 = float((i * 3) % 11) + 0.5
            y = 10.0 + 2.5 * x1 - 1.2 * x2 + (0.2 if i % 2 == 0 else -0.2)
            rows1.append([i + 1, x1, x2, round(y, 4)])
        # Inject exact duplicate (except row id -> test key_cols) & sentinel
        rows1.append([41, rows1[0][1], rows1[0][2], rows1[0][3]])
        rows1.append([42, 3.0, -999, 15.0])
        _write_csv(in1 / "concrete.csv", ["row_id", "cement (kg/m3)", "water.ratio", "strength (MPa)"], rows1)
        (in1 / "case.json").write_text(json.dumps({
            "case_id": "test-reg-01",
            "output_contract": {"required_fields": ["summary_answer"]},
        }), encoding="utf-8")

        prof1 = iw.inspect_workspace(in1)
        assert prof1["data_tables"][0]["id_columns"] == ["row_id"]
        assert prof1["combined_units"]["strength (MPa)"] == "MPa"
        stk.write_strict_json(wk1 / "case_profile.json", prof1)

        _, raw_rows, _ = iw.read_delimited(in1 / "concrete.csv")
        cl = stk.CleaningLedger(raw_rows).process(
            numeric_cols=["cement (kg/m3)", "water.ratio", "strength (MPa)"],
            key_cols=["cement (kg/m3)", "water.ratio", "strength (MPa)"],
        )
        assert cl["summary"]["exact_duplicates_removed"] == 1
        assert cl["summary"]["sentinel_values_flagged"] == 1
        assert cl["summary"]["zero_silent_imputation"] is True

        ols = stk.ols_regression(cl["dedup_rows"], "strength (MPa)", ["cement (kg/m3)", "water.ratio"])
        assert ols["r2"] > 0.99 and ols["residual_diagnostics"]["breusch_pagan_p"] is not None
        assert any(c["predictor"] == "water.ratio" and c["se_hc3"] > 0 for c in ols["coefficients"])
        sens = stk.three_way_sensitivity(
            cl["flagged_rows"], cl["dedup_rows"], cl["trimmed_rows"],
            lambda rs: {"r2": stk.ols_regression(rs, "strength (MPa)", ["cement (kg/m3)", "water.ratio"]).get("r2")},
        )
        assert sens["full_sample"]["result"]["r2"] is not None

        stk.write_strict_json(out1 / "stats_summary.json", ols)
        reg = stk.BackfillRegistry()
        reg.register("OLS R2", ols["r2"], ["r2"], source_file="stats_summary.json")
        reg.register("water.ratio beta", ols["coefficients"][2]["beta"], ["coefficients", 2, "beta"], source_file="stats_summary.json")
        reg.save(out1 / "backfill_manifest.json")

        if stk.HAS_MPL:
            stk.setup_pub_style()
            fig, ax = stk.plt.subplots(figsize=(5, 4))
            ax.scatter(ols["y_true"], ols["y_pred"], color=stk.OKABE_ITO[0])
            ax.set_xlabel("Observed (MPa)"); ax.set_ylabel("Predicted (MPa)")
            stk.save_pub_figure(fig, out1 / "fig_obs_pred")
        else:
            stk.write_fallback_svg_bars(out1 / "fig_obs_pred.svg", "OLS Fit", ["R2", "AdjR2"], [ols["r2"], ols["adj_r2"]])

        (out1 / "reproduce_analysis.py").write_text("# reproducible test script\n", encoding="utf-8")
        (out1 / "analysis_report.md").write_text(
            f"# Analysis Report\n- OLS R2 = {ols['r2']:.6f}\n- water.ratio beta = {ols['coefficients'][2]['beta']:.6f}\n",
            encoding="utf-8",
        )
        stk.write_strict_json(out1 / "result.json", {"case_id": "test-reg-01", "status": "success", "summary_answer": "verified"})
        v1 = vd.verify(wk1 / "case_profile.json", out1)
        assert v1["passed"], f"TEST 1 verify failed: {v1}"

        # ---- TEST 2: SQLite + Wine integer class detection + ANOVA + SQL audit log ----
        in2, wk2, out2 = td / "in2", td / "wk2", td / "out2"
        in2.mkdir(); wk2.mkdir(); out2.mkdir()
        db_p = in2 / "wine.sqlite"
        con = sqlite3.connect(db_p)
        con.execute("CREATE TABLE wine (target INTEGER, alcohol REAL, color REAL)")
        for cls_i, base in ((0, 12.0), (1, 13.5), (2, 15.0)):
            for k in range(12):
                con.execute("INSERT INTO wine VALUES (?, ?, ?)", (cls_i, base + k * 0.08, 2.0 + cls_i * 1.4 + k * 0.05))
        con.execute("CREATE TABLE data_dictionary (column TEXT, unit TEXT)")
        con.execute("INSERT INTO data_dictionary VALUES ('alcohol', '%vol')")
        con.commit(); con.close()
        (in2 / "case.json").write_text(json.dumps({"case_id": "test-sql-02"}), encoding="utf-8")

        prof2 = iw.inspect_workspace(in2)
        assert prof2["has_sqlite"] and len(prof2["reference_tables"]) == 1
        assert "target" in prof2["data_tables"][0]["categorical_columns"]
        assert prof2["combined_units"]["alcohol"] == "%vol"
        with stk.SQLAuditConnection(db_p, out2 / "sql_audit_log.sql") as db:
            wrows = db.query_dicts("SELECT * FROM wine")
        groups = {}
        for r in wrows:
            groups.setdefault(str(r["target"]), []).append(float(r["alcohol"]))
        an = stk.anova_suite(groups)
        assert an["welch_anova"]["p"] < 1e-4 and len(an["post_hoc_pairwise"]) == 3
        assert (out2 / "sql_audit_log.sql").is_file()

        # ---- TEST 3: Negative guard — backfill drift & tampered SHA-256 ----
        (out1 / "analysis_report.md").write_text("# Drifted\n- OLS R2 = 0.1234\n", encoding="utf-8")
        v_drift = vd.verify(wk1 / "case_profile.json", out1)
        assert not v_drift["passed"] and any("drift" in e.lower() for e in v_drift["errors"])

        # ---- TEST 4: Honest NaN sanitization in write_strict_json ----
        stk.write_strict_json(out2 / "finite.json", {"bad": float("nan"), "inf": float("inf"), "ok": 1.5})
        txt_fin = (out2 / "finite.json").read_text(encoding="utf-8")
        assert "NaN" not in txt_fin and "Infinity" not in txt_fin

        # ---- TEST 5: Exact Student-t PPF sanity check ----
        tc10 = stk.t_ppf(0.975, 10)
        assert 2.22 < tc10 < 2.24, f"Bad t_ppf(0.975, 10) = {tc10}"

    print("PASS: data-multistep-analysis-agent v4 self_test (OLS+HC3+BP+VIF, SQLite audit, Wine class, ANOVA+BH, dotted BackfillRegistry, finite JSON, drift guard)!")


if __name__ == "__main__":
    run_tests()
