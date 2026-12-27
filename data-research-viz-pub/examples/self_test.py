#!/usr/bin/env python3
"""Offline dual-env self-test for data-research-viz-pub v4 (2-panel SVG + 300-DPI PNG + audit)."""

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

        # ---- CASE 1: SQLite with data_dictionary distractor + integer-coded class (Wine-like) ----
        in1, wk1, out1 = td / "in1", td / "wk1", td / "out1"
        in1.mkdir()
        dbp = in1 / "study.sqlite"
        conn = sqlite3.connect(str(dbp))
        conn.execute("CREATE TABLE data_dictionary (field_name TEXT, unit TEXT, description TEXT)")
        conn.executemany("INSERT INTO data_dictionary VALUES (?, ?, ?)", [("alcohol", "% vol", "ethanol"), ("proline", "mg/L", "amino acid")])
        conn.execute("CREATE TABLE wine_data (id INTEGER, target INTEGER, alcohol REAL, proline REAL)")
        rows = []
        idx = 1
        for cls, a_base, p_base in ((0, 13.7, 1100.0), (1, 12.3, 520.0), (2, 13.2, 630.0)):
            for j in range(12):
                rows.append((idx, cls, round(a_base + (j - 5.5) * 0.08, 3), round(p_base + (j - 5.5) * 20.0, 1)))
                idx += 1
        conn.executemany("INSERT INTO wine_data VALUES (?, ?, ?, ?)", rows)
        conn.commit()
        conn.close()
        (in1 / "case.json").write_text(json.dumps({"case_id": "viz-v4-sqlite", "output_contract": {"required_fields": ["figure_summary"]}}), encoding="utf-8")

        p1 = _run([sys.executable, str(SCRIPTS / "inspect_viz_case.py"), "--input-dir", str(in1), "--out-dir", str(wk1)])
        assert p1.returncode == 0, p1.stderr
        prof1 = json.loads((wk1 / "viz_profile.json").read_text(encoding="utf-8"))
        assert prof1["dictionary_units"].get("alcohol") == "% vol"
        wtab = [t for t in prof1["sqlite_sources"][0]["tables"] if t["table_name"] == "wine_data"][0]
        assert "id" in wtab["id_columns_excluded"] and "target" in wtab["categorical_columns"]

        p2 = _run([sys.executable, str(SCRIPTS / "render_pub_figure.py"), "--profile", str(wk1 / "viz_profile.json"), "--out-dir", str(out1), "--dpi", "300"])
        assert p2.returncode == 0, p2.stderr
        assert (out1 / "reproduce_figure.py").is_file()
        assert (out1 / "figure_main.svg").is_file() and (out1 / "figure_main.png").is_file()

        p3 = _run([
            sys.executable, str(SCRIPTS / "audit_pub_figure.py"),
            "--profile", str(wk1 / "viz_profile.json"), "--manifest", str(out1 / "figure_data_manifest.json"),
            "--svg", str(out1 / "figure_main.svg"), "--png", str(out1 / "figure_main.png"),
            "--caption", str(out1 / "figure_caption.md"), "--result", str(out1 / "result.json"),
            "--case", str(in1 / "case.json"),
        ])
        assert p3.returncode == 0, f"SQLite audit failed:\n{p3.stdout}\n{p3.stderr}"

        # ---- CASE 2: Continuous multivariable CSV with duplicates (Concrete-like) ----
        in2, wk2, out2 = td / "in2", td / "wk2", td / "out2"
        in2.mkdir()
        lines = ["cement (kg/m3),water (kg/m3),age (days),strength (MPa)"]
        for i in range(40):
            cem = 180 + i * 7.5
            wat = 210 - (i % 8) * 6.0
            age = 7 + (i % 4) * 21
            strg = round(10.0 + 0.08 * cem - 0.12 * wat + 0.22 * age + (i % 3) * 0.9, 2)
            lines.append(f"{cem},{wat},{age},{strg}")
        lines.append(lines[1])  # exact duplicate
        lines.append(lines[2])
        (in2 / "concrete.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (in2 / "case.json").write_text(json.dumps({"case_id": "viz-v4-csv"}), encoding="utf-8")

        assert _run([sys.executable, str(SCRIPTS / "inspect_viz_case.py"), "--input-dir", str(in2), "--out-dir", str(wk2)]).returncode == 0
        p2b = _run([sys.executable, str(SCRIPTS / "render_pub_figure.py"), "--profile", str(wk2 / "viz_profile.json"), "--out-dir", str(out2), "--dpi", "300"])
        assert p2b.returncode == 0, p2b.stderr
        m2 = json.loads((out2 / "figure_data_manifest.json").read_text(encoding="utf-8"))
        assert m2["chart_type"] == "scatter_regression" and len(m2["corr_forest"]) == 3 and m2["exact_duplicate_rows"] == 2
        p3b = _run([
            sys.executable, str(SCRIPTS / "audit_pub_figure.py"),
            "--profile", str(wk2 / "viz_profile.json"), "--manifest", str(out2 / "figure_data_manifest.json"),
            "--svg", str(out2 / "figure_main.svg"), "--png", str(out2 / "figure_main.png"),
            "--caption", str(out2 / "figure_caption.md"), "--result", str(out2 / "result.json"),
        ])
        assert p3b.returncode == 0, f"CSV audit failed:\n{p3b.stdout}\n{p3b.stderr}"

        # ---- NEGATIVE GUARD: tamper manifest Pearson r ----
        m2["plotted_aggregates"]["pearson_r"] = 0.0123
        (out2 / "figure_data_manifest.json").write_text(json.dumps(m2), encoding="utf-8")
        p_bad = _run([
            sys.executable, str(SCRIPTS / "audit_pub_figure.py"),
            "--profile", str(wk2 / "viz_profile.json"), "--manifest", str(out2 / "figure_data_manifest.json"),
            "--svg", str(out2 / "figure_main.svg"), "--png", str(out2 / "figure_main.png"),
            "--caption", str(out2 / "figure_caption.md"), "--result", str(out2 / "result.json"),
        ])
        assert p_bad.returncode != 0 and "mismatch" in p_bad.stdout.lower()

    print("PASS: data-research-viz-pub v4 self_test (2-panel SQLite grouped w/ dict+ID+int-class + Concrete-like CSV corr forest + tamper guard)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
