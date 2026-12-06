#!/usr/bin/env python3
"""Offline self-test for plotting-fluorescence-panel-scalebar (uses tempfile only)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "make_figure.py"


def _make_16bit_multipage_tif(path: Path, val1: int, val2: int) -> None:
    ome_xml = '<OME><Image><Pixels PhysicalSizeX="0.5" PhysicalSizeXUnit="um"><Channel Name="DAPI"/><Channel Name="GFP"/></Pixels></Image></OME>'
    p1 = Image.new("I;16", (120, 90), 0)
    ImageDraw.Draw(p1).ellipse([30, 20, 90, 70], fill=val1)
    p2 = Image.new("I;16", (120, 90), 0)
    ImageDraw.Draw(p2).rectangle([40, 25, 80, 65], fill=val2)
    p1.save(path, format="TIFF", save_all=True, append_images=[p2], description=ome_xml)


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, out_dir = root / "in", root / "out"
        in_dir.mkdir()

        _make_16bit_multipage_tif(in_dir / "sample_A.tif", 30000, 15000)
        _make_16bit_multipage_tif(in_dir / "sample_B.tif", 10000, 45000)
        (in_dir / "figure.json").write_text(json.dumps({
            "case_id": "self-test-b4718418",
            "scale_bar_um": 20.0,
            "samples": [{"name": "Control", "file": "sample_A.tif"}, {"name": "Treated", "file": "sample_B.tif"}],
        }), encoding="utf-8")

        p = subprocess.run([sys.executable, str(SCRIPT), str(in_dir), str(out_dir)], capture_output=True, text=True, check=False)
        assert p.returncode == 0, p.stderr

        info = json.loads((out_dir / "figure_info.json").read_text(encoding="utf-8"))
        assert info["channels"] == ["DAPI", "GFP"]
        assert info["display_ranges"]["DAPI"] == [0.0, 30000.0]
        assert info["display_ranges"]["GFP"] == [0.0, 45000.0]
        assert info["samples"][0]["scale_bar_px_native"] == 40.0
        assert (out_dir / "figure.pdf").is_file() and (out_dir / "figure.pdf").read_bytes().startswith(b"%PDF-")
        with Image.open(out_dir / "figure.png") as im:
            assert round(im.info.get("dpi", (0, 0))[0]) == 300
        svg_txt = (out_dir / "figure.svg").read_text(encoding="utf-8")
        assert "<text" in svg_txt and "Merge" in svg_txt

    print("ALL FLUORESCENCE-PANEL-SCALEBAR SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
