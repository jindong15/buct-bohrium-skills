#!/usr/bin/env python3
"""
self_test.py — Multi-chart verification suite for plotting-curve-digitizer-svg v2:
  1. Open-spine 2-curve linear chart (Chinese color names, x/y_ticks, inside legend box).
  2. Nested-axes log10 Y-axis curve (1..1000).
  3. box_height_ratio thin vertical stick/bar chart.
  4. Negative check ensuring embedded <image> in figure.svg is rejected.
"""

from __future__ import annotations

import csv
import json
import math
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import digitize  # noqa: E402
import validate_output  # noqa: E402


def _test_linear_open_spine(td: Path) -> None:
    from PIL import Image, ImageDraw
    w, h = 640, 420
    x0, y0, x1, y1 = 80, 45, 580, 355
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    # Open 2-spine axes (no top/right spines!)
    dr.line([(x0, y0), (x0, y1)], fill=(30, 30, 30), width=2)
    dr.line([(x0, y1), (x1, y1)], fill=(30, 30, 30), width=2)
    # Fake inside legend box that uses red/blue colors in upper-right corner
    dr.rectangle([450, 60, 565, 110], outline=(180, 180, 180), width=1)
    dr.line([(460, 75), (490, 75)], fill=(214, 39, 40), width=3)
    dr.line([(460, 95), (490, 95)], fill=(31, 119, 180), width=3)

    # Curve A (red): y = 10 + 0.8*x; Curve B (blue): y = 80 - 0.5*x (they cross!)
    pts_a, pts_b = [], []
    for k in range(101):
        xv = k
        ya = 10.0 + 0.8 * xv
        yb = 80.0 - 0.5 * xv
        px_x = x0 + xv / 100.0 * (x1 - x0)
        pts_a.append((px_x, y1 - ya / 100.0 * (y1 - y0)))
        pts_b.append((px_x, y1 - yb / 100.0 * (y1 - y0)))
    dr.line(pts_a, fill=(214, 39, 40), width=3)
    dr.line(pts_b, fill=(31, 119, 180), width=3)

    img_p = td / "linear_open.png"
    meta_p = td / "meta_linear.json"
    case_p = td / "case.json"
    out_d = td / "out_linear"
    im.save(img_p)

    meta = {
        "title": "Linear Crossing Curves",
        "x_ticks": [0, 25, 50, 75, 100],
        "y_ticks": [0, 25, 50, 75, 100],
        "x_label": "Time (min)",
        "y_label": "Conversion (%)",
        "legend_box": [445, 55, 570, 115],
        "series": [
            {"name": "Catalyst A", "color": "红"},
            {"name": "Control B", "color": "蓝"},
        ],
    }
    case = {"case_id": "s05-linear", "output_contract": {"required_fields": ["csv_file", "svg_file"]}}
    meta_p.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    case_p.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")

    res = digitize.digitize(img_p, meta_p, out_d, case_json_path=case_p)
    assert res["case_id"] == "s05-linear"
    assert res["status"] == "success"

    rows = list(csv.DictReader((out_d / "data.csv").open(encoding="utf-8")))
    err_a = [abs(float(r["y"]) - (10.0 + 0.8 * float(r["x"]))) for r in rows if r["series"] == "Catalyst A"]
    err_b = [abs(float(r["y"]) - (80.0 - 0.5 * float(r["x"]))) for r in rows if r["series"] == "Control B"]
    assert err_a and err_b
    mae_a, mae_b = sum(err_a) / len(err_a), sum(err_b) / len(err_b)
    assert mae_a < 2.0 and mae_b < 2.0, f"High MAE: A={mae_a}, B={mae_b}"

    rep = validate_output.validate_output(out_d, meta_p, case_p)
    assert rep["passed"], f"Validation failed: {rep}"


