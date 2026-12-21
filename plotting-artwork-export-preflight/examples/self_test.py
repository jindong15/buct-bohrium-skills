#!/usr/bin/env python3
"""
End-to-end offline self-test for plotting-artwork-export-preflight (v2, uses tempfile only).

- Always runs PIL-based TIFF positive + negative tests (even without matplotlib).
- When matplotlib + pymupdf + pypdf are installed, runs all 11 stress scenarios covering:
  TIFF RGB/CMYK/Grayscale, PDF embed/outline/imshow-DPI, EPS embed/outline,
  max_height_mm cap, border clipping check, and negative size-limit rejection.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "export_artwork.py"

STRESS_PLOT_PY = r'''
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def make_figure():
    rng = np.random.default_rng(42)
    fig, ax = plt.subplots(figsize=(5.0, 3.6))
    x = np.linspace(0, 10, 40)
    y1 = np.sin(x) + 1.5
    y2 = np.cos(x) + 1.5
    ax.plot(x, y1, lw=0.25, label=r"Model $\alpha^2 + \beta$")
    ax.errorbar(x[::5], y2[::5], yerr=0.15, fmt="o-", lw=0.2, elinewidth=0.2, capsize=2, label="Obs.")
    ax.fill_between(x, y1 - 0.25, y1 + 0.25, alpha=0.30, color="tab:blue", label="95% CI")
    ax.bar([1.0, 3.0, 5.0], [0.6, 0.8, 0.5], width=0.4, alpha=0.5, edgecolor="black", linewidth=0.2, label="Bar")
    sc_x = rng.uniform(0, 10, 25)
    sc_y = rng.uniform(0.2, 2.8, 25)
    sc_c = rng.uniform(0, 1, 25)
    ax.scatter(sc_x, sc_y, c=sc_c, cmap="viridis", alpha=0.55, s=22, edgecolors="k", linewidths=0.2)
    gx, gy = np.meshgrid(np.linspace(0, 10, 30), np.linspace(0, 3, 20))
    ax.contour(gx, gy, np.sin(gx) * np.cos(gy), levels=4, linewidths=0.2, alpha=0.4)
    ax.grid(True, alpha=0.3, linewidth=0.15)
    ax.minorticks_on()
    ax.set_xticks(np.arange(0, 11, 2))
    ax.set_xticklabels([f"Condition-{i}" for i in range(0, 11, 2)], rotation=35, ha="right")
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Signal Intensity (a.u.)")
    ax.set_title("Stress Artwork Check")
    ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0), framealpha=0.8)
    return fig
'''

IMSHOW_PLOT_PY = r'''
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def make_figure():
    fig, ax = plt.subplots(figsize=(3.5, 2.6))
    arr = np.linspace(0, 1, 1200 * 900, dtype=float).reshape(900, 1200)
    rgba = plt.get_cmap("plasma")(arr)
    rgba[:, :, 3] = 0.85
    ax.imshow(rgba, aspect="auto")
    ax.set_title("Embedded Raster Test")
    ax.set_xlabel("X px")
    ax.set_ylabel("Y px")
    return fig
'''


def _run_case(in_dir: Path, name: str, req: dict, plot_py: Path, expect_rc: int = 0) -> dict:
    req_path = in_dir / f"{name}.json"
    req_path.write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
    out_dir = in_dir.parent / f"out_{name}"
    p = subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), str(req_path), str(plot_py), str(out_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p.returncode == expect_rc, f"[{name}] expected rc={expect_rc}, got {p.returncode}:\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}"
    pref = json.loads((out_dir / "preflight.json").read_text(encoding="utf-8"))
    assert "file" in pref and "checks" in pref and "all_pass" in pref, f"[{name}] bad preflight schema: {pref}"
    assert pref["file"] == req["file_name"], f"[{name}] file mismatch: {pref}"
    return pref


def _check_border_white(img_path: Path, name: str) -> None:
    from PIL import Image
    import numpy as np

    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        arr = np.asarray(rgb)
    # 2px border around image must be essentially white (no clipped black text touching edge)
    top = arr[:2, :, :]
    bot = arr[-2:, :, :]
    left = arr[:, :2, :]
    right = arr[:, -2:, :]
    for side_name, strip in (("top", top), ("bottom", bot), ("left", left), ("right", right)):
        dark_frac = float((strip.mean(axis=2) < 200).mean())
        assert dark_frac < 0.01, f"[{name}] possible clipping on {side_name} border (dark_frac={dark_frac:.4f})"


def _run_pil_fallback(root: Path, in_dir: Path) -> None:
    plot_py = in_dir / "plot_pil.py"
    plot_py.write_text(
        "from PIL import Image, ImageDraw\n"
        "def make_figure():\n"
        "    im = Image.new('RGBA', (1004, 709), (255, 255, 255, 255))\n"
        "    d = ImageDraw.Draw(im)\n"
        "    d.line([(60, 620), (940, 620)], fill=(0, 0, 0), width=4)\n"
        "    d.line([(60, 620), (900, 120)], fill=(30, 90, 180), width=5)\n"
        "    return im\n",
        encoding="utf-8",
    )
    req_ok = {
        "journal": "Demo Journal",
        "file_name": "fig1_export.tiff",
        "format": "TIFF",
        "width_mm": 85.0,
        "max_height_mm": 200.0,
        "dpi": 300,
        "color_mode": "RGB",
        "compression": "LZW",
        "transparency_allowed": False,
        "fonts": None,
        "min_line_width_pt": None,
        "max_file_size_mb": 5.0,
    }
    pref = _run_case(in_dir, "pil_ok", req_ok, plot_py, expect_rc=0)
    assert pref["all_pass"] is True, pref
    assert pref["checks"]["color_mode"]["measured"] == "RGB"
    assert pref["checks"]["compression"]["measured"] == "LZW"
    assert pref["checks"]["transparency"]["measured"] == "none"

    req_bad = dict(req_ok, max_file_size_mb=0.0001)
    pref_bad = _run_case(in_dir, "pil_bad", req_bad, plot_py, expect_rc=1)
    assert pref_bad["all_pass"] is False and pref_bad["checks"]["file_size_mb"]["pass"] is False


def _run_full_suite(root: Path, in_dir: Path) -> None:
    import pymupdf
    from PIL import Image

    stress_py = in_dir / "stress_plot.py"
    stress_py.write_text(STRESS_PLOT_PY, encoding="utf-8")
    imshow_py = in_dir / "imshow_plot.py"
    imshow_py.write_text(IMSHOW_PLOT_PY, encoding="utf-8")

    # 1. TIFF RGB 300 dpi LZW
    p1 = _run_case(in_dir, "c1_tiff_rgb", {
        "journal": "J1", "file_name": "Fig1.tiff", "format": "TIFF", "width_mm": 89,
        "max_height_mm": 240, "dpi": 300, "color_mode": "RGB", "compression": "LZW",
        "transparency_allowed": False, "fonts": None, "min_line_width_pt": None, "max_file_size_mb": 10,
    }, stress_py)
    assert p1["all_pass"] and p1["checks"]["color_mode"]["measured"] == "RGB" and p1["checks"]["compression"]["measured"] == "LZW"
    _check_border_white(root / "out_c1_tiff_rgb" / "Fig1.tiff", "c1_tiff_rgb")

    # 2. TIFF CMYK 600 dpi LZW
    p2 = _run_case(in_dir, "c2_tiff_cmyk", {
        "journal": "J2", "file_name": "Fig2.tiff", "format": "TIFF", "width_mm": 85,
        "max_height_mm": 200, "dpi": 600, "color_mode": "CMYK", "compression": "LZW",
        "transparency_allowed": False, "fonts": None, "min_line_width_pt": None, "max_file_size_mb": 30,
    }, stress_py)
    assert p2["all_pass"] and p2["checks"]["color_mode"]["measured"] == "CMYK" and p2["checks"]["dpi"]["measured"] == 600.0

    # 3. TIFF Grayscale 300 dpi compression=null
    p3 = _run_case(in_dir, "c3_tiff_gray", {
        "journal": "J3", "file_name": "Fig3.tiff", "format": "TIFF", "width_mm": 85,
        "max_height_mm": 200, "dpi": 300, "color_mode": "Grayscale", "compression": None,
        "transparency_allowed": False, "fonts": None, "min_line_width_pt": None, "max_file_size_mb": 10,
    }, stress_py)
    assert p3["all_pass"] and p3["checks"]["color_mode"]["measured"] == "Grayscale"

    # 4. PDF embed, min_line_width_pt=0.5, transparency_allowed=false
    p4 = _run_case(in_dir, "c4_pdf_embed", {
        "journal": "J4", "file_name": "Fig4.pdf", "format": "PDF", "width_mm": 89,
        "max_height_mm": 240, "dpi": 300, "color_mode": "RGB", "compression": None,
        "transparency_allowed": False, "fonts": "embed", "min_line_width_pt": 0.5, "max_file_size_mb": 5,
    }, stress_py)
    assert p4["all_pass"], p4
    assert p4["checks"]["transparency"]["measured"] == "none", p4
    assert p4["checks"]["min_line_width_pt"]["measured"] >= 0.5, p4
    assert "type3" not in str(p4["checks"]["fonts"]["measured"]).lower(), p4
    # Border clip check via rendered PDF
    doc4 = pymupdf.open(str(root / "out_c4_pdf_embed" / "Fig4.pdf"))
    pix4 = doc4[0].get_pixmap(dpi=150)
    png4 = root / "out_c4_pdf_embed" / "_check.png"
    pix4.save(str(png4))
    assert doc4[0].get_text("text").strip() != "", "PDF embed must have extractable text"
    doc4.close()
    _check_border_white(png4, "c4_pdf_embed")

    # 5. PDF outline, min_line_width_pt=0.75, transparency_allowed=false
    p5 = _run_case(in_dir, "c5_pdf_outline", {
        "journal": "J5", "file_name": "Fig5.pdf", "format": "PDF", "width_mm": 89,
        "max_height_mm": 240, "dpi": 300, "color_mode": "RGB", "compression": None,
        "transparency_allowed": False, "fonts": "outline", "min_line_width_pt": 0.75, "max_file_size_mb": 5,
    }, stress_py)
    assert p5["all_pass"], p5
    assert p5["checks"]["fonts"]["measured"] == "outline", p5
    assert p5["checks"]["min_line_width_pt"]["measured"] >= 0.75, p5
    assert p5["checks"]["transparency"]["measured"] == "none", p5
    doc5 = pymupdf.open(str(root / "out_c5_pdf_outline" / "Fig5.pdf"))
    assert len(doc5[0].get_fonts(full=True)) == 0, "Outlined PDF must have 0 fonts"
    assert doc5[0].get_text("text").strip() == "", "Outlined PDF must have 0 extractable text"
    pix5 = doc5[0].get_pixmap(dpi=150)
    png5 = root / "out_c5_pdf_outline" / "_check.png"
    pix5.save(str(png5))
    doc5.close()
    with Image.open(png5) as im5:
        lo, hi = im5.convert("L").getextrema()
        assert hi - lo > 40, "Outlined PDF rendered blank!"
    _check_border_white(png5, "c5_pdf_outline")

    # 6. PDF with imshow embedded raster (dpi=300)
    p6 = _run_case(in_dir, "c6_pdf_imshow", {
        "journal": "J6", "file_name": "Fig6.pdf", "format": "PDF", "width_mm": 89,
        "max_height_mm": 240, "dpi": 300, "color_mode": "RGB", "compression": None,
        "transparency_allowed": False, "fonts": "embed", "min_line_width_pt": 0.5, "max_file_size_mb": 10,
    }, imshow_py)
    assert p6["all_pass"], p6
    assert "dpi" in p6["checks"] and p6["checks"]["dpi"]["measured"] >= 300.0, p6
    assert p6["checks"]["transparency"]["measured"] == "none", p6

    # 7. EPS embed
    p7 = _run_case(in_dir, "c7_eps_embed", {
        "journal": "J7", "file_name": "Fig7.eps", "format": "EPS", "width_mm": 89,
        "max_height_mm": 240, "dpi": 300, "color_mode": "RGB", "compression": None,
        "transparency_allowed": False, "fonts": "embed", "min_line_width_pt": 0.5, "max_file_size_mb": 10,
    }, stress_py)
    assert p7["all_pass"], p7
    assert p7["checks"]["fonts"]["pass"] and p7["checks"]["min_line_width_pt"]["measured"] >= 0.5, p7

    # 8. EPS outline
    p8 = _run_case(in_dir, "c8_eps_outline", {
        "journal": "J8", "file_name": "Fig8.eps", "format": "EPS", "width_mm": 89,
        "max_height_mm": 240, "dpi": 300, "color_mode": "RGB", "compression": None,
        "transparency_allowed": False, "fonts": "outline", "min_line_width_pt": 0.6, "max_file_size_mb": 10,
    }, stress_py)
    assert p8["all_pass"], p8
    assert p8["checks"]["fonts"]["measured"] == "outline", p8
    assert p8["checks"]["min_line_width_pt"]["measured"] >= 0.6, p8

    # 9. Tight max_height_mm cap
    p9 = _run_case(in_dir, "c9_height_cap", {
        "journal": "J9", "file_name": "Fig9.pdf", "format": "PDF", "width_mm": 89,
        "max_height_mm": 55, "dpi": 300, "color_mode": "RGB", "compression": None,
        "transparency_allowed": False, "fonts": "embed", "min_line_width_pt": 0.5, "max_file_size_mb": 5,
    }, stress_py)
    assert p9["all_pass"] and p9["checks"]["height_mm"]["measured"] <= 55.05, p9

    # 10. Negative test: impossibly small max_file_size_mb
    p10 = _run_case(in_dir, "c10_size_fail", {
        "journal": "J10", "file_name": "Fig10.tiff", "format": "TIFF", "width_mm": 89,
        "max_height_mm": 240, "dpi": 300, "color_mode": "RGB", "compression": "LZW",
        "transparency_allowed": False, "fonts": None, "min_line_width_pt": None, "max_file_size_mb": 0.0001,
    }, stress_py, expect_rc=1)
    assert p10["all_pass"] is False and p10["checks"]["file_size_mb"]["pass"] is False, p10

    # 11. Verify scripts/export_artwork.py wrapper also works identically
    wrap_py = ROOT / "scripts" / "export_artwork.py"
    req_w = in_dir / "c11_wrap.json"
    req_w.write_text(json.dumps({
        "journal": "J11", "file_name": "Fig11.pdf", "format": "PDF", "width_mm": 89,
        "max_height_mm": 240, "dpi": 300, "color_mode": "RGB", "compression": None,
        "transparency_allowed": False, "fonts": "embed", "min_line_width_pt": 0.5, "max_file_size_mb": 5,
    }), encoding="utf-8")
    pw = subprocess.run([sys.executable, "-X", "utf8", str(wrap_py), str(req_w), str(stress_py), str(root / "out_c11_wrap")],
                        capture_output=True, text=True, check=False)
    assert pw.returncode == 0, f"Wrapper failed:\n{pw.stdout}\n{pw.stderr}"
    assert json.loads((root / "out_c11_wrap" / "preflight.json").read_text(encoding="utf-8"))["all_pass"] is True


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir = root / "in"
        in_dir.mkdir()

        has_full = all(importlib.util.find_spec(m) is not None for m in ("matplotlib", "numpy", "pymupdf", "pypdf"))
        if has_full:
            _run_full_suite(root, in_dir)
            print("ALL 11 ARTWORK-EXPORT-PREFLIGHT V2 FULL-SUITE SELF-TESTS PASSED!")
        else:
            _run_pil_fallback(root, in_dir)
            print("ALL ARTWORK-EXPORT-PREFLIGHT V2 PIL-MODE SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
