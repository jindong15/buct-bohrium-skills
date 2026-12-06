#!/usr/bin/env python3
"""End-to-end offline self-test for plotting-artwork-export-preflight (uses tempfile only)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "export_artwork.py"


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, out_pass, out_fail = root / "in", root / "out_pass", root / "out_fail"
        in_dir.mkdir()

        # Synthetic plot script returning a PIL RGB image (works without matplotlib)
        plot_py = in_dir / "plot_demo.py"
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
            "case_id": "self-test-aa714625",
            "file_name": "fig1_export.tiff",
            "format": "TIFF",
            "width_mm": 85.0,
            "height_mm": 60.0,
            "dpi": 300,
            "color_mode": "RGB",
            "compression": "lzw",
            "transparent": False,
            "max_size_mb": 5.0,
        }
        (in_dir / "req_ok.json").write_text(json.dumps(req_ok), encoding="utf-8")

        p1 = subprocess.run([sys.executable, str(SCRIPT), str(in_dir / "req_ok.json"), str(plot_py), str(out_pass)],
                            capture_output=True, text=True, check=False)
        assert p1.returncode == 0, f"Expected rc=0, got {p1.returncode}:\n{p1.stdout}\n{p1.stderr}"
        pref = json.loads((out_pass / "preflight.json").read_text(encoding="utf-8"))
        assert pref["all_pass"] is True, pref
        assert (out_pass / "fig1_export.tiff").is_file()
        assert json.loads((out_pass / "result.json").read_text(encoding="utf-8"))["status"] == "success"

        # Negative test: impossibly small max_size_mb must fail rc=1 and report all_pass=false honestly
        req_bad = dict(req_ok, max_size_mb=0.0001)
        (in_dir / "req_bad.json").write_text(json.dumps(req_bad), encoding="utf-8")
        p2 = subprocess.run([sys.executable, str(SCRIPT), str(in_dir / "req_bad.json"), str(plot_py), str(out_fail)],
                            capture_output=True, text=True, check=False)
        assert p2.returncode == 1, f"Expected rc=1 on size violation, got {p2.returncode}"
        pref_bad = json.loads((out_fail / "preflight.json").read_text(encoding="utf-8"))
        assert pref_bad["all_pass"] is False and pref_bad["checks"]["file_size_mb"]["pass"] is False

    print("ALL ARTWORK-EXPORT-PREFLIGHT SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
