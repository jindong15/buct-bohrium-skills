#!/usr/bin/env python3
"""
self_test.py — Comprehensive 6-scenario verification suite for plotting-curve-digitizer-svg v3:
  1. Matplotlib-style inset-tick open-spine 2-curve crossing chart with UNANNOUNCED interior legend box
     and non-standard red/blue hues (verifies tick_fit calibration, auto legend masking & adaptive color!).
  2. Gray gridlines + BLACK curve + colored curve (verifies spine-vs-gridline immunity & gridline masking).
  3. Reversed X-axis FTIR-like spectrum (4000 -> 400 cm^-1).
  4. Nested-axes log10 Y-axis curve (1..1000).
  5. box_height_ratio dense thin 2-px vertical sticks (including closely spaced peaks).
  6. Negative check ensuring embedded <image> in figure.svg is rejected.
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


def _test_inset_ticks_auto_legend(td: Path) -> None:
    from PIL import Image, ImageDraw

    w, h = 680, 440
    x0, y0, x1, y1 = 90, 45, 620, 365
    # 5% Matplotlib-style data margin inside spines!
    tx0, tx1 = x0 + 26, x1 - 26
    ty1, ty0 = y1 - 16, y0 + 16

    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    # Open 2-spine axes + outward tick marks at exact 0, 25, 50, 75, 100
    dr.line([(x0, y0), (x0, y1)], fill=(20, 20, 20), width=2)
    dr.line([(x0, y1), (x1, y1)], fill=(20, 20, 20), width=2)
    for k in range(5):
        px_t = int(round(tx0 + k / 4.0 * (tx1 - tx0)))
        py_t = int(round(ty1 - k / 4.0 * (ty1 - ty0)))
        dr.line([(px_t, y1 + 1), (px_t, y1 + 7)], fill=(20, 20, 20), width=2)
        dr.line([(x0 - 7, py_t), (x0 - 1, py_t)], fill=(20, 20, 20), width=2)

    # Unannounced interior legend box (NOT specified in meta.json!)
    dr.rectangle([470, 62, 600, 118], outline=(160, 160, 160), width=1)
    dr.line([(482, 80), (512, 80)], fill=(235, 30, 35), width=3)
    dr.line([(482, 100), (512, 100)], fill=(25, 85, 210), width=3)

    # Non-standard bright red & royal blue crossing curves
    pts_a, pts_b = [], []
    for k in range(101):
        xv = float(k)
        ya = 10.0 + 0.8 * xv
        yb = 80.0 - 0.5 * xv
        px_x = tx0 + xv / 100.0 * (tx1 - tx0)
        pts_a.append((px_x, ty1 - ya / 100.0 * (ty1 - ty0)))
        pts_b.append((px_x, ty1 - yb / 100.0 * (ty1 - ty0)))
    dr.line(pts_a, fill=(235, 30, 35), width=3)
    dr.line(pts_b, fill=(25, 85, 210), width=3)

    img_p, meta_p, case_p, out_d = td / "inset.png", td / "meta_inset.json", td / "case_inset.json", td / "out_inset"
    im.save(img_p)
    meta = {
        "title": "Inset-Tick Crossing Curves",
        "x_ticks": [0, 25, 50, 75, 100],
        "y_ticks": [0, 25, 50, 75, 100],
        "x_label": "Time (min)",
        "y_label": "Conversion (%)",
        "series": [
            {"name": "Catalyst A", "color": "红"},
            {"name": "Control B", "color": "蓝"},
        ],
    }
    case = {"case_id": "s05-inset", "output_contract": {"required_fields": ["csv_file", "svg_file"]}}
    meta_p.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    case_p.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")

    res = digitize.digitize(img_p, meta_p, out_d, case_json_path=case_p)
    assert res["status"] == "success"
    assert res["result"]["calibration"]["x_mode"] == "tick_fit", f"Expected tick_fit x: {res['result']['calibration']}"
    assert res["result"]["calibration"]["y_mode"] == "tick_fit", f"Expected tick_fit y: {res['result']['calibration']}"
    assert len(res["result"]["auto_legend_boxes"]) >= 1, "Failed to auto-detect interior legend box!"

    rows = list(csv.DictReader((out_d / "data.csv").open(encoding="utf-8")))
    err_a = [abs(float(r["y"]) - (10.0 + 0.8 * float(r["x"]))) for r in rows if r["series"] == "Catalyst A"]
    err_b = [abs(float(r["y"]) - (80.0 - 0.5 * float(r["x"]))) for r in rows if r["series"] == "Control B"]
    assert err_a and err_b
    mae_a, mae_b = sum(err_a) / len(err_a), sum(err_b) / len(err_b)
    assert mae_a < 1.5 and mae_b < 1.5, f"Inset-tick MAE too high: A={mae_a:.2f}, B={mae_b:.2f}"
    assert validate_output.validate_output(out_d, meta_p, case_p)["passed"]


def _test_gridlines_and_black_curve(td: Path) -> None:
    from PIL import Image, ImageDraw

    w, h = 640, 420
    x0, y0, x1, y1 = 80, 45, 580, 355
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    # Prominent gray gridlines (RGB 150) that previously fooled spine detection!
    for k in range(1, 5):
        gx = int(round(x0 + k / 5.0 * (x1 - x0)))
        gy = int(round(y0 + k / 5.0 * (y1 - y0)))
        dr.line([(gx, y0), (gx, y1)], fill=(150, 150, 150), width=1)
        dr.line([(x0, gy), (x1, gy)], fill=(150, 150, 150), width=1)
    # Dark outer spines
    dr.rectangle([x0, y0, x1, y1], outline=(15, 15, 15), width=2)

    pts_k, pts_g = [], []
    for k in range(101):
        xv = k / 10.0  # 0..10
        yk = 2.0 + 0.6 * xv
        yg = 8.0 - 0.3 * xv
        px_x = x0 + (xv / 10.0) * (x1 - x0)
        pts_k.append((px_x, y1 - (yk / 10.0) * (y1 - y0)))
        pts_g.append((px_x, y1 - (yg / 10.0) * (y1 - y0)))
    dr.line(pts_k, fill=(20, 20, 20), width=3)
    dr.line(pts_g, fill=(44, 160, 44), width=3)

    img_p, meta_p, out_d = td / "grid_black.png", td / "meta_gb.json", td / "out_gb"
    im.save(img_p)
    meta = {
        "x_range": [0, 10],
        "y_range": [0, 10],
        "series": [{"name": "Baseline", "color": "black"}, {"name": "Sample", "color": "green"}],
    }
    meta_p.write_text(json.dumps(meta), encoding="utf-8")
    res = digitize.digitize(img_p, meta_p, out_d)
    assert res["result"]["plot_box_px"] == [x0, y0, x1, y1] or abs(res["result"]["plot_box_px"][0] - x0) <= 2
    rows = list(csv.DictReader((out_d / "data.csv").open(encoding="utf-8")))
    ek = [abs(float(r["y"]) - (2.0 + 0.6 * float(r["x"]))) for r in rows if r["series"] == "Baseline"]
    eg = [abs(float(r["y"]) - (8.0 - 0.3 * float(r["x"]))) for r in rows if r["series"] == "Sample"]
    assert ek and sum(ek) / len(ek) < 0.4, f"Black curve error too high: {sum(ek)/max(1,len(ek))}"
    assert eg and sum(eg) / len(eg) < 0.4


def _test_reversed_x_ftir(td: Path) -> None:
    from PIL import Image, ImageDraw

    w, h = 600, 380
    x0, y0, x1, y1 = 80, 40, 540, 320
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([x0, y0, x1, y1], outline=(25, 25, 25), width=2)
    pts = []
    for k in range(101):
        xv = 4000.0 - k * 36.0  # 4000 -> 400
        yv = 80.0 - 50.0 * math.exp(-((xv - 1700.0) / 250.0) ** 2)
        px_x = x0 + (k / 100.0) * (x1 - x0)
        pts.append((px_x, y1 - (yv / 100.0) * (y1 - y0)))
    dr.line(pts, fill=(148, 103, 189), width=3)

    img_p, meta_p, out_d = td / "ftir.png", td / "meta_ftir.json", td / "out_ftir"
    im.save(img_p)
    meta = {
        "x_ticks": [4000, 3000, 2000, 1000, 400],
        "y_range": [0, 100],
        "x_label": "Wavenumber (cm-1)",
        "y_label": "Transmittance (%)",
        "series": [{"name": "Polymer FTIR", "color": "purple"}],
    }
    meta_p.write_text(json.dumps(meta), encoding="utf-8")
    digitize.digitize(img_p, meta_p, out_d)
    rows = list(csv.DictReader((out_d / "data.csv").open(encoding="utf-8")))
    trough = min(rows, key=lambda r: float(r["y"]))
    assert abs(float(trough["x"]) - 1700.0) < 60.0 and abs(float(trough["y"]) - 30.0) < 3.0, f"Wrong FTIR peak: {trough}"


def _test_log10_nested(td: Path) -> None:
    from PIL import Image, ImageDraw

    w, h = 600, 400
    x0, y0, x1, y1 = 80, 40, 550, 340
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([x0, y0, x1, y1], outline=(40, 40, 40), width=2)
    pts = []
    for k in range(81):
        xv = k / 8.0
        yv = 10.0 ** (0.3 * xv)
        px_x = x0 + (xv / 10.0) * (x1 - x0)
        frac = math.log10(yv) / 3.0
        pts.append((px_x, y1 - frac * (y1 - y0)))
    dr.line(pts, fill=(44, 160, 44), width=3)

    img_p, meta_p, out_d = td / "log.png", td / "meta_log.json", td / "out_log"
    im.save(img_p)
    meta = {
        "x_axis": {"min": 0, "max": 10, "label": "Dose"},
        "y_axis": {"min": 1, "max": 1000, "scale": "log10", "label": "Intensity"},
        "curves": [{"name": "Signal", "color": "tab:green"}],
    }
    meta_p.write_text(json.dumps(meta), encoding="utf-8")
    digitize.digitize(img_p, meta_p, out_d)
    rows = list(csv.DictReader((out_d / "data.csv").open(encoding="utf-8")))
    rel_errs = [abs(float(r["y"]) - 10.0 ** (0.3 * float(r["x"]))) / (10.0 ** (0.3 * float(r["x"]))) for r in rows]
    assert rel_errs and max(rel_errs) < 0.15
    assert validate_output.validate_output(out_d, meta_p)["passed"]


def _test_box_height_ratio_sticks(td: Path) -> None:
    from PIL import Image, ImageDraw

    w, h = 600, 400
    x0, y0, x1, y1 = 80, 40, 550, 340
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([x0, y0, x1, y1], outline=(25, 25, 25), width=2)
    # Include two closely spaced peaks (6.0 and 6.12 -> only 4 px apart!)
    bars_gt = [(2.0, 0.25), (4.0, 0.60), (6.0, 0.90), (6.15, 0.55), (8.0, 0.45)]
    for xv, frac in bars_gt:
        px_x = int(round(x0 + (xv / 10.0) * (x1 - x0)))
        py_top = int(round(y1 - frac * (y1 - y0)))
        dr.rectangle([px_x, py_top, px_x + 1, y1 - 2], fill=(255, 127, 14))

    img_p, meta_p, out_d = td / "bars.png", td / "meta_bars.json", td / "out_bars"
    im.save(img_p)
    meta = {
        "chart_type": "vertical_bar",
        "x_range": [0, 10],
        "y_scale": "box_height_ratio",
        "series": [{"name": "Peaks", "color": "orange"}],
    }
    meta_p.write_text(json.dumps(meta), encoding="utf-8")
    digitize.digitize(img_p, meta_p, out_d)
    rows = list(csv.DictReader((out_d / "data.csv").open(encoding="utf-8")))
    assert len(rows) == 5, f"Expected 5 sticks including doublet, got {rows}"
    for row, (gx, gy) in zip(rows, bars_gt):
        assert abs(float(row["x"]) - gx) < 0.15 and abs(float(row["y"]) - gy) < 0.03

    svg_txt = (out_d / "figure.svg").read_text(encoding="utf-8")
    root = ET.fromstring(svg_txt)
    assert any(el.tag.endswith("rect") and el.attrib.get("data-series") == "Peaks" for el in root.iter())
    assert validate_output.validate_output(out_d, meta_p)["passed"]
    (out_d / "figure.svg").write_text(svg_txt.replace("</svg>", '  <image href="fake.png"/></svg>'), encoding="utf-8")
    assert not validate_output.validate_output(out_d, meta_p)["passed"]


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        _test_inset_ticks_auto_legend(td)
        _test_gridlines_and_black_curve(td)
        _test_reversed_x_ftir(td)
        _test_log10_nested(td)
        _test_box_height_ratio_sticks(td)
    print("PASS: plotting-curve-digitizer-svg v3 self_test verified all 6 scenarios (inset ticks, auto legend, gray gridlines+black curve, reversed FTIR, log10, dense sticks).")


if __name__ == "__main__":
    main()
