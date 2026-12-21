#!/usr/bin/env python3
"""Offline end-to-end self-test for ppt-paper-to-slides v3."""
from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
NS_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def _make_sample_png(path: Path, w: int = 320, h: int = 200, rgb=(0, 114, 178)) -> None:
    def _chunk(ct: bytes, d: bytes) -> bytes:
        c = ct + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b""))


def _make_sample_docx(path: Path) -> None:
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        "<w:p><w:r><w:t>Experimental Setup: All reactions ran at 25 C under visible light (420 nm).</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Scheme 1: Schematic workflow of biochar synthesis and photocatalytic testing.</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Temp</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Rate k</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>600 C</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>0.062 min-1</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        "</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        zf.writestr("word/document.xml", doc_xml)


def _make_sample_template_pptx(path: Path) -> None:
    from pptx import Presentation  # type: ignore

    prs = Presentation()
    # Add a leftover sample slide that v3 MUST clear cleanly
    s0 = prs.slides.add_slide(prs.slide_layouts[0])
    if s0.shapes.title:
        s0.shapes.title.text = "LEFTOVER_SAMPLE_SLIDE_SHOULD_BE_REMOVED"
    prs.save(str(path))


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, work, out = root / "in", root / "work", root / "out"
        in_dir.mkdir(); work.mkdir(); out.mkdir()

        fig1_png = in_dir / "fig1_kinetics.png"
        fig2_png = in_dir / "fig2_reuse.png"
        tpl_pptx = in_dir / "dept_template.pptx"
        _make_sample_png(fig1_png, 320, 200, (0, 114, 178))
        _make_sample_png(fig2_png, 260, 220, (213, 94, 0))
        _make_sample_docx(in_dir / "methods.docx")
        _make_sample_template_pptx(tpl_pptx)

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-ppt-c7b80f0d-v3",
            "audience": "departmental seminar",
            "max_slides": 5,
            "duration_minutes": 10,
            "output_contract": {"required_fields": ["case_id", "slide_evidence_map", "pptx_path", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")
        (in_dir / "task.md").write_text("Convert this paper into at most 5 slides for a 10 minutes academic seminar.", encoding="utf-8")
        (in_dir / "paper.md").write_text(
            "# Abstract\n\nBiochar catalysts achieve 94% dye removal under visible light in 45 min.\n\n"
            "# Introduction\n\nPrior adsorbents saturated quickly; we hypothesize N-doped biochar enables sustained degradation.\n\n"
            "# Results\n\nFigure 1: Degradation kinetics of RhB reaching 94% removal in 45 min.\n\n"
            "Figure 2: Five-cycle stability retaining 89% activity.\n\n"
            "Table 1: Kinetic rate constants across three calcination temperatures (p < 0.01).\n\n"
            "# Limitations\n\nEvaluated only in synthetic wastewater without dissolved humic interference.",
            encoding="utf-8",
        )

        # 1. Extract storyline, full sources, registry & template
        run([sys.executable, str(SCRIPTS / "extract_paper_storyline.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        reg = json.loads((work / "paper_registry.json").read_text(encoding="utf-8"))
        digest = (work / "storyline_digest.md").read_text(encoding="utf-8")
        assert reg["template"] and reg["template"]["file"] == "dept_template.pptx"
        assert reg["constraints"]["slide_count_rule"]["max_slides"] == 5
        assert len(reg["source_records"]) == 2
        assert any(ft["norm_id"] == "scheme1" and ft["is_schematic_not_data"] for ft in reg["figures_and_tables"])
        assert "Figure 1" in digest and "Table 1" in digest and "Scheme 1" in digest
        assert (work / "extracted_sources").is_dir() and any((work / "extracted_sources").iterdir())

        # 2. Positive: 5-slide bilingual deck on real template w/ tiled figures, native table, --sync-result & md report
        anchors = [b["anchor"] for b in reg["blocks"]]
        a0 = anchors[0]
        a1 = anchors[min(1, len(anchors) - 1)]
        a_res = next(b["anchor"] for b in reg["blocks"] if "Figure 1" in b["text"])
        a_tab = next(b["anchor"] for b in reg["blocks"] if "Table 1" in b["text"])
        a_lim = next(b["anchor"] for b in reg["blocks"] if "Limitations" in b["section"])

        valid_plan = {
            "footer_text": "BUCT Research Seminar | Biochar Catalysis",
            "date_text": "2026-12",
            "hide_footer_on_cover": True,
            "slides": [
                {
                    "slide_no": 1,
                    "role": "cover",
                    "layout_index": 0,
                    "claim_title": "可见光生物炭催化高效降解染料",
                    "subtitle": "Visible-Light Biochar Catalysis for RhB Removal",
                    "authors": "Research Group Demo",
                    "affiliation": "Beijing University of Chemical Technology",
                    "paper_anchors": [a0],
                    "speaker_notes": "Welcome everyone. Today I summarize how N-doped biochar sustains visible-light dye degradation over five cycles.",
                },
                {
                    "slide_no": 2,
                    "role": "method",
                    "layout_index": 1,
                    "claim_title": "Synthesis workflow and photocatalytic test conditions",
                    "bullets": ["25 C reaction temperature under 420 nm light", "Schematic workflow defined in Scheme 1"],
                    "figure_table_refs": ["Scheme 1"],
                    "paper_anchors": [a1],
                    "speaker_notes": "Note that Scheme 1 is strictly a conceptual workflow diagram rather than quantitative data; move next to kinetic performance.",
                },
                {
                    "slide_no": 3,
                    "role": "results",
                    "layout_index": 1,
                    "claim_title": "N-doped biochar reaches 94% removal and 89% reuse",
                    "bullets": ["94% RhB removal in 45 min (Figure 1)", "89% activity retained over 5 cycles (Figure 2)"],
                    "figures": [
                        {"image_path": str(fig1_png), "caption": "Figure 1: RhB kinetics."},
                        {"image_path": str(fig2_png), "caption": "Figure 2: 5-cycle reuse."},
                    ],
                    "figure_table_refs": ["Figure 1", "Figure 2"],
                    "paper_anchors": [a_res],
                    "speaker_notes": "Highlight the steep initial drop in Figure 1 and minimal deactivation across cycles in Figure 2; anticipate irradiance questions.",
                },
                {
                    "slide_no": 4,
                    "role": "results",
                    "layout_index": 1,
                    "claim_title": "Calcination at 600 C significantly boosts rate k",
                    "bullets": ["Rate constant peaks at 600 C (p < 0.01)", "Compare three thermal regimes in Table 1"],
                    "table": {
                        "caption": "Table 1: Kinetic rate constants.",
                        "headers": ["Temp (C)", "Rate k (min-1)"],
                        "rows": [["500", "0.031"], ["600", "0.062"], ["700", "0.044"]],
                    },
                    "figure_table_refs": ["Table 1"],
                    "paper_anchors": [a_tab],
                    "speaker_notes": "Point out the volcano-like trend peaking at 600 C and clarify that statistical testing confirms p < 0.01 significance.",
                },
                {
                    "slide_no": 5,
                    "role": "limitations",
                    "layout_index": 1,
                    "claim_title": "Scope limitations and next validation steps",
                    "bullets": ["Tested only in synthetic dye wastewater", "Humic acid interference remains untested"],
                    "paper_anchors": [a_lim],
                    "speaker_notes": "Close honestly by scoping claims to synthetic matrices and proposing real industrial effluent trials as future work.",
                },
            ],
        }
        plan_path = work / "slide_plan.json"
        plan_path.write_text(json.dumps(valid_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        out_pptx = out / "presentation.pptx"
        out_result = out / "result.json"
        out_report = work / "verify_report.json"
        out_md = out / "evidence_and_render_report.md"

        run([
            sys.executable, str(SCRIPTS / "build_and_verify_deck.py"),
            "--registry", str(work / "paper_registry.json"),
            "--plan", str(plan_path),
            "--out-pptx", str(out_pptx),
            "--result", str(out_result),
            "--case", str(in_dir / "case.json"),
            "--out-report", str(out_report),
            "--md-report-out", str(out_md),
            "--sync-result",
        ], expect=0)

        rep = json.loads(out_report.read_text(encoding="utf-8"))
        assert rep["passed"] is True and rep["error_count"] == 0
        assert rep["pptx_backend"] == "python-pptx_v3"
        assert rep["slide_count"] == 5
        assert rep["unused_placeholder_count"] == 0
        assert rep["embedded_picture_count"] == 2
        assert rep["table_count"] == 1
        assert rep["slides_with_notes"] == 5
        assert out_md.is_file() and "Slide-by-Slide Page-to-Paper Evidence Map" in out_md.read_text(encoding="utf-8")

        synced = json.loads(out_result.read_text(encoding="utf-8"))
        for req_k in ("case_id", "slide_evidence_map", "pptx_path", "status", "sources", "uncertainty"):
            assert req_k in synced, f"Missing synced key {req_k}"

        with zipfile.ZipFile(out_pptx, "r") as zf:
            names = set(zf.namelist())
            assert "ppt/slides/slide1.xml" in names and "ppt/slides/slide5.xml" in names
            assert "ppt/slides/slide6.xml" not in names
            s1_txt = zf.read("ppt/slides/slide1.xml").decode("utf-8", errors="ignore")
            assert "LEFTOVER_SAMPLE_SLIDE_SHOULD_BE_REMOVED" not in s1_txt
            s4_root = ET.fromstring(zf.read("ppt/slides/slide4.xml"))
            assert s4_root.find(f".//{NS_A}tbl") is not None

        # 3. Six negative guards (all MUST exit 1)
        def _run_neg(name: str, slides_override, extra_args=None):
            pfile = work / f"neg_{name}.json"
            pfile.write_text(json.dumps({"slides": slides_override}, ensure_ascii=False), encoding="utf-8")
            cmd = [
                sys.executable, str(SCRIPTS / "build_and_verify_deck.py"),
                "--registry", str(work / "paper_registry.json"),
                "--plan", str(pfile),
                "--out-pptx", str(work / f"neg_{name}.pptx"),
            ] + (extra_args or [])
            run(cmd, expect=1)

        base_slide = {
            "claim_title": "Valid claim",
            "bullets": ["Observation alpha in experiment"],
            "figure_table_refs": ["Figure 1"],
            "paper_anchors": [a_res],
            "speaker_notes": "Explain measurement conditions, error bounds, and transition into the next comparison slide.",
        }

        # (a) Fabricated Figure 9
        _run_neg("fab_fig", [{**base_slide, "figure_table_refs": ["Figure 9"]}])
        # (b) Copy-pasted speaker notes
        _run_neg("dup_notes", [{**base_slide, "bullets": ["Biochar reaches ninety four percent removal in forty five minutes"], "speaker_notes": "Biochar reaches ninety four percent removal in forty five minutes"}])
        # (c) Schematic Scheme 1 framed as empirical results
        _run_neg("schematic_results", [{**base_slide, "role": "results", "claim_title": "Experimental results confirm synthesis", "figure_table_refs": ["Scheme 1"]}])
        # (d) max_slides violation (6 > 5)
        _run_neg("max_slides", [dict(base_slide, claim_title=f"Slide {i}") for i in range(6)])
        # (e) Missing output_contract field (without --sync-result)
        bad_res = work / "bad_result.json"
        bad_res.write_text(json.dumps({"case_id": "self-test-ppt-c7b80f0d-v3", "status": "success"}), encoding="utf-8")
        _run_neg("bad_contract", [base_slide], ["--result", str(bad_res), "--case", str(in_dir / "case.json")])
        # (f) Missing paper_anchors
        _run_neg("no_anchors", [{**base_slide, "paper_anchors": []}])

    print("ALL PPT-PAPER-TO-SLIDES V3 SELF-TESTS PASSED (5-slide bilingual template + 6 negative guards)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
