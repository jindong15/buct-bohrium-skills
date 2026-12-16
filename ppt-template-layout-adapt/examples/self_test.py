#!/usr/bin/env python3
"""
self_test.py — Self-contained v3 verification for ppt-template-layout-adapt (ppt-710fbc72).
Verifies:
  1. Multi-layout template creation + starting draft deck (with native table, embedded 4:1 figure,
     and baseline defects) disambiguation & profiling.
  2. Positive 5-slide bilingual adaptation: Cover + Two-Column Text+Figure + Native Data Table +
     Multi-Figure Tiling + Conclusion, with --sync-result and adaptation_report.md.
  3. Negative OOXML/plan/contract guards:
     (a) canvas overflow, (b) text-box vertical overflow at 12 pt, (c) 2D shape overlap,
     (d) <12 pt crushed font, (e) >5% stretched image, (f) inconsistent title font/position,
     (g) unregistered Fig. 9, (h) copy-pasted speaker notes, (i) missing output_contract key,
     and (j) template slide_size mismatch.
"""

from __future__ import annotations

import json
import re as _re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import adapt_and_audit_deck  # noqa: E402
import inspect_template  # noqa: E402


def _make_png(path: Path, w: int, h: int, color: tuple[int, int, int]) -> bytes:
    from PIL import Image

    im = Image.new("RGB", (w, h), color)
    im.save(path)
    return path.read_bytes()


