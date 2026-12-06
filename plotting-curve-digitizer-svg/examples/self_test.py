#!/usr/bin/env python3
"""Offline self-test for plotting-curve-digitizer-svg (synthesizes PNG only in tempfile)."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "digitize.py"


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, out_dir = root / "in", root / "out"
        in_dir.mkdir()

        # Draw synthetic 2-series curve plot (400x300)
        im = Image.new("RGB", (400, 300), (255, 255, 255))
        d = ImageDraw.Draw(im)
        x0, y0, x1, y1 = 50, 30, 360, 250
        d.rectangle([x0, y0, x1, y1], outline=(20, 20, 20), width=2)
        # Blue rising line: y = x (0..10 -> 0..100)
        pts_blue = [(x0 + int((i / 10) * (x1 - x0)), y1 - int((i / 10) * (y1 - y0))) for i in range(11)]
        d.line(pts_blue, fill=(31, 119, 180), width=3)
        # Red flat-ish line at y=50
        d.line([(x0, (y0 + y1) // 2), (x1, (y0 + y1) // 2)], fill=(214, 39, 40), width=3)
        img_path = in_dir / "curve.png"
        im.save(img_path)

        meta = {
            "case_id": "self-test-c429b75d",
            "chart_type": "line",
            "x_min": 0.0, "x_max": 10.0, "x_label": "Time (h)",
            "y_min": 0.0, "y_max": 100.0, "y_label": "Conversion (%)", "y_scale": "linear",
            "title": "Demo Conversion Curve",
            "series": [
                {"name": "Catalyst_A", "color": "#1f77b4"},
                {"name": "Control", "color": "#d62728"},
            ],
        }
        (in_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")

        p = subprocess.run([sys.executable, str(SCRIPT), str(img_path), str(in_dir / "meta.json"), str(out_dir)],
                           capture_output=True, text=True, check=False)
        assert p.returncode == 0, p.stderr

        rows = list(csv.reader((out_dir / "data.csv").open("r", encoding="utf-8")))
        assert rows[0] == ["series", "x", "y"]
        ctrl_ys = [float(r[2]) for r in rows[1:] if r[0] == "Control"]
        assert len(ctrl_ys) >= 15 and abs(sum(ctrl_ys) / len(ctrl_ys) - 50.0) <= 2.5, ctrl_ys[:5]

        svg_txt = (out_dir / "figure.svg").read_text(encoding="utf-8")
        assert "<polyline" in svg_txt and "<text" in svg_txt and "<image" not in svg_txt

    print("ALL CURVE-DIGITIZER-SVG SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
