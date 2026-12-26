#!/usr/bin/env python3
"""Offline self-test for data-research-viz-pub v3 (Co-Pilot publication viz toolkit)."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import inspect_viz_case as ivc  # noqa: E402
import pub_viz_toolkit as pvt  # noqa: E402
import audit_pub_figure as apf  # noqa: E402


def run_tests() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        in1, wk1, out1 = td / "in1", td / "wk1", td / "out1"
        in1.mkdir(); wk1.mkdir(); out1.mkdir()

        db_p = in1 / "study.sqlite"
        con = sqlite3.connect(db_p)
        con.execute("CREATE TABLE samples (row_id INTEGER, grp TEXT, dose REAL, resp REAL)")
        for i in range(12):
            con.execute("INSERT INTO samples VALUES (?, 'Ctrl', ?, ?)", (i + 1, float(i + 1), 10.0 + 0.8 * i))
            con.execute("INSERT INTO samples VALUES (?, 'Treat', ?, ?)", (i + 13, float(i + 1), 18.0 + 1.1 * i))
        con.execute("CREATE TABLE data_dictionary (column TEXT, unit TEXT)")
        con.execute("INSERT INTO data_dictionary VALUES ('resp', 'MPa')")
        con.commit(); con.close()
        (in1 / "case.json").write_text(json.dumps({"case_id": "viz-v3-01", "output_contract": {"required_fields": ["chart_rationale"]}}), encoding="utf-8")

        prof = ivc.inspect_viz_case(in1)
        assert prof["has_sqlite"] and len(prof["reference_tables"]) == 1
        assert prof["combined_units"]["resp"] == "MPa"
        assert prof["data_tables"][0]["id_columns"] == ["row_id"]
        pvt.write_strict_json(wk1 / "viz_profile.json", prof)

        groups = {"Ctrl": [10.0 + 0.8 * i for i in range(12)], "Treat": [18.0 + 1.1 * i for i in range(12)]}
        xs = [float(i + 1) for i in range(12)]
        ys = [18.0 + 1.1 * i for i in range(12)]
        man = pvt.FigureManifest("viz-v3-01")
        if pvt.HAS_MPL:
            pvt.setup_journal_style()
            fig, (ax1, ax2) = pvt.plt.subplots(1, 2, figsize=(9.2, 3.8))
            gs = pvt.plot_grouped_jitter_ci(ax1, groups, "Response (MPa)", "a  Group Comparison")
            fit = pvt.plot_scatter_with_ci(ax2, xs, ys, "Dose (mg)", "Response (MPa)", "b  Dose-Response")
            pvt.save_dual_figure(fig, out1 / "figure_main")
            man.add("Panel a", "Ctrl mean", gs["Ctrl"]["mean"])
            man.add("Panel a", "Treat mean", gs["Treat"]["mean"])
            man.add("Panel b", "r", fit["r"])
            cap = f"Figure 1: Ctrl mean = {gs['Ctrl']['mean']:.4f} MPa, Treat mean = {gs['Treat']['mean']:.4f} MPa; r = {fit['r']:.4f}."
        else:
            st_c, st_t = pvt.mean_ci95(groups["Ctrl"]), pvt.mean_ci95(groups["Treat"])
            pvt.write_fallback_svg(out1 / "figure_main.svg", "Group Comparison", ["Ctrl", "Treat"], [st_c["mean"], st_t["mean"]], [st_c["ci95_high"] - st_c["mean"], st_t["ci95_high"] - st_t["mean"]], "Response (MPa)")
            man.add("Panel a", "Ctrl mean", st_c["mean"])
            man.add("Panel a", "Treat mean", st_t["mean"])
            cap = f"Figure 1: Ctrl mean = {st_c['mean']:.4f} MPa, Treat mean = {st_t['mean']:.4f} MPa."
        man.save(out1 / "figure_data_manifest.json")
        (out1 / "figure_caption.md").write_text(cap + "\n", encoding="utf-8")
        pvt.write_strict_json(out1 / "result.json", {"case_id": "viz-v3-01", "status": "success", "chart_rationale": "Jitter+CI + scatter+OLS band", "custom_keep": True})

        rep = apf.audit(wk1 / "viz_profile.json", out1)
        assert rep["passed"] and rep["metrics_reconciled"] >= 2, f"Audit failed: {rep}"

        # Negative guard 1: embedded raster <image> in SVG blocked
        (out1 / "bad_raster.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><image href="x.png"/></svg>', encoding="utf-8")
        rep_bad = apf.audit(wk1 / "viz_profile.json", out1)
        assert not rep_bad["passed"] and any("<image>" in e for e in rep_bad["errors"])
        (out1 / "bad_raster.svg").unlink()

        # Negative guard 2: caption drift blocked
        (out1 / "figure_caption.md").write_text("Figure 1: drifted value 999.999 MPa.\n", encoding="utf-8")
        rep_drift = apf.audit(wk1 / "viz_profile.json", out1)
        assert not rep_drift["passed"] and any("drift" in e.lower() for e in rep_drift["errors"])

    print(f"PASS: data-research-viz-pub v3 self_test (has_mpl={pvt.HAS_MPL}, SQLite+dict separation, dual/SVG export, 1-to-1 reconciliation, 2 negative guards)!")


if __name__ == "__main__":
    run_tests()
