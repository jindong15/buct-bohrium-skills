#!/usr/bin/env python3
"""Offline dual-backend self-test for data-research-viz-pub v2."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import inspect_viz_case  # noqa: E402
import render_pub_figure  # noqa: E402
import audit_pub_figure  # noqa: E402


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)

        # ---- POSITIVE 1: SQLite with distractor data_dictionary + 3-group Iris-like table + duplicates ----
        in1, work1, out1 = td / "in1", td / "work1", td / "out1"
        in1.mkdir(); work1.mkdir(); out1.mkdir()
        db_path = in1 / "iris_study.db"
        conn = sqlite3.connect(str(db_path))
        cur = conn.cursor()
        cur.execute("CREATE TABLE data_dictionary (column_name TEXT, unit TEXT, description TEXT);")
        cur.executemany("INSERT INTO data_dictionary VALUES (?, ?, ?);", [
            ("petal_length", "cm", "Petal length in cm"),
            ("sepal_width", "cm", "Sepal width in cm"),
            ("species", "unitless", "Iris species class"),
        ])
        cur.execute("CREATE TABLE iris_bezdek (id INTEGER, species TEXT, petal_length REAL, sepal_width REAL);")
        rows = [
            (1, "setosa", 1.4, 3.5), (2, "setosa", 1.5, 3.4), (3, "setosa", 1.3, 3.6), (4, "setosa", 1.4, 3.5),
            (5, "versicolor", 4.5, 2.8), (6, "versicolor", 4.7, 2.9), (7, "versicolor", 4.4, 2.7), (8, "versicolor", 4.6, 3.0),
            (9, "virginica", 5.8, 3.1), (10, "virginica", 6.0, 3.0), (11, "virginica", 5.6, 2.9), (12, "virginica", 5.9, 3.2),
        ]
        # Exact duplicate row to exercise duplicate disclosure & sensitivity
        rows.append((1, "setosa", 1.4, 3.5))
        cur.executemany("INSERT INTO iris_bezdek VALUES (?, ?, ?, ?);", rows)
        conn.commit(); conn.close()
        (in1 / "case.json").write_text(json.dumps({"case_id": "viz-v2-iris", "output_contract": {"required_fields": ["chart_type", "plotted_aggregates"]}}), encoding="utf-8")
        (in1 / "task.md").write_text("Generate a publication figure comparing species groups.", encoding="utf-8")

        p1 = inspect_viz_case.inspect_viz_case(in1, work1)
        assert p1["primary_source"]["table_name"] == "iris_bezdek", f"Picked wrong table: {p1['primary_source']}"
        assert "iris_study.db::data_dictionary" in p1["reference_tables"]
        assert p1["column_units"].get("petal_length") == "cm"

        m1 = render_pub_figure.render_figure(work1 / "viz_profile.json", out1, None, None, None, None, None, 300)
        assert m1["chart_type"] == "grouped_comparison" and m1["is_dual_panel"] is True
        assert (out1 / "reproduce_figure.py").is_file()
        a1 = audit_pub_figure.audit_figure(
            work1 / "viz_profile.json", out1 / "figure_data_manifest.json",
            out1 / "figure_main.svg", out1 / "figure_main.png",
            out1 / "figure_caption.md", out1 / "result.json", in1 / "case.json",
        )
        assert a1["passed"], f"Iris audit failed: {a1}"

        # ---- POSITIVE 2: Multi-predictor continuous CSV (Concrete-like) ----
        in2, work2, out2 = td / "in2", td / "work2", td / "out2"
        in2.mkdir(); work2.mkdir(); out2.mkdir()
        csv_lines = ["row_id,cement_kg_m3,water_kg_m3,noise_x,strength_mpa"]
        for i in range(18):
            cem = 180 + i * 20
            wat = 210 - i * 3
            noise = (i % 5) * 7 - 10
            st = 14.0 + 0.08 * cem - 0.1 * wat + (i % 3) * 0.8
            csv_lines.append(f"{i+1},{cem},{wat},{noise},{st:.2f}")
        csv_lines.append(csv_lines[1])  # exact duplicate
        (in2 / "concrete.csv").write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
        (in2 / "case.json").write_text(json.dumps({"case_id": "viz-v2-concrete", "output_contract": {"required_fields": ["chart_type"]}}), encoding="utf-8")
        p2 = inspect_viz_case.inspect_viz_case(in2, work2)
        assert p2["column_units"].get("strength_mpa") == "MPa"
        m2 = render_pub_figure.render_figure(work2 / "viz_profile.json", out2, None, None, None, None, None, 300)
        assert m2["chart_type"] == "scatter_regression" and m2["is_dual_panel"] is True
        assert m2["x_col"] in ("cement_kg_m3", "water_kg_m3")  # strongest predictor, NOT noise_x or row_id!
        a2 = audit_pub_figure.audit_figure(
            work2 / "viz_profile.json", out2 / "figure_data_manifest.json",
            out2 / "figure_main.svg", out2 / "figure_main.png",
            out2 / "figure_caption.md", out2 / "result.json", in2 / "case.json",
        )
        assert a2["passed"], f"Concrete audit failed: {a2}"

        # ---- POSITIVE 3: Single-numeric distribution_panel ----
        in3, work3, out3 = td / "in3", td / "work3", td / "out3"
        in3.mkdir(); work3.mkdir(); out3.mkdir()
        (in3 / "single.csv").write_text("yield_pct\n72\n75\n78\n76\n79\n81\n74\n99\n", encoding="utf-8")
        (in3 / "case.json").write_text(json.dumps({"case_id": "viz-v2-dist"}), encoding="utf-8")
        inspect_viz_case.inspect_viz_case(in3, work3)
        m3 = render_pub_figure.render_figure(work3 / "viz_profile.json", out3, None, None, None, None, None, 300)
        assert m3["chart_type"] == "distribution_panel"
        a3 = audit_pub_figure.audit_figure(
            work3 / "viz_profile.json", out3 / "figure_data_manifest.json",
            out3 / "figure_main.svg", out3 / "figure_main.png",
            out3 / "figure_caption.md", out3 / "result.json", in3 / "case.json",
        )
        assert a3["passed"], f"Distribution audit failed: {a3}"

        # ---- 4 NEGATIVE GUARDS ----
        # (1) Tampered group mean
        bad_m1 = json.loads((out1 / "figure_data_manifest.json").read_text(encoding="utf-8"))
        bad_m1["plotted_aggregates"][0]["mean"] += 5.0
        (work1 / "bad_m1.json").write_text(json.dumps(bad_m1), encoding="utf-8")
        n1 = audit_pub_figure.audit_figure(work1 / "viz_profile.json", work1 / "bad_m1.json", out1 / "figure_main.svg", out1 / "figure_main.png", out1 / "figure_caption.md", out1 / "result.json")
        assert not n1["passed"] and any("Mean mismatch" in e for e in n1["errors"])

        # (2) Tampered Spearman rho
        bad_m2 = json.loads((out2 / "figure_data_manifest.json").read_text(encoding="utf-8"))
        bad_m2["plotted_aggregates"]["spearman_rho"] = -0.1234
        (work2 / "bad_m2.json").write_text(json.dumps(bad_m2), encoding="utf-8")
        n2 = audit_pub_figure.audit_figure(work2 / "viz_profile.json", work2 / "bad_m2.json", out2 / "figure_main.svg", out2 / "figure_main.png", out2 / "figure_caption.md", out2 / "result.json")
        assert not n2["passed"] and any("Spearman rho mismatch" in e for e in n2["errors"])

        # (3) Embedded raster <image> in SVG
        bad_svg = work1 / "bad.svg"
        bad_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>A</text><image href="x.png"/></svg>', encoding="utf-8")
        n3 = audit_pub_figure.audit_figure(work1 / "viz_profile.json", out1 / "figure_data_manifest.json", bad_svg, out1 / "figure_main.png", out1 / "figure_caption.md", out1 / "result.json")
        assert not n3["passed"] and any("<image>" in e for e in n3["errors"])

        # (4) Missing output_contract field
        bad_res = work1 / "bad_res.json"
        bad_res.write_text(json.dumps({"case_id": "viz-v2-iris", "status": "success", "sources": [], "uncertainty": []}), encoding="utf-8")
        n4 = audit_pub_figure.audit_figure(work1 / "viz_profile.json", out1 / "figure_data_manifest.json", out1 / "figure_main.svg", out1 / "figure_main.png", out1 / "figure_caption.md", bad_res)
        assert not n4["passed"] and any("output_contract" in e for e in n4["errors"])

    backend = "matplotlib" if __import__("importlib.util").util.find_spec("matplotlib") else "stdlib"
    print(f"PASS: data-research-viz-pub v2 self_test ({backend} backend, 3 positive + 4 negative guards)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
