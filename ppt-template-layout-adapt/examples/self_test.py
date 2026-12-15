#!/usr/bin/env python3
"""
self_test.py — Self-contained v2 verification for ppt-template-layout-adapt (ppt-710fbc72).
Tests template + starting-deck + figure inspection, aspect-ratio-locked image embedding,
speaker notes writing, and intentional detection of:
  - canvas overflow
  - crushed font (< 12 pt)
  - stretched image aspect ratio (> 5%)
  - inconsistent title fonts
  - fabricated Figure reference & copy-pasted speaker notes
"""

from __future__ import annotations

import json
import re as _re
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import inspect_template  # noqa: E402
import adapt_and_audit_deck  # noqa: E402


def _make_wide_png(path: Path) -> bytes:
    from PIL import Image

    im = Image.new("RGB", (400, 100), (30, 80, 160))  # 4:1 ratio
    im.save(path)
    return path.read_bytes()


def test_template_adaptation_and_batch_auditor() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp, work, out = td / "input", td / "work", td / "output"
        inp.mkdir()
        work.mkdir()
        out.mkdir()

        tmpl_prof = {
            "template": {
                "slide_size": {"width_emu": 12192000, "height_emu": 6858000},
                "theme_fonts": {"major_latin": "Calibri", "minor_latin": "Calibri"},
            }
        }
        adapt_and_audit_deck._write_adapted_ooxml(
            [{"claim_title": "Template Title", "bullets": ["Placeholder body"], "speaker_notes": "Template notes"}],
            tmpl_prof,
            inp / "lab_template.pptx",
        )
        fig_path = inp / "fig1_kinetics.png"
        png_bytes = _make_wide_png(fig_path)
        (inp / "paper.md").write_text("Results in Fig. 1 show 1.8x TOF improvement across 48 h.\n", encoding="utf-8")
        (inp / "task.md").write_text("Adapt max 4 slides to lab_template.pptx enforcing Calibri and uniform margins.\n", encoding="utf-8")
        (inp / "case.json").write_text(
            json.dumps({"case_id": "ppt-adapt-test", "output_contract": {"required_fields": ["pptx_file", "batch_consistency"]}}),
            encoding="utf-8",
        )

        prof = inspect_template.inspect_case(inp, work)
        assert prof["template"]["theme_fonts"].get("major_latin") == "Calibri"
        assert prof["slide_limit"] == 4
        assert any("fig" in f.lower() for f in prof["registered_figures"])
        assert len(prof["available_images"]) >= 1

        plan = {
            "slides": [
                {
                    "slide_no": 1,
                    "layout_index": 0,
                    "claim_title": "Catalyst Screening Overview",
                    "bullets": ["Scope and motivation"],
                    "speaker_notes": "Introduce the catalyst screening objective and experimental constraints.",
                },
                {
                    "slide_no": 2,
                    "layout_index": 1,
                    "claim_title": "Kinetic Activity Comparison (Fig. 1)",
                    "bullets": ["1.8x TOF improvement", "Stable 48h operation"],
                    "figure_refs": ["Fig. 1"],
                    "figure_image": str(fig_path),
                    "figure_caption": "Fig. 1: Bench-scale kinetic TOF profile.",
                    "speaker_notes": "Walk through the bench-scale kinetic curve and highlight 48 hour stability.",
                },
                {
                    "slide_no": 3,
                    "layout_index": 1,
                    "claim_title": "Conclusion & Limitations",
                    "bullets": ["Validated at bench scale"],
                    "speaker_notes": "Summarize key take-home findings and note pilot scale-up remains untested.",
                },
            ]
        }
        res_good = {
            "case_id": "ppt-adapt-test",
            "result": {"pptx_file": "adapted_presentation.pptx", "batch_consistency": {"slides_checked": 3, "consistent": True}},
            "status": "partial",
            "sources": ["lab_template.pptx", "paper.md", "fig1_kinetics.png"],
            "uncertainty": ["PDF preview skipped when soffice unavailable"],
        }
        (out / "result.json").write_text(json.dumps(res_good), encoding="utf-8")

        pptx_out = out / "adapted_presentation.pptx"
        rep_ok = adapt_and_audit_deck.adapt_and_audit(prof, plan, pptx_out, out / "result.json")
        assert rep_ok["passed"], f"Expected pass, got {rep_ok}"
        assert rep_ok["slide_count"] == 3 and rep_ok["title_fonts"] == ["Calibri"]
        assert rep_ok["slides_with_notes"] == 3
        if rep_ok["pptx_backend"] == "python-pptx":
            assert rep_ok["embedded_picture_count"] == 1

        # Negative test 1: fabricated Fig. 9 + copy-pasted speaker notes
        bad_plan = json.loads(json.dumps(plan))
        bad_plan["slides"][1]["figure_refs"] = ["Fig. 9"]
        bad_plan["slides"][2]["speaker_notes"] = "Validated at bench scale"
        rep_plan_bad = adapt_and_audit_deck.audit_pptx_ooxml(pptx_out, prof, bad_plan, out / "result.json")
        assert not rep_plan_bad["passed"]
        p_errs = "\n".join(rep_plan_bad["errors"])
        assert "unregistered Figure/Table" in p_errs
        assert "copy-pasted" in p_errs

        # Negative test 2: inject canvas overflow, 9pt font, Times New Roman on slide 2, and a 4:1 image squeezed into 1:1
        bad_pptx = out / "bad_adapted.pptx"
        with zipfile.ZipFile(pptx_out, "r") as zin, zipfile.ZipFile(bad_pptx, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "ppt/slides/slide2.xml":
                    txt = data.decode("utf-8")
                    txt = txt.replace('sz="2400"', 'sz="900"').replace('sz="2600"', 'sz="900"')
                    txt = txt.replace('typeface="Calibri"', 'typeface="Times New Roman"', 1)
                    txt = _re.sub(r'cx="\d+"', 'cx="15000000"', txt, count=1)
                    pic_xml = (
                        '<p:pic><p:nvPicPr><p:cNvPr id="99" name="BadPic"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
                        '<p:blipFill><a:blip r:embed="rId99"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                        '<p:spPr><a:xfrm><a:off x="500000" y="500000"/><a:ext cx="1000000" cy="1000000"/></a:xfrm></p:spPr></p:pic>'
                    )
                    txt = txt.replace("</p:spTree>", pic_xml + "</p:spTree>")
                    data = txt.encode("utf-8")
                elif item.filename == "ppt/slides/_rels/slide2.xml.rels":
                    rtxt = data.decode("utf-8").replace(
                        "</Relationships>",
                        '<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/wide_bad.png"/></Relationships>',
                    )
                    data = rtxt.encode("utf-8")
                zout.writestr(item.filename, data)
            zout.writestr("ppt/media/wide_bad.png", png_bytes)

        rep_bad = adapt_and_audit_deck.audit_pptx_ooxml(bad_pptx, prof, plan, out / "result.json")
        assert not rep_bad["passed"]
        err_blob = "\n".join(rep_bad["errors"])
        assert "overflows slide canvas" in err_blob
        assert "crushed font size" in err_blob
        assert "aspect ratio distorted" in err_blob
        assert "Inconsistent title font" in err_blob

    print("PASS: ppt-template-layout-adapt v2 self_test verified media embedding, notes, provenance & OOXML guards.")


if __name__ == "__main__":
    test_template_adaptation_and_batch_auditor()
