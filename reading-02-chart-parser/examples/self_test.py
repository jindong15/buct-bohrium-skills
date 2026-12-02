#!/usr/bin/env python3
"""Zero-dependency self-test for reading-02-chart-parser."""
from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _write_minimal_png(path: Path, w: int, h: int) -> None:
    """Create a valid grayscale PNG using stdlib zlib + struct only."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xff" * w for _ in range(h))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    path.write_bytes(png)


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\n{p.stdout}\n{p.stderr}")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, work, out = root / "in", root / "work", root / "out"
        in_dir.mkdir(); work.mkdir(); out.mkdir()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-r02",
            "output_contract": {"required_fields": ["chart_data", "tables", "calibration"]},
        }), encoding="utf-8")
        _write_minimal_png(in_dir / "fig1_iv_curve.png", 800, 600)
        (in_dir / "table1_metrics.csv").write_text(
            "Device,PCE_percent,Jsc_mA_cm2\nControl,18.2,22.4\nTarget,21.5,24.1\n",
            encoding="utf-8",
        )
        # Note text also references Fig. 2 which has NO image file supplied -> must NOT fabricate
        (in_dir / "notes.md").write_text("Fig. 1 shows I-V curves. Fig. 2 is referenced in text without image.\n", encoding="utf-8")

        # 1. Inspect
        run([
            sys.executable, str(SCRIPTS / "chart_and_table_analyzer.py"),
            "--mode", "inspect", "--input-dir", str(in_dir), "--out-dir", str(work),
            "--export-tables", str(out / "extracted_tables.json"),
        ])
        insp = json.loads((work / "inspect_summary.json").read_text(encoding="utf-8"))
        assert insp["image_count"] == 1 and insp["images"][0]["width"] == 800 and insp["images"][0]["height"] == 600
        assert insp["table_count"] == 1 and (work / "inspect_digest.md").is_file()

        # 2. Calibrate linear + log10 + scale_bar
        spec = {
            "calibration_mode": "xy_axes",
            "x_axis": {"p0": 100, "v0": 0.0, "p1": 700, "v1": 1.2, "scale": "linear", "unit": "V"},
            "y_axis": {"p0": 500, "v0": 1.0, "p1": 100, "v1": 100.0, "scale": "log10", "unit": "mA/cm2"},
            "series": {"Target": [{"px": 400, "py": 300, "label": "midpoint"}]},
        }
        (work / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "chart_and_table_analyzer.py"), "--mode", "calibrate", "--spec", str(work / "spec.json"), "--out", str(work / "cal.json")])
        cal = json.loads((work / "cal.json").read_text(encoding="utf-8"))
        pt = cal["series"]["Target"][0]
        assert abs(pt["x"] - 0.6) < 1e-4 and abs(pt["y"] - 10.0) < 1e-4, pt

        # 3. Verify valid result.json
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-r02", "status": "partial",
            "chart_data": {"file": "fig1_iv_curve.png", "series": cal["series"]},
            "tables": insp["tables"], "calibration": cal,
            "sources": [{"file": "fig1_iv_curve.png"}, {"file": "table1_metrics.csv"}],
            "uncertainty": [{"figure": "Fig. 2", "reason": "unreported_missing_pixels"}],
            "change_records": [{"action": "pixel_to_data_log10_calibration"}],
        }), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "chart_and_table_analyzer.py"),
            "--mode", "verify", "--inspect", str(work / "inspect_summary.json"),
            "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"), "--out", str(work / "ver.json"),
        ], expect=0)

        # 4. Negative check: missing contract field fails rc=1
        (out / "bad_result.json").write_text(json.dumps({"case_id": "self-test-r02", "status": "success"}), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "chart_and_table_analyzer.py"),
            "--mode", "verify", "--result", str(out / "bad_result.json"), "--case", str(in_dir / "case.json"),
        ], expect=1)

    print("ALL READING-02 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
