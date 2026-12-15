#!/usr/bin/env python3
"""Zero-dependency (+ optional python-pptx) end-to-end self-test for ppt-paper-to-slides v2."""
from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _make_sample_png(path: Path, w: int = 320, h: int = 200) -> None:
    def _chunk(ct: bytes, d: bytes) -> bytes:
        c = ct + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes((0, 114, 178)) * w for _ in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b""))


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

        fig1_png = in_dir / "fig1_kinetics.png"
        _make_sample_png(fig1_png, 320, 200)

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-ppt-c7b80f0d-v2",
            "audience": "departmental seminar",
            "slide_count": 4,
            "output_contract": {"required_fields": ["case_id", "slide_evidence_map", "pptx_path", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")
        (in_dir / "paper.md").write_text(
            "# Introduction\n\nBiochar catalysts reduce dye waste under visible light.\n\n"
            "# Results\n\nFigure 1: Degradation kinetics of RhB reaching 94% removal in 45 min.\n\n"
            "Table 1: Kinetic rate constants across three calcination temperatures.",
            encoding="utf-8",
        )

        # 1. Extract storyline, registry & image assets
        run([sys.executable, str(SCRIPTS / "extract_paper_storyline.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        digest = (work / "storyline_digest.md").read_text(encoding="utf-8")
        assert "Figure 1" in digest and "Table 1" in digest and "fig1_kinetics.png" in digest

        # 2. Valid slide plan with aspect-ratio-locked two-column figure + result.json -> rc=0
        plan = {
            "slides": [
                {
                    "slide_no": 1,
                    "claim_title": "Visible-light biochar catalysis achieves 94% RhB removal",
                    "bullets": ["94% removal in 45 min under visible light", "Kinetic rates peak at optimal calcination"],
                    "figure_table_refs": ["Figure 1", "Table 1"],
                    "figure_image": str(fig1_png),
                    "figure_caption": "Figure 1: RhB degradation kinetics (45 min).",
                    "paper_anchors": ["B002", "B003"],
                    "speaker_notes": "Emphasize that Figure 1 demonstrates kinetics while Table 1 compares temperature regimes; prepare Q&A backup on lamp irradiance.",
                }
            ]
        }
        (work / "slide_plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-ppt-c7b80f0d-v2",
            "slide_evidence_map": [{"slide_no": 1, "anchors": ["B002", "B003"], "refs": ["Figure 1", "Table 1"]}],
            "pptx_path": "presentation.pptx",
            "status": "success",
            "sources": [{"file": "paper.md"}, {"file": "fig1_kinetics.png"}],
            "uncertainty": ["LibreOffice availability checked honestly at runtime."],
            "change_records": ["Generated v2 two-column aspect-locked PPTX with OOXML geometry audit."],
        }, ensure_ascii=False), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "build_and_verify_deck.py"),
             "--registry", str(work / "paper_registry.json"),
             "--plan", str(work / "slide_plan.json"),
             "--out-pptx", str(out / "presentation.pptx"),
             "--result", str(out / "result.json"),
             "--case", str(in_dir / "case.json")], expect=0)
        assert (out / "presentation.pptx").is_file()
        with zipfile.ZipFile(out / "presentation.pptx", "r") as zf:
            assert "ppt/slides/slide1.xml" in zf.namelist() and "ppt/notesSlides/notesSlide1.xml" in zf.namelist()

        # 3. Negative test: fabricated Figure 9 + duplicate speaker notes MUST fail rc=1
        bad_plan = {"slides": [{"claim_title": "Fake", "bullets": ["Bullet A"], "figure_table_refs": ["Figure 9"], "paper_anchors": ["B002"], "speaker_notes": "Bullet A"}]}
        (work / "bad_plan.json").write_text(json.dumps(bad_plan), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "build_and_verify_deck.py"),
             "--registry", str(work / "paper_registry.json"),
             "--plan", str(work / "bad_plan.json"),
             "--out-pptx", str(work / "bad.pptx")], expect=1)

    print("ALL PPT-PAPER-TO-SLIDES V2 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
