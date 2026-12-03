#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for ppt-paper-to-slides."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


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
            "case_id": "self-test-ppt-c7b80f0d",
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

        # 1. Extract storyline & registry
        run([sys.executable, str(SCRIPTS / "extract_paper_storyline.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        digest = (work / "storyline_digest.md").read_text(encoding="utf-8")
        assert "Figure 1" in digest and "Table 1" in digest and len(digest.encode("utf-8")) <= 3000

        # 2. Valid slide plan + result.json -> generates valid OOXML .pptx & passes rc=0
        plan = {
            "slides": [
                {
                    "slide_no": 1,
                    "claim_title": "Visible-light biochar catalysis achieves 94% RhB removal",
                    "bullets": ["94% removal in 45 min under visible light", "Kinetic rates peak at optimal calcination"],
                    "figure_table_refs": ["Figure 1", "Table 1"],
                    "paper_anchors": ["B002", "B003"],
                    "speaker_notes": "Emphasize that Figure 1 demonstrates kinetics while Table 1 compares temperature regimes; check Q&A backup for lamp wattage.",
                }
            ]
        }
        (work / "slide_plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-ppt-c7b80f0d",
            "slide_evidence_map": [{"slide_no": 1, "anchors": ["B002", "B003"], "refs": ["Figure 1", "Table 1"]}],
            "pptx_path": "presentation.pptx",
            "status": "success",
            "sources": [{"file": "paper.md"}],
            "uncertainty": ["LibreOffice unavailable in pure stdlib self-test; XML deck validated."],
            "change_records": [],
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

    print("ALL PPT-PAPER-TO-SLIDES SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
