#!/usr/bin/env python3
"""
adapt_and_audit_deck.py — Builds/adapts an editable .pptx conforming to template_profile.json
and runs an OOXML-level Deck-Wide Batch Consistency Auditor checking:
  1. Valid slideLayout inheritance on EVERY slide.
  2. Shape bounding-box overflow against slide_size (x+cx <= slide_w, y+cy <= slide_h).
  3. Font-size floor (>= 12 pt) and title/body font consistency across ALL slides.
  4. Image aspect-ratio preservation (|render_ratio - natural_ratio| / natural_ratio <= 5%).
  5. Optional LibreOffice PDF/PNG render parity & result.json contract compliance.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import xml.sax.saxutils as sax
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


def _image_dims_bytes(data: bytes) -> Optional[Tuple[int, int]]:
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        idx = 2
        while idx + 9 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            m = data[idx + 1]
            if m in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                return (w, h)
            if m in (0xD8, 0xD9) or (0xD0 <= m <= 0xD7):
                idx += 2
                continue
            seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
            if seg_len < 2:
                break
            idx += 2 + seg_len
    return None


def _write_adapted_ooxml(slides: List[Dict[str, Any]], profile: Dict[str, Any], out_pptx: Path) -> str:
    tmpl = profile.get("template") or {}
    sz = tmpl.get("slide_size") or {"width_emu": 12192000, "height_emu": 6858000}
    sw, sh = int(sz["width_emu"]), int(sz["height_emu"])
    major_font = (tmpl.get("theme_fonts") or {}).get("major_latin") or "Arial"
    minor_font = (tmpl.get("theme_fonts") or {}).get("minor_latin") or "Arial"
    n = max(1, len(slides))

    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_pptx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        slide_ov = "".join(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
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
            f"{slide_ov}</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            "</Relationships>",
        )
        sld_ids = "".join(f'<p:sldId id="{256+i}" r:id="rId{i+1}"/>' for i in range(1, n + 1))
        zf.writestr(
            "ppt/presentation.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldIdLst>{sld_ids}</p:sldIdLst>'
            f'<p:sldSz cx="{sw}" cy="{sh}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        )
        pres_rels = "".join(
            f'<Relationship Id="rId{i+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
            for i in range(1, n + 1)
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
            f"{pres_rels}</Relationships>",
        )
        zf.writestr(
            "ppt/slideMasters/slideMaster1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
            '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        )
        zf.writestr(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "ppt/slideLayouts/slideLayout1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="obj">'
            '<p:cSld name="Adapted Content"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld></p:sldLayout>',
        )
        zf.writestr(
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "ppt/theme/theme1.xml",
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Adapted">'
            f'<a:themeElements><a:fontScheme name="Adapted"><a:majorFont><a:latin typeface="{sax.escape(major_font)}"/></a:majorFont>'
            f'<a:minorFont><a:latin typeface="{sax.escape(minor_font)}"/></a:minorFont></a:fontScheme></a:themeElements></a:theme>',
        )

        # Safe uniform bounds inside slide canvas (6% margins)
        mx = int(sw * 0.06)
        mw = sw - 2 * mx
        ty, th = int(sh * 0.06), int(sh * 0.13)
        by, bh = int(sh * 0.22), int(sh * 0.68)

        for idx, s in enumerate(slides, 1):
            title = sax.escape(str(s.get("claim_title") or s.get("title") or f"Slide {idx}"))
            bullets = [str(b) for b in (s.get("bullets") or [""])]
            paras = "".join(
                f'<a:p><a:r><a:rPr lang="en-US" sz="1800"><a:latin typeface="{sax.escape(minor_font)}"/></a:rPr><a:t>{sax.escape(b)}</a:t></a:r></a:p>'
                for b in bullets
            )
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>"
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{mx}" y="{ty}"/><a:ext cx="{mw}" cy="{th}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2800" b="1"><a:latin typeface="{sax.escape(major_font)}"/></a:rPr><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{mx}" y="{by}"/><a:ext cx="{mw}" cy="{bh}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f"<p:txBody><a:bodyPr/><a:lstStyle/>{paras}</p:txBody></p:sp>"
                "</p:spTree></p:cSld></p:sld>"
            )
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml)
            zf.writestr(
                f"ppt/slides/_rels/slide{idx}.xml.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
                "</Relationships>",
            )
    return "stdlib_ooxml"


def audit_pptx_ooxml(pptx_path: Path, profile: Dict[str, Any], result_path: Path) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    ns_a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    ns_p = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    ns_r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

    if not pptx_path.is_file() or pptx_path.stat().st_size == 0:
        return {"passed": False, "error_count": 1, "errors": [f"Missing or empty pptx: {pptx_path}"], "warnings": []}

    title_fonts: Set[str] = set()
    body_fonts: Set[str] = set()
    min_sz_seen: Optional[int] = None
    slide_count = 0

    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = set(zf.namelist())
        if "ppt/presentation.xml" not in names:
            errors.append("Invalid PPTX archive: missing ppt/presentation.xml")
            return {"passed": False, "error_count": len(errors), "errors": errors, "warnings": warnings}

        pr = ET.fromstring(zf.read("ppt/presentation.xml"))
        ssz = pr.find(f"{ns_p}sldSz")
        sw = int(ssz.attrib.get("cx", 12192000)) if ssz is not None else 12192000
        sh = int(ssz.attrib.get("cy", 6858000)) if ssz is not None else 6858000

        slide_files = sorted(
            (n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        slide_count = len(slide_files)
        if slide_count == 0:
            errors.append("PPTX contains zero slides.")

        for sf in slide_files:
            s_num = re.findall(r"\d+", sf)[-1]
            rel_file = f"ppt/slides/_rels/slide{s_num}.xml.rels"
            rels_map: Dict[str, str] = {}
            has_layout = False
            if rel_file in names:
                rr = ET.fromstring(zf.read(rel_file))
                for rel in rr:
                    rid = rel.attrib.get("Id", "")
                    rtype = rel.attrib.get("Type", "")
                    tgt = rel.attrib.get("Target", "")
                    rels_map[rid] = tgt
                    if rtype.endswith("/slideLayout"):
                        has_layout = True
            if not has_layout:
                errors.append(f"{sf}: missing template slideLayout relationship.")

            sr = ET.fromstring(zf.read(sf))
            # Check shapes for canvas overflow and crushed fonts
            for sp in sr.iter(f"{ns_p}sp"):
                xfrm = sp.find(f".//{ns_a}xfrm")
                if xfrm is not None:
                    off, ext = xfrm.find(f"{ns_a}off"), xfrm.find(f"{ns_a}ext")
                    if off is not None and ext is not None:
                        x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                        cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                        if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                            errors.append(f"{sf}: shape overflows slide canvas ({x}+{cx}>{sw} or {y}+{cy}>{sh}).")

                is_title = "title" in str((sp.find(f".//{ns_p}cNvPr").attrib.get("name", "")) if sp.find(f".//{ns_p}cNvPr") is not None else "").lower()
                for rpr in sp.iter(f"{ns_a}rPr"):
                    if "sz" in rpr.attrib:
                        sz_val = int(rpr.attrib["sz"])
                        min_sz_seen = sz_val if min_sz_seen is None else min(min_sz_seen, sz_val)
                        if sz_val < 1200:
                            errors.append(f"{sf}: crushed font size {sz_val/100:.1f} pt (< 12 pt floor).")
                    lat = rpr.find(f"{ns_a}latin")
                    if lat is not None and lat.attrib.get("typeface"):
                        (title_fonts if is_title else body_fonts).add(lat.attrib["typeface"])

            # Check embedded pictures for aspect ratio distortion (> 5%)
            for pic in sr.iter(f"{ns_p}pic"):
                xfrm = pic.find(f".//{ns_a}xfrm")
                blip = pic.find(f".//{ns_a}blip")
                if xfrm is None or blip is None:
                    continue
                ext = xfrm.find(f"{ns_a}ext")
                rid = blip.attrib.get(f"{ns_r}embed")
                if ext is None or not rid or rid not in rels_map:
                    continue
                cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                media_rel = rels_map[rid].replace("../", "ppt/")
                if media_rel in names and cx > 0 and cy > 0:
                    dims = _image_dims_bytes(zf.read(media_rel))
                    if dims and dims[1] > 0:
                        nat_ratio = dims[0] / dims[1]
                        ren_ratio = cx / cy
                        dist = abs(ren_ratio - nat_ratio) / nat_ratio
                        if dist > 0.05:
                            errors.append(
                                f"{sf}: image {media_rel} aspect ratio distorted by {dist*100:.1f}% "
                                f"(natural={nat_ratio:.2f}, rendered={ren_ratio:.2f})."
                            )

    if len(title_fonts) > 1:
        errors.append(f"Inconsistent title font families across slides: {sorted(title_fonts)}")
    if len(body_fonts) > 1:
        warnings.append(f"Multiple body font families across slides: {sorted(body_fonts)}")

    # Validate result.json
    if not result_path.is_file():
        errors.append(f"Missing result.json at {result_path}")
    else:
        try:
            res = json.loads(result_path.read_text(encoding="utf-8", errors="replace"))
            exp_cid = str(profile.get("case_id") or "").strip()
            if exp_cid and str(res.get("case_id") or "").strip() != exp_cid:
                errors.append(f"case_id mismatch: expected {exp_cid!r}, got {res.get('case_id')!r}")
            inner = res.get("result") if isinstance(res.get("result"), dict) else {}
            for ck in profile.get("contract_keys") or []:
                if ck not in res and ck not in inner:
                    errors.append(f"Missing output_contract field in result.json: {ck}")
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid result.json: {exc}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "slide_count": slide_count,
        "min_font_pt": (min_sz_seen / 100.0) if min_sz_seen is not None else None,
        "title_fonts": sorted(title_fonts),
    }


def adapt_and_audit(profile: Dict[str, Any], plan: Dict[str, Any], out_pptx: Path, result_path: Path) -> Dict[str, Any]:
    slides = plan.get("slides") or []
    tmpl_path = (profile.get("template") or {}).get("path")
    backend = "stdlib_ooxml"
    if importlib.util.find_spec("pptx") is not None and tmpl_path and Path(tmpl_path).is_file():
        try:
            from pptx import Presentation  # type: ignore
            from pptx.util import Emu, Pt  # type: ignore

            prs = Presentation(tmpl_path)
            sw, sh = int(prs.slide_width), int(prs.slide_height)
            major_font = ((profile.get("template") or {}).get("theme_fonts") or {}).get("major_latin") or "Arial"
            minor_font = ((profile.get("template") or {}).get("theme_fonts") or {}).get("minor_latin") or "Arial"
            while len(prs.slides) > 0:
                rid = prs.slides._sldIdLst[0].rId
                prs.part.drop_rel(rid)
                del prs.slides._sldIdLst[0]
            mx, mw = int(sw * 0.06), int(sw * 0.88)
            for s in slides:
                l_idx = min(int(s.get("layout_index", 1)), max(0, len(prs.slide_layouts) - 1))
                sl = prs.slides.add_slide(prs.slide_layouts[l_idx])
                title_shape = sl.shapes.title
                if title_shape is None:
                    title_shape = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.06)), Emu(mw), Emu(int(sh * 0.13)))
                    title_shape.name = "Title"
                title_shape.text = str(s.get("claim_title") or "")
                for p in title_shape.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.name = major_font
                        r.font.size = Pt(26)

                body_shape = next((ph for ph in sl.placeholders if ph != title_shape and getattr(ph, "has_text_frame", False)), None)
                if body_shape is None:
                    body_shape = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.22)), Emu(mw), Emu(int(sh * 0.68)))
                    body_shape.name = "Content"
                body_shape.text_frame.text = "\n".join(str(b) for b in (s.get("bullets") or []))
                for p in body_shape.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.name = minor_font
                        r.font.size = Pt(16)
            out_pptx.parent.mkdir(parents=True, exist_ok=True)
            prs.save(str(out_pptx))
            backend = "python-pptx"
        except Exception:
            backend = _write_adapted_ooxml(slides, profile, out_pptx)
    else:
        backend = _write_adapted_ooxml(slides, profile, out_pptx)

    rep = audit_pptx_ooxml(out_pptx, profile, result_path)
    rep["pptx_backend"] = backend
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        proc = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_pptx.parent), str(out_pptx)], capture_output=True, text=True, timeout=90)
        rep["pdf_rendered"] = proc.returncode == 0
    else:
        rep["pdf_rendered"] = False
        rep["warnings"].append("soffice not available for PPTX->PDF render parity check")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Adapt deck to template and run OOXML batch audit.")
    parser.add_argument("--profile", default="/app/work/ppt/template_profile.json")
    parser.add_argument("--plan", default="/app/work/ppt/adapt_plan.json")
    parser.add_argument("--out-pptx", default="/app/output/adapted_presentation.pptx")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report-out", default="/app/work/ppt/layout_audit.json")
    args = parser.parse_args()

    profile = json.loads(Path(args.profile).read_text(encoding="utf-8", errors="replace"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8", errors="replace"))
    rep = adapt_and_audit(profile, plan, Path(args.out_pptx), Path(args.result))
    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
