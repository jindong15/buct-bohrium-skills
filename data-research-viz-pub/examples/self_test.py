#!/usr/bin/env python3
"""Zero-dependency positive (SQLite grouped + CSV scatter) & negative self-test for data-research-viz-pub."""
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
        in_dir, work, out = root / "in", root / "work", root / "out"
        in_dir.mkdir(); work.mkdir(); out.mkdir()

        # Test 1: SQLite grouped comparison
        db = in_dir / "wine_sample.db"
        conn = sqlite3.connect(str(db))
        cur = conn.cursor()
        cur.execute("CREATE TABLE wine (cultivar TEXT, alcohol REAL, flavanoids REAL);")
        cur.executemany("INSERT INTO wine VALUES (?, ?, ?);", [
            ("Cultivar_A", 14.1, 3.0), ("Cultivar_A", 13.8, 2.9), ("Cultivar_A", 14.3, 3.2), ("Cultivar_A", 13.9, 3.1),
            ("Cultivar_B", 12.2, 2.1), ("Cultivar_B", 12.4, 2.0), ("Cultivar_B", 12.1, 2.3), ("Cultivar_B", 12.5, 1.9),
            ("Cultivar_C", 13.2, 0.8), ("Cultivar_C", 13.0, 0.7), ("Cultivar_C", 13.4, 0.9), ("Cultivar_C", 13.1, 0.6),
        ])
        conn.commit()
        conn.close()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-viz-9562cc8d",
            "output_contract": {"required_fields": ["case_id", "figure_svg_path", "figure_png_path", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "inspect_viz_case.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        run([sys.executable, str(SCRIPTS / "render_pub_figure.py"), "--profile", str(work / "viz_profile.json"), "--out-dir", str(out)])
        run([
            sys.executable, str(SCRIPTS / "audit_pub_figure.py"),
            "--profile", str(work / "viz_profile.json"),
            "--manifest", str(out / "figure_data_manifest.json"),
            "--svg", str(out / "figure_main.svg"),
            "--png", str(out / "figure_main.png"),
            "--caption", str(out / "figure_caption.md"),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=0)

        # Negative test: tamper plotted mean in manifest -> audit MUST fail rc=1
        bad_m = json.loads((out / "figure_data_manifest.json").read_text(encoding="utf-8"))
        bad_m["plotted_aggregates"][0]["mean"] = 999.0
        bad_mp = work / "bad_manifest.json"
        bad_mp.write_text(json.dumps(bad_m), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "audit_pub_figure.py"),
            "--profile", str(work / "viz_profile.json"),
            "--manifest", str(bad_mp),
            "--svg", str(out / "figure_main.svg"),
            "--png", str(out / "figure_main.png"),
            "--caption", str(out / "figure_caption.md"),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
        ], expect=1)

        # Test 2: Continuous scatter regression from CSV
        in2, w2, o2 = root / "in2", root / "w2", root / "o2"
        in2.mkdir(); w2.mkdir(); o2.mkdir()
        (in2 / "case.json").write_text(json.dumps({"case_id": "self-test-viz-scatter"}), encoding="utf-8")
        (in2 / "concrete.csv").write_text("cement,strength\n200,25.1\n250,31.4\n300,38.9\n350,44.2\n400,52.0\n450,58.6\n", encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "inspect_viz_case.py"), "--input-dir", str(in2), "--out-dir", str(w2)])
        run([sys.executable, str(SCRIPTS / "render_pub_figure.py"), "--profile", str(w2 / "viz_profile.json"), "--out-dir", str(o2)])
        run([
            sys.executable, str(SCRIPTS / "audit_pub_figure.py"),
            "--profile", str(w2 / "viz_profile.json"),
            "--manifest", str(o2 / "figure_data_manifest.json"),
            "--svg", str(o2 / "figure_main.svg"),
            "--png", str(o2 / "figure_main.png"),
            "--caption", str(o2 / "figure_caption.md"),
            "--result", str(o2 / "result.json"),
            "--case", str(in2 / "case.json"),
        ], expect=0)

    print("ALL DATA-RESEARCH-VIZ-PUB SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
