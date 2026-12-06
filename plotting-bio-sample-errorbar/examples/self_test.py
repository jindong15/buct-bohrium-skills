#!/usr/bin/env python3
"""Offline self-test for plotting-bio-sample-errorbar (uses tempfile only)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "make_plot.py"


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, out_dir = root / "in", root / "out"
        in_dir.mkdir()

        raw_csv = (
            "group,subject_id,tech_rep,value\n"
            "Control,S1,1,10\nControl,S1,2,10\n"
            "Control,S2,1,100\nControl,S2,2,100\n"
            "Control,S3,1,1000\n"
            "Treated,S1,1,100\nTreated,S2,1,1000\nTreated,S3,1,10000\n"
            "Control,S4_incomplete,1,50\n"
        )
        (in_dir / "raw.csv").write_text(raw_csv, encoding="utf-8")
        (in_dir / "design.json").write_text(json.dumps({
            "case_id": "self-test-c4f793cd",
            "paired": True,
            "scale": "log10",
            "error_bar": "SD",
            "y_label": "Viral Titer (PFU/mL)",
            "title": "Paired Log10 Bio Assay",
        }), encoding="utf-8")

        p = subprocess.run([sys.executable, str(SCRIPT), str(in_dir / "raw.csv"), str(in_dir / "design.json"), str(out_dir)],
                           capture_output=True, text=True, check=False)
        assert p.returncode == 0, p.stderr

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["result"]["groups"]["Control"]["n"] == 3
        assert abs(res["result"]["groups"]["Control"]["center"] - 100.0) < 1e-3
        assert res["result"]["excluded_incomplete_pairs"] == ["S4_incomplete"]

        with Image.open(out_dir / "figure.png") as im:
            assert round(im.info.get("dpi", (0, 0))[0]) == 600
        cap = (out_dir / "caption.txt").read_text(encoding="utf-8")
        assert "n = 3" in cap and "geometric mean" in cap and "log10" in cap

    print("ALL BIO-SAMPLE-ERRORBAR SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
