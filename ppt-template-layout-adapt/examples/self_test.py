#!/usr/bin/env python3
"""
self_test.py — Self-contained verification for ppt-template-layout-adapt (ppt-710fbc72).
Tests template inspection, batch OOXML adaptation, and intentional detection of:
  - canvas overflow
  - crushed font (< 12 pt)
  - stretched image aspect ratio (> 5%)
  - inconsistent title fonts
"""

from __future__ import annotations

import json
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

        # Build a realistic template.pptx using stdlib writer with Calibri font
        tmpl_prof = {
            "template": {
                "slide_size": {"width_emu": 12192000, "height_emu": 6858000},
                "theme_fonts": {"major_latin": "Calibri", "minor_latin": "Calibri"},
            }
        }
        adapt_and_audit_deck._write_adapted_ooxml(
            [{"claim_title": "Template Title", "bullets": ["Placeholder body"]}],
            tmpl_prof,
            inp / "lab_template.pptx",
        )
        (inp / "task.md").write_text("Adapt 3 slides to lab_template.pptx enforcing Calibri and uniform margins.\n", encoding="utf-8")
        (inp / "case.json").write_text(
            json.dumps({"case_id": "ppt-adapt-test", "output_contract": {"required_fields": ["pptx_file", "batch_consistency"]}}),
            encoding="utf-8",
        )

        prof = inspect_template.inspect_case(inp, work)
        assert prof["template"]["theme_fonts"].get("major_latin") == "Calibri"

        plan = {
            "slides": [
                {"slide_no": 1, "layout_index": 0, "claim_title": "Catalyst Screening Overview", "bullets": ["Scope and motivation"]},
                {"slide_no": 2, "layout_index": 1, "claim_title": "Kinetic Activity Comparison", "bullets": ["1.8x TOF improvement", "Stable 48h operation"]},
                {"slide_no": 3, "layout_index": 1, "claim_title": "Conclusion & Limitations", "bullets": ["Validated at bench scale"]},
            ]
        }
        res_good = {
            "case_id": "ppt-adapt-test",
            "result": {"pptx_file": "adapted_presentation.pptx", "batch_consistency": {"slides_checked": 3, "consistent": True}},
            "status": "partial",
            "sources": ["lab_template.pptx"],
            "uncertainty": ["PDF preview skipped when soffice unavailable"],
        }
        (out / "result.json").write_text(json.dumps(res_good), encoding="utf-8")

        pptx_out = out / "adapted_presentation.pptx"
        rep_ok = adapt_and_audit_deck.adapt_and_audit(prof, plan, pptx_out, out / "result.json")
        assert rep_ok["passed"], f"Expected pass, got {rep_ok}"
        assert rep_ok["slide_count"] == 3 and rep_ok["title_fonts"] == ["Calibri"]

        # Negative test: inject canvas overflow, 9pt font, Times New Roman on slide 2, and a 4:1 image squeezed into 1:1 square
        import re as _re
        png_bytes = _make_wide_png(td / "wide.png")
        bad_pptx = out / "bad_adapted.pptx"
        with zipfile.ZipFile(pptx_out, "r") as zin, zipfile.ZipFile(bad_pptx, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "ppt/slides/slide2.xml":
                    txt = data.decode("utf-8")
                    txt = txt.replace('sz="2600"', 'sz="900"').replace('sz="2800"', 'sz="900"')
                    txt = txt.replace('typeface="Calibri"', 'typeface="Times New Roman"', 1)
                    txt = _re.sub(r'cx="\d+"', 'cx="15000000"', txt, count=1)
                    pic_xml = (
                        '<p:pic><p:nvPicPr><p:cNvPr id="9" name="Pic"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
                        '<p:blipFill><a:blip r:embed="rId9"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                        '<p:spPr><a:xfrm><a:off x="500000" y="500000"/><a:ext cx="1000000" cy="1000000"/></a:xfrm></p:spPr></p:pic>'
                    )
                    txt = txt.replace("</p:spTree>", pic_xml + "</p:spTree>")
                    data = txt.encode("utf-8")
                elif item.filename == "ppt/slides/_rels/slide2.xml.rels":
                    rtxt = data.decode("utf-8").replace(
                        "</Relationships>",
                        '<Relationship Id="rId9" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/wide.png"/></Relationships>',
                    )
                    data = rtxt.encode("utf-8")
                zout.writestr(item.filename, data)
            zout.writestr("ppt/media/wide.png", png_bytes)

        rep_bad = adapt_and_audit_deck.audit_pptx_ooxml(bad_pptx, prof, out / "result.json")
        assert not rep_bad["passed"]
        err_blob = "\n".join(rep_bad["errors"])
        assert "overflows slide canvas" in err_blob
        assert "crushed font size" in err_blob
        assert "aspect ratio distorted" in err_blob
        assert "Inconsistent title font" in err_blob

    print("PASS: ppt-template-layout-adapt self_test verified batch OOXML audit & layout/ratio guards.")


if __name__ == "__main__":
    test_template_adaptation_and_batch_auditor()