def _test_log10_nested(td: Path) -> None:
    from PIL import Image, ImageDraw
    w, h = 600, 400
    x0, y0, x1, y1 = 80, 40, 550, 340
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([x0, y0, x1, y1], outline=(40, 40, 40), width=2)
    pts = []
    for k in range(81):
        xv = k / 8.0  # 0..10
        yv = 10.0 ** (0.3 * xv)  # 1..1000
        px_x = x0 + (xv / 10.0) * (x1 - x0)
        frac = (math.log10(yv) - 0.0) / 3.0
        pts.append((px_x, y1 - frac * (y1 - y0)))
    dr.line(pts, fill=(44, 160, 44), width=3)

    img_p, meta_p, out_d = td / "log.png", td / "meta_log.json", td / "out_log"
    im.save(img_p)
    meta = {
        "x_axis": {"min": 0, "max": 10, "label": "Dose"},
        "y_axis": {"min": 1, "max": 1000, "scale": "log10", "label": "Intensity"},
        "curves": [{"name": "Signal", "color": "tab:green"}],
    }
    meta_p.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    digitize.digitize(img_p, meta_p, out_d)
    rows = list(csv.DictReader((out_d / "data.csv").open(encoding="utf-8")))
    rel_errs = [abs(float(r["y"]) - 10.0 ** (0.3 * float(r["x"]))) / (10.0 ** (0.3 * float(r["x"]))) for r in rows]
    assert rel_errs and max(rel_errs) < 0.15, f"Max log rel error too high: {max(rel_errs)}"
    rep = validate_output.validate_output(out_d, meta_p)
    assert rep["passed"]


def _test_box_height_ratio_bars(td: Path) -> None:
    from PIL import Image, ImageDraw
    w, h = 600, 400
    x0, y0, x1, y1 = 80, 40, 550, 340
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([x0, y0, x1, y1], outline=(25, 25, 25), width=2)
    bars_gt = [(2.0, 0.25), (4.0, 0.60), (6.0, 0.90), (8.0, 0.45)]
    for xv, frac in bars_gt:
        px_x = int(round(x0 + (xv / 10.0) * (x1 - x0)))
        py_top = int(round(y1 - frac * (y1 - y0)))
        # Thin 2-px vertical stick!
        dr.rectangle([px_x, py_top, px_x + 1, y1 - 2], fill=(255, 127, 14))

    img_p, meta_p, out_d = td / "bars.png", td / "meta_bars.json", td / "out_bars"
    im.save(img_p)
    meta = {
        "chart_type": "vertical_bar",
        "x_range": [0, 10],
        "y_scale": "box_height_ratio",
        "series": [{"name": "Peaks", "color": "orange"}],
    }
    meta_p.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    digitize.digitize(img_p, meta_p, out_d)
    rows = list(csv.DictReader((out_d / "data.csv").open(encoding="utf-8")))
    assert len(rows) == 4, f"Expected 4 stick bars, got {rows}"
    for row, (gx, gy) in zip(rows, bars_gt):
        assert abs(float(row["x"]) - gx) < 0.2 and abs(float(row["y"]) - gy) < 0.03

    # Verify SVG uses <rect data-series="Peaks"> and rejects fake <image>
    svg_txt = (out_d / "figure.svg").read_text(encoding="utf-8")
    root = ET.fromstring(svg_txt)
    assert any(el.tag.endswith("rect") and el.attrib.get("data-series") == "Peaks" for el in root.iter())
    assert validate_output.validate_output(out_d, meta_p)["passed"]

    (out_d / "figure.svg").write_text(svg_txt.replace("</svg>", '  <image href="fake.png"/></svg>'), encoding="utf-8")
    assert not validate_output.validate_output(out_d, meta_p)["passed"]


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        _test_linear_open_spine(td)
        _test_log10_nested(td)
        _test_box_height_ratio_bars(td)
    print("PASS: plotting-curve-digitizer-svg v2 self_test verified linear/open-spine, log10 & box_height_ratio sticks.")


if __name__ == "__main__":
    main()
