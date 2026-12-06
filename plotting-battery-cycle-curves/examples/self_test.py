#!/usr/bin/env python3
"""Zero-dependency offline self-test for plotting-battery-cycle-curves."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "plot_cycles.py"


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, out_dir = root / "in", root / "out"
        in_dir.mkdir()

        # Active mass = 2.0 mg (0.002 g); 0.30 mAh -> 150.0 mAh/g; cycle 3 intentionally missing
        csv_txt = (
            "cycle,step_type,voltage,capacity_mAh\n"
            "1,charge,3.2,0.0\n1,charge,4.2,0.32\n1,discharge,4.1,0.0\n1,discharge,2.8,0.30\n"
            "2,charge,3.2,0.0\n2,charge,4.2,0.30\n2,discharge,4.1,0.0\n2,discharge,2.8,0.29\n"
            "5,charge,3.2,0.0\n5,charge,4.2,0.28\n5,discharge,4.1,0.0\n5,discharge,2.8,0.27\n"
        )
        (in_dir / "battery.csv").write_text(csv_txt, encoding="utf-8")
        (in_dir / "req.json").write_text(json.dumps({
            "case_id": "self-test-c855eb23",
            "active_mass_mg": 2.0,
            "capacity_unit": "mAh",
            "target_cycles": [1, 3, 5],
            "retention_base_cycle": 1,
            "capacity_type": "discharge",
            "ce_definition": "discharge/charge",
        }), encoding="utf-8")

        p = subprocess.run([sys.executable, str(SCRIPT), str(in_dir / "battery.csv"), str(in_dir / "req.json"), str(out_dir)],
                           capture_output=True, text=True, check=False)
        assert p.returncode == 0, p.stderr

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["result"]["capacity_retention_pct"] == 90.0, res
        assert res["result"]["plotted_curve_cycles"] == [1, 5]
        assert any("3" in u for u in res["uncertainties"])
        svg_txt = (out_dir / "figure.svg").read_text(encoding="utf-8")
        assert "<polyline" in svg_txt and "<text" in svg_txt and "90.0%" in svg_txt

    print("ALL BATTERY-CYCLE-CURVES SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
