#!/usr/bin/env python3
"""
build_and_verify_deck.py — Builds/updates an editable .pptx deck from slide_plan.json
(preserving template masters when python-pptx is installed, or emitting valid OOXML .pptx
using pure stdlib fallback), verifies Figure/Table IDs against paper_registry.json,
checks bullet overflow & speaker-note non-repetition, attempts real PDF/PNG preview rendering
if LibreOffice/pymupdf are present, and validates Harbor output_contract.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import xml.sax.saxutils as sax
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


def _norm_ref(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw.strip()).lower()
    s = s.replace("figure ", "fig ").replace("fig.", "fig")
    return re.sub(r"\s+", "", s)


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return keys


def _write_minimal_ooxml_pptx(slides: List[Dict[str, Any]], out_pptx: Path) -> str:
    """Create a valid editable .pptx archive with slide text + notesSlides via pure stdlib."""
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, len(slides))
    with zipfile.ZipFile(out_pptx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        slide_overrides = "".join(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
            for i in range(1, n + 1)
        )
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
            '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
            '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
            f'{slide_overrides}</Types>',
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            '</Relationships>',
        )
        sld_ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{i + 1}"/>' for i in range(1, n + 1))
        zf.writestr(
            "ppt/presentation.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldIdLst>{sld_ids}</p:sldIdLst>'
            '<p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        )
        pres_rels = "".join(
            f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
            for i in range(1, n + 1)
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
            f'{pres_rels}</Relationships>',
        )
        zf.writestr(
            "ppt/theme/theme1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="AcademicTheme">'
            '<a:themeElements><a:clrScheme name="Academic"><a:dk1><a:srgbClr val="111827"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
            '<a:dk2><a:srgbClr val="1F2937"/></a:dk2><a:lt2><a:srgbClr val="F3F4F6"/></a:lt2>'
            '<a:accent1><a:srgbClr val="1D4ED8"/></a:accent1><a:accent2><a:srgbClr val="047857"/></a:accent2>'
            '<a:accent3><a:srgbClr val="B45309"/></a:accent3><a:accent4><a:srgbClr val="6D28D9"/></a:accent4>'
            '<a:accent5><a:srgbClr val="0F766E"/></a:accent5><a:accent6><a:srgbClr val="BE123C"/></a:accent6>'
            '<a:hlink><a:srgbClr val="2563EB"/></a:hlink><a:folHlink><a:srgbClr val="7C3AED"/></a:folHlink></a:clrScheme>'
            '<a:fontScheme name="Standard"><a:majorFont><a:latin typeface="Arial"/></a:majorFont><a:minorFont><a:latin typeface="Arial"/></a:minorFont></a:fontScheme>'
            '<a:fmtScheme name="Simple"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
            '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
            '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
            '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>',
        )
        zf.writestr(
            "ppt/slideMasters/slideMaster1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6"/>'
            '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        )
        zf.writestr(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/></Relationships>',
        )
        zf.writestr(
            "ppt/slideLayouts/slideLayout1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="titleAndBody">'
            '<p:cSld name="Title and Content"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld></p:sldLayout>',
        )
        zf.writestr(
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/></Relationships>',
        )

        for i, sl in enumerate(slides, 1):
            title = sax.escape(str(sl.get("claim_title") or sl.get("title") or f"Slide {i}"))
            bullets = [str(b) for b in (sl.get("bullets") or [])]
            refs = [str(r) for r in (sl.get("figure_table_refs") or [])]
            if refs:
                bullets.append(f"Evidence: {', '.join(refs)}")
            paras_xml = "".join(
                f'<a:p><a:r><a:rPr sz="1800"/><a:t>{sax.escape(b)}</a:t></a:r></a:p>'
                for b in (bullets or [""])
            )
            zf.writestr(
                f"ppt/slides/slide{i}.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="609600" y="365760"/><a:ext cx="10972800" cy="914400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr sz="2400" b="1"/><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="609600" y="1463040"/><a:ext cx="10972800" cy="4754880"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/>{paras_xml}</p:txBody></p:sp>'
                '</p:spTree></p:cSld></p:sld>',
            )
            zf.writestr(
                f"ppt/slides/_rels/slide{i}.xml.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
                f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{i}.xml"/></Relationships>',
            )
            notes = sax.escape(str(sl.get("speaker_notes") or ""))
            zf.writestr(
                f"ppt/notesSlides/notesSlide{i}.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{notes}</a:t></a:r></a:p></p:txBody></p:sp>'
                '</p:spTree></p:cSld></p:notes>',
            )
    return "stdlib_ooxml"


def _build_pptx(slides: List[Dict[str, Any]], out_pptx: Path, template_path: Optional[Path]) -> str:
    if importlib.util.find_spec("pptx") is not None:
        try:
            from pptx import Presentation  # type: ignore
            prs = Presentation(str(template_path)) if (template_path and template_path.is_file()) else Presentation()
            for sl in slides:
                lidx = int(sl.get("layout_index", 1 if len(prs.slide_layouts) > 1 else 0))
                lidx = min(lidx, len(prs.slide_layouts) - 1)
                slide = prs.slides.add_slide(prs.slide_layouts[lidx])
                if slide.shapes.title is not None:
                    slide.shapes.title.text = str(sl.get("claim_title") or sl.get("title") or "")
                body = next((ph for ph in slide.placeholders if ph.placeholder_format.idx != 0), None)
                if body is not None and body.has_text_frame:
                    tf = body.text_frame
                    tf.clear()
                    bullets = [str(b) for b in (sl.get("bullets") or [])]
                    for bi, b in enumerate(bullets):
                        p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                        p.text = b
                if sl.get("speaker_notes"):
                    slide.notes_slide.notes_text_frame.text = str(sl["speaker_notes"])
            out_pptx.parent.mkdir(parents=True, exist_ok=True)
            prs.save(str(out_pptx))
            return "python-pptx"
        except Exception:
            pass
    return _write_minimal_ooxml_pptx(slides, out_pptx)


def _try_render_pdf(pptx_path: Path, out_dir: Path) -> Dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {"rendered": False, "reason": "LibreOffice (soffice) not installed; logged honestly without fabricating previews."}
    proc = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)], capture_output=True, text=True, check=False)
    pdf_out = out_dir / f"{pptx_path.stem}.pdf"
    if proc.returncode == 0 and pdf_out.is_file() and pdf_out.stat().st_size > 0:
        return {"rendered": True, "pdf_path": str(pdf_out)}
    return {"rendered": False, "reason": f"soffice render failed rc={proc.returncode}"}


def verify_and_build(
    registry_path: Path,
    plan_path: Path,
    out_pptx: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    template_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    reg = json.loads(registry_path.read_text(encoding="utf-8"))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    slides = plan.get("slides") if isinstance(plan, dict) else (plan if isinstance(plan, list) else [])
    if not slides:
        errors.append("slide_plan.json contains 0 slides.")

    known_figs = {f["norm_id"]: f for f in (reg.get("figures_and_tables") or [])}
    valid_anchors = {b["anchor"] for b in (reg.get("blocks") or [])}

    for idx, sl in enumerate(slides, 1):
        title = str(sl.get("claim_title") or sl.get("title") or "").strip()
        bullets = [str(b).strip() for b in (sl.get("bullets") or []) if str(b).strip()]
        notes = str(sl.get("speaker_notes") or "").strip()
        refs = [str(r).strip() for r in (sl.get("figure_table_refs") or []) if str(r).strip()]
        anchors = [str(a).strip() for a in (sl.get("paper_anchors") or []) if str(a).strip()]

        if not title:
            errors.append(f"Slide #{idx} missing claim_title.")
        if not anchors:
            errors.append(f"Slide #{idx} missing paper_anchors provenance.")
        elif valid_anchors:
            bad_a = [a for a in anchors if a not in valid_anchors]
            if bad_a:
                warnings.append(f"Slide #{idx} anchor(s) {bad_a} not in block IDs; verify manual reference.")

        for r in refs:
            nr = _norm_ref(r)
            if known_figs and nr not in known_figs:
                errors.append(f"Slide #{idx} references unregistered/fabricated Figure/Table ID: '{r}' (registered: {[f['canonical_id'] for f in known_figs.values()]})")
            elif nr in known_figs and known_figs[nr].get("is_schematic_not_data") and re.search(r"results?|accuracy|yield|p\s*<|%", " ".join(bullets), re.I):
                warnings.append(f"Slide #{idx} cites schematic '{r}' alongside quantitative result bullets; ensure schematic is not framed as empirical data.")

        if len(bullets) > 6:
            warnings.append(f"Slide #{idx} has {len(bullets)} bullets (>6); risk of textbox overflow or tiny font.")
        for b in bullets:
            if len(b) > 140:
                warnings.append(f"Slide #{idx} bullet exceeds 140 chars; trim to concise phrase to prevent overflow.")

        if not notes:
            errors.append(f"Slide #{idx} missing speaker_notes.")
        elif bullets and notes.lower() == " ".join(bullets).lower():
            errors.append(f"Slide #{idx} speaker_notes verbatim duplicates slide bullets.")

    backend = _build_pptx(slides, out_pptx, template_path)
    if not out_pptx.is_file() or out_pptx.stat().st_size == 0:
        errors.append(f"Failed to generate valid editable .pptx at {out_pptx}")
    render_info = _try_render_pdf(out_pptx, out_pptx.parent)

    case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
    ckeys = _extract_contract_keys(case_data)
    if result_path:
        if not result_path.is_file():
            errors.append(f"result.json not found at {result_path}")
        else:
            res = json.loads(result_path.read_text(encoding="utf-8"))
            exp_cid = reg.get("case_id") or case_data.get("case_id") or case_data.get("id")
            if not res.get("case_id"):
                errors.append("result.json missing 'case_id'")
            elif exp_cid and str(res["case_id"]) != str(exp_cid):
                errors.append(f"case_id mismatch: '{res['case_id']}' != '{exp_cid}'")
            missing_ck = sorted(k for k in ckeys if k not in res)
            if missing_ck:
                errors.append(f"result.json missing output_contract fields: {missing_ck}")
            for req in ("status", "sources", "uncertainty"):
                if req not in res:
                    errors.append(f"result.json missing required Harbor field '{req}'")

    return {
        "passed": len(errors) == 0,
        "pptx_path": str(out_pptx),
        "pptx_backend": backend,
        "slide_count": len(slides),
        "render_preview": render_info,
        "checked_contract_keys": sorted(ckeys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & verify editable academic PPTX against paper registry.")
    parser.add_argument("--registry", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--out-pptx", required=True)
    parser.add_argument("--template", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-report", default=None)
    args = parser.parse_args()

    rep = verify_and_build(
        Path(args.registry),
        Path(args.plan),
        Path(args.out_pptx),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.template) if args.template else None,
    )
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out_report:
        Path(args.out_report).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