def _build_multi_layout_template(path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    # Add a sample slide that adapt_and_audit_deck must cleanly clear
    sample = prs.slides.add_slide(prs.slide_layouts[0])
    if sample.shapes.title:
        sample.shapes.title.text = "Sample Template Cover"
    prs.save(str(path))


def _build_starting_draft(path: Path, fig_bytes: bytes) -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Draft Findings"
    for r in s1.shapes.title.text_frame.paragraphs[0].runs:
        r.font.name = "Times New Roman"
    tb = s1.shapes.add_textbox(Inches(1), Inches(2), Inches(5), Inches(2))
    p = tb.text_frame.paragraphs[0]
    run = p.add_run()
    run.text = "Crushed draft text"
    run.font.size = Pt(9)

    tbl_shape = s1.shapes.add_table(2, 2, Inches(6.5), Inches(2), Inches(5), Inches(1.5))
    tbl_shape.table.cell(0, 0).text = "Catalyst"
    tbl_shape.table.cell(0, 1).text = "TOF"
    tbl_shape.table.cell(1, 0).text = "Cu-Zn"
    tbl_shape.table.cell(1, 1).text = "1.8x"

    tmp_img = path.parent / "_tmp_draft_embed.png"
    tmp_img.write_bytes(fig_bytes)
    s1.shapes.add_picture(str(tmp_img), Inches(1), Inches(4.5), width=Inches(4), height=Inches(1))
    prs.save(str(path))
    tmp_img.unlink()


def test_v3_template_adaptation_and_guards() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp, work, out = td / "input", td / "work", td / "output"
        inp.mkdir()
        work.mkdir()
        out.mkdir()

        tmpl_path = inp / "conference_template.pptx"
        draft_path = inp / "starting_draft_deck.pptx"
        _build_multi_layout_template(tmpl_path)

        fig1 = inp / "fig1_kinetics.png"
        fig2 = inp / "fig2_selectivity.png"
        png_wide = _make_png(fig1, 400, 100, (30, 80, 160))  # 4:1
        _make_png(fig2, 300, 200, (40, 140, 90))  # 3:2
        _build_starting_draft(draft_path, png_wide)

        (inp / "paper.md").write_text(
            "Abstract: We evaluate Cu-Zn catalysts.\n"
            "Section 3.1: Results in Fig. 1 show 1.8x TOF improvement across 48 h.\n"
            "Section 3.2: Table 1 summarizes conversion and selectivity across three catalysts.\n"
            "Section 3.3: Fig. 2 confirms >92% selectivity retention.\n",
            encoding="utf-8",
        )
        (inp / "task.md").write_text(
            "Adapt starting_draft_deck.pptx and paper.md to conference_template.pptx.\n"
            "Strictly 5 slides for 10 minutes talk; target audience: thesis committee.\n",
            encoding="utf-8",
        )
        (inp / "case.json").write_text(
            json.dumps({"case_id": "ppt-adapt-v3-test", "output_contract": {"required_fields": ["pptx_file", "batch_consistency", "layout_mapping"]}}),
            encoding="utf-8",
        )

        prof = inspect_template.inspect_case(inp, work)
        assert prof["template"] is not None and prof["template"]["file"] == "conference_template.pptx"
        assert prof["starting_deck"] is not None and prof["starting_deck"]["file"] == "starting_draft_deck.pptx"
        assert prof["constraints"]["slide_count_rule"]["exact_slides"] == 5
        assert prof["constraints"]["duration_minutes"] == 10
        assert len(prof["starting_deck"]["slides"][0]["tables"]) == 1
        assert len(prof["starting_deck"]["baseline_issues"]) >= 1
        assert any("fig" in f.lower() for f in prof["registered_figures"])
        assert any("table" in t.lower() for t in prof["registered_tables"])
        assert len(prof["available_images"]) >= 2

        # Pick valid layout indices from template
        layouts = prof["template"]["layouts"]
        cov_idx = next((l["index"] for l in layouts if l["role"] == "cover"), 0)
        cnt_idx = next((l["index"] for l in layouts if l["role"] in {"content", "two_column"}), min(1, len(layouts) - 1))

        plan = {
            "footer_text": "BUCT Research Seminar | Cu-Zn Catalysis",
            "date_text": "2026-12",
            "hide_footer_on_cover": True,
            "slides": [
                {
                    "slide_no": 1,
                    "role": "cover",
                    "layout_index": cov_idx,
                    "claim_title": "Cu-Zn Catalyst Kinetics & Selectivity",
                    "subtitle": "催化动力学与模板适配汇报",
                    "authors": "Research Team",
                    "paper_anchors": ["Abstract"],
                    "speaker_notes": "Welcome the thesis committee and introduce the catalytic kinetics problem.",
                },
                {
                    "slide_no": 2,
                    "role": "two_column",
                    "layout_index": cnt_idx,
                    "claim_title": "1.8x TOF Gain Across 48 h (Fig. 1)",
                    "bullets": ["1.8x TOF improvement over baseline", "Stable 48h continuous operation"],
                    "figure_refs": ["Fig. 1"],
                    "figure_image": str(fig1),
                    "figure_caption": "Fig. 1: Kinetic TOF profile over 48 hours.",
                    "paper_anchors": ["Section 3.1, Fig. 1"],
                    "speaker_notes": "Highlight the steady activity plateau demonstrated in the bench kinetic trace.",
                },
                {
                    "slide_no": 3,
                    "role": "content",
                    "layout_index": cnt_idx,
                    "claim_title": "Catalyst Benchmark Comparison (Table 1)",
                    "bullets": ["Cu-Zn outperforms ZnO and Cu-only baselines"],
                    "table": {
                        "headers": ["Catalyst", "TOF (h^-1)", "Selectivity"],
                        "rows": [["Cu-Zn", "1.8x", "92.4%"], ["Cu-only", "1.1x", "81.0%"], ["ZnO", "0.6x", "68.5%"]],
                        "caption": "Table 1: Benchmarked catalytic metrics.",
                    },
                    "figure_refs": ["Table 1"],
                    "paper_anchors": ["Section 3.2, Table 1"],
                    "speaker_notes": "Compare conversion and selectivity tradeoffs across the three tested formulations.",
                },
                {
                    "slide_no": 4,
                    "role": "figure_focus",
                    "layout_index": cnt_idx,
                    "claim_title": "Dual-Figure Stability Evidence (Fig. 1 & Fig. 2)",
                    "figures": [
                        {"image_path": str(fig1), "caption": "Fig. 1: Activity retention"},
                        {"image_path": str(fig2), "caption": "Fig. 2: >92% selectivity"},
                    ],
                    "figure_refs": ["Fig. 1", "Fig. 2"],
                    "paper_anchors": ["Section 3.1, 3.3"],
                    "speaker_notes": "Walk through both panels to show activity and selectivity hold simultaneously.",
                },
                {
                    "slide_no": 5,
                    "role": "conclusion",
                    "layout_index": cnt_idx,
                    "claim_title": "Conclusions & Pilot Scale-Up Limits",
                    "bullets": ["Bench stability verified over 48 h", "Pilot-scale heat transfer remains open"],
                    "paper_anchors": ["Conclusion"],
                    "speaker_notes": "Summarize core findings and transparently note pilot scale-up limitations.",
                },
            ],
        }
        plan_path = work / "adapt_plan.json"
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

        res_seed = {
            "case_id": "ppt-adapt-v3-test",
            "status": "complete",
            "sources": ["conference_template.pptx", "starting_draft_deck.pptx", "paper.md"],
            "uncertainty": [],
        }
        res_path = out / "result.json"
        res_path.write_text(json.dumps(res_seed), encoding="utf-8")

        pptx_out = out / "adapted_presentation.pptx"
        rep_path = work / "layout_audit.json"
        md_rep_path = out / "adaptation_report.md"

        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "adapt_and_audit_deck.py"),
                "--profile", str(work / "template_profile.json"),
                "--plan", str(plan_path),
                "--out-pptx", str(pptx_out),
                "--result", str(res_path),
                "--report-out", str(rep_path),
                "--md-report-out", str(md_rep_path),
                "--sync-result",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert proc.returncode == 0, f"adapt_and_audit_deck CLI failed: {proc.stdout}\n{proc.stderr}"
        rep_ok = json.loads(rep_path.read_text(encoding="utf-8"))
        assert rep_ok["passed"] and rep_ok["error_count"] == 0, f"Expected pass, got {rep_ok}"
        assert rep_ok["slide_count"] == 5
        assert rep_ok["unused_placeholder_count"] == 0
        assert rep_ok["embedded_picture_count"] == 3
        assert rep_ok["table_count"] == 1
        assert rep_ok["slides_with_notes"] == 5
        assert rep_ok["min_font_pt"] >= 12.0
        assert md_rep_path.is_file() and "Before-vs-After" in md_rep_path.read_text(encoding="utf-8")
        synced = json.loads(res_path.read_text(encoding="utf-8"))
        assert all(k in synced for k in ("pptx_file", "batch_consistency", "layout_mapping"))

        # Negative test A: fabricated Fig. 9 + copy-pasted speaker notes + missing contract key
        bad_plan = json.loads(json.dumps(plan))
        bad_plan["slides"][1]["figure_refs"] = ["Fig. 9"]
        bad_plan["slides"][4]["speaker_notes"] = "Bench stability verified over 48 h Pilot-scale heat transfer remains open"
        bad_res = out / "bad_result.json"
        bad_res.write_text(json.dumps({"case_id": "ppt-adapt-v3-test"}), encoding="utf-8")
        rep_plan_bad = adapt_and_audit_deck.audit_pptx_ooxml(pptx_out, prof, bad_plan, bad_res, backend_used="python-pptx")
        p_errs = "\n".join(rep_plan_bad["errors"])
        assert "unregistered Figure/Table" in p_errs
        assert "copy-pasted" in p_errs
        assert "Missing output_contract field" in p_errs

        # Negative test B: inject canvas overflow, 2D shape overlap, vertical text overflow at 12pt,
        # crushed 9pt font, mixed title font + shifted title pos, stretched 4:1->1:1 pic, and slide_size mismatch
        bad_pptx = out / "bad_adapted.pptx"
        with zipfile.ZipFile(pptx_out, "r") as zin, zipfile.ZipFile(bad_pptx, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "ppt/presentation.xml":
                    data = _re.sub(r'cx="\d+" cy="\d+"', 'cx="9144000" cy="6858000"', data.decode("utf-8"), count=1).encode("utf-8")
                elif item.filename == "ppt/slides/slide2.xml":
                    txt = data.decode("utf-8")
                    txt = txt.replace('sz="2400"', 'sz="900"')
                    txt = txt.replace('typeface="Calibri"', 'typeface="Times New Roman"', 1)
                    # Shift title shape position by > 0.25 in (replace first empty <p:spPr/> in Title shape)
                    txt = txt.replace(
                        "<p:spPr/>",
                        '<p:spPr><a:xfrm><a:off x="900000" y="900000"/><a:ext cx="8000000" cy="900000"/></a:xfrm></p:spPr>',
                        1,
                    )
                    # Inject overlapping/overflowing huge textbox with long text so vertical overflow & 2D overlap trigger
                    huge_txt = "Overflow sentence word " * 80
                    extra_sp = (
                        '<p:sp><p:nvSpPr><p:cNvPr id="98" name="OverflowOverlapBox"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                        '<p:spPr><a:xfrm><a:off x="500000" y="500000"/><a:ext cx="14000000" cy="400000"/></a:xfrm>'
                        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                        f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr sz="1200"/><a:t>{huge_txt}</a:t></a:r></a:p></p:txBody></p:sp>'
                    )
                    pic_xml = (
                        '<p:pic><p:nvPicPr><p:cNvPr id="99" name="BadPic"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
                        '<p:blipFill><a:blip r:embed="rId99"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                        '<p:spPr><a:xfrm><a:off x="500000" y="500000"/><a:ext cx="1000000" cy="1000000"/></a:xfrm></p:spPr></p:pic>'
                    )
                    txt = txt.replace("</p:spTree>", extra_sp + pic_xml + "</p:spTree>")
                    data = txt.encode("utf-8")
                elif item.filename == "ppt/slides/_rels/slide2.xml.rels":
                    rtxt = data.decode("utf-8").replace(
                        "</Relationships>",
                        '<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/wide_bad.png"/></Relationships>',
                    )
                    data = rtxt.encode("utf-8")
                zout.writestr(item.filename, data)
            zout.writestr("ppt/media/wide_bad.png", png_wide)

        rep_bad = adapt_and_audit_deck.audit_pptx_ooxml(bad_pptx, prof, plan, res_path, backend_used="python-pptx")
        assert not rep_bad["passed"]
        err_blob = "\n".join(rep_bad["errors"])
        for needle in (
            "does not match template slide_size",
            "overflows slide canvas",
            "crushed font size",
            "text overflows box",
            "aspect ratio distorted",
            "2D shape overlap",
            "Inconsistent title font",
            "Inconsistent title box position",
        ):
            assert needle in err_blob, f"Missing expected guard '{needle}' in:\n{err_blob}"

    print("PASS: ppt-template-layout-adapt v3 self_test verified all positive & 10 negative guards.")


if __name__ == "__main__":
    test_v3_template_adaptation_and_guards()
