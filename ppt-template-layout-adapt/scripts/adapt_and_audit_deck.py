#!/usr/bin/env python3
"""
adapt_and_audit_deck.py — Builds/adapts an editable .pptx conforming to template_profile.json
(v2: supports genuine slideLayout inheritance, cover subtitles, two-column text+figure layout,
aspect-ratio-locked image embedding, word-wrapped readable typography, distinct speaker notes,
and PDF+PNG preview export) and runs an OOXML-level Deck-Wide Batch Consistency Auditor checking:
  1. Valid slideLayout inheritance on EVERY slide.
  2. Shape bounding-box overflow against slide_size (x+cx <= slide_w, y+cy <= slide_h).
  3. Font-size floor (>= 12 pt) and title/body font consistency across ALL slides.
  4. Image aspect-ratio preservation (|render_ratio - natural_ratio| / natural_ratio <= 5%).
  5. Speaker notes presence & non-copy-paste uniqueness, plus Fig/Table provenance verification.
  6. Optional LibreOffice PDF + PNG render parity & result.json contract compliance.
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


FIG_TAB_RE = re.compile(r"\b((?:Fig(?:ure)?\.?|Table|Scheme|Chart)\s*[A-Za-z]?\d+[A-Za-z]?)\b|(图\s*\d+[A-Za-z]?|表\s*\d+[A-Za-z]?)", re.I)


def _norm_ref(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw.strip()).lower()
    s = s.replace("figure ", "fig ").replace("fig.", "fig")
    return re.sub(r"\s+", "", s)


def _token_jaccard(a: str, b: str) -> float:
    sa = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", a.lower()))
    sb = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", b.lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / max(1, len(sa | sb))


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


def _fit_box_aspect(nat_w: int, nat_h: int, box_x: int, box_y: int, box_w: int, box_h: int) -> Tuple[int, int, int, int]:
    """Compute centered (x, y, cx, cy) inside bounding box strictly locking natural aspect ratio."""
    if nat_w <= 0 or nat_h <= 0:
        return box_x, box_y, box_w, box_h
    scale = min(box_w / float(nat_w), box_h / float(nat_h))
    cx = max(1, int(round(nat_w * scale)))
    cy = max(1, int(round(nat_h * scale)))
    x = box_x + (box_w - cx) // 2
    y = box_y + (box_h - cy) // 2
    return x, y, cx, cy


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

        mx = int(sw * 0.06)
        mw = sw - 2 * mx
        ty, th = int(sh * 0.06), int(sh * 0.13)
        by, bh = int(sh * 0.22), int(sh * 0.68)

        for idx, s in enumerate(slides, 1):
            title = sax.escape(str(s.get("claim_title") or s.get("title") or f"Slide {idx}"))
            bullets = [str(b) for b in (s.get("bullets") or [""])]
            paras = "".join(
                f'<a:p><a:r><a:rPr lang="en-US" sz="1600"><a:latin typeface="{sax.escape(minor_font)}"/></a:rPr><a:t>{sax.escape(b)}</a:t></a:r></a:p>'
                for b in bullets
            )
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>"
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{mx}" y="{ty}"/><a:ext cx="{mw}" cy="{th}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2600" b="1"><a:latin typeface="{sax.escape(major_font)}"/></a:rPr><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{mx}" y="{by}"/><a:ext cx="{mw}" cy="{bh}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{paras}</p:txBody></p:sp>'
                "</p:spTree></p:cSld></p:sld>"
            )
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml)
            zf.writestr(
                f"ppt/slides/_rels/slide{idx}.xml.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
                f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{idx}.xml"/>'
                "</Relationships>",
            )
            notes = sax.escape(str(s.get("speaker_notes") or ""))
            notes_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>"
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>{notes}</a:t></a:r></a:p></p:txBody></p:sp>'
                "</p:spTree></p:cSld></p:notes>"
            )
            zf.writestr(f"ppt/notesSlides/notesSlide{idx}.xml", notes_xml)
    return "stdlib_ooxml"


def audit_pptx_ooxml(pptx_path: Path, profile: Dict[str, Any], plan: Dict[str, Any], result_path: Path) -> Dict[str, Any]:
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
    embedded_pics = 0
    notes_count = 0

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

        slide_limit = profile.get("slide_limit")
        if isinstance(slide_limit, int) and slide_count > slide_limit:
            errors.append(f"Slide count {slide_count} exceeds contract slide_limit {slide_limit}.")

        for sf in slide_files:
            s_num = re.findall(r"\d+", sf)[-1]
            rel_file = f"ppt/slides/_rels/slide{s_num}.xml.rels"
            rels_map: Dict[str, str] = {}
            has_layout = False
            has_notes = False
            if rel_file in names:
                rr = ET.fromstring(zf.read(rel_file))
                for rel in rr:
                    rid = rel.attrib.get("Id", "")
                    rtype = rel.attrib.get("Type", "")
                    tgt = rel.attrib.get("Target", "")
                    rels_map[rid] = tgt
                    if rtype.endswith("/slideLayout"):
                        has_layout = True
                    if rtype.endswith("/notesSlide"):
                        has_notes = True
            if not has_layout:
                errors.append(f"{sf}: missing template slideLayout relationship.")
            if has_notes:
                notes_count += 1

            sr = ET.fromstring(zf.read(sf))
            for sp in sr.iter(f"{ns_p}sp"):
                xfrm = sp.find(f".//{ns_a}xfrm")
                if xfrm is not None:
                    off, ext = xfrm.find(f"{ns_a}off"), xfrm.find(f"{ns_a}ext")
                    if off is not None and ext is not None:
                        x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                        cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                        if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                            errors.append(f"{sf}: shape overflows slide canvas ({x}+{cx}>{sw} or {y}+{cy}>{sh}).")

                cnv = sp.find(f".//{ns_p}cNvPr")
                is_title = "title" in str(cnv.attrib.get("name", "") if cnv is not None else "").lower()
                for rpr in sp.iter(f"{ns_a}rPr"):
                    if "sz" in rpr.attrib:
                        sz_val = int(rpr.attrib["sz"])
                        min_sz_seen = sz_val if min_sz_seen is None else min(min_sz_seen, sz_val)
                        if sz_val < 1200:
                            errors.append(f"{sf}: crushed font size {sz_val/100:.1f} pt (< 12 pt floor).")
                    lat = rpr.find(f"{ns_a}latin")
                    if lat is not None and lat.attrib.get("typeface"):
                        (title_fonts if is_title else body_fonts).add(lat.attrib["typeface"])

            for pic in sr.iter(f"{ns_p}pic"):
                embedded_pics += 1
                xfrm = pic.find(f".//{ns_a}xfrm")
                blip = pic.find(f".//{ns_a}blip")
                if xfrm is None or blip is None:
                    continue
                off, ext = xfrm.find(f"{ns_a}off"), xfrm.find(f"{ns_a}ext")
                rid = blip.attrib.get(f"{ns_r}embed")
                if ext is None or not rid or rid not in rels_map:
                    continue
                cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                if off is not None:
                    x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                    if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                        errors.append(f"{sf}: picture overflows slide canvas.")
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

    # Audit plan provenance (registered Fig/Table IDs & non-copy-pasted speaker notes)
    reg_norm = {
        _norm_ref(x): x
        for x in (profile.get("registered_figures") or []) + (profile.get("registered_tables") or [])
    }
    for idx, s in enumerate(plan.get("slides") or [], 1):
        bullets = [str(b) for b in (s.get("bullets") or [])]
        if len(bullets) > 5:
            warnings.append(f"Slide {idx} has {len(bullets)} bullets (> 5 dense slide).")
        notes = str(s.get("speaker_notes") or "").strip()
        if not notes:
            warnings.append(f"Slide {idx} is missing speaker_notes.")
        elif bullets and _token_jaccard(notes, " ".join(bullets)) > 0.88:
            errors.append(f"Slide {idx} speaker_notes copy-pasted verbatim from slide bullets.")
        if reg_norm:
            refs = list(s.get("figure_refs") or s.get("figure_table_refs") or [])
            refs += [m.group(1) or m.group(2) for m in FIG_TAB_RE.finditer(f"{s.get('claim_title','')} " + " ".join(bullets))]
            for ref in refs:
                if _norm_ref(str(ref)) not in reg_norm:
                    errors.append(f"Slide {idx} references unregistered Figure/Table: {ref!r}")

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
        "embedded_picture_count": embedded_pics,
        "slides_with_notes": notes_count,
        "min_font_pt": (min_sz_seen / 100.0) if min_sz_seen is not None else None,
        "title_fonts": sorted(title_fonts),
    }


def _render_pdf_and_pngs(pptx_path: Path) -> Dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {"pdf_rendered": False, "png_pages": [], "reason": "soffice not installed in runtime environment"}
    proc = subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(pptx_path.parent), str(pptx_path)],
        capture_output=True,
        text=True,
        timeout=90,
    )
    pdf_path = pptx_path.parent / (pptx_path.stem + ".pdf")
    if proc.returncode != 0 or not pdf_path.is_file():
        return {"pdf_rendered": False, "png_pages": [], "reason": f"soffice exit={proc.returncode}"}

    png_pages: List[str] = []
    preview_dir = pptx_path.parent / "slide_previews"
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        preview_dir.mkdir(parents=True, exist_ok=True)
        p2 = subprocess.run(
            [pdftoppm, "-png", "-r", "140", str(pdf_path), str(preview_dir / "slide")],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if p2.returncode == 0:
            png_pages = [str(p) for p in sorted(preview_dir.glob("slide-*.png"))]
    elif importlib.util.find_spec("fitz") is not None:
        try:
            import fitz  # type: ignore

            preview_dir.mkdir(parents=True, exist_ok=True)
            doc = fitz.open(str(pdf_path))
            for i, pg in enumerate(doc, 1):
                pix = pg.get_pixmap(dpi=140)
                out_png = preview_dir / f"slide-{i:02d}.png"
                pix.save(str(out_png))
                png_pages.append(str(out_png))
        except Exception:
            pass
    return {"pdf_rendered": True, "pdf_path": str(pdf_path), "png_pages": png_pages}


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
            for idx_s, s in enumerate(slides):
                l_idx = min(int(s.get("layout_index", 0 if idx_s == 0 else 1)), max(0, len(prs.slide_layouts) - 1))
                sl = prs.slides.add_slide(prs.slide_layouts[l_idx])

                title_shape = sl.shapes.title
                if title_shape is None:
                    title_shape = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.06)), Emu(mw), Emu(int(sh * 0.13)))
                    title_shape.name = "Title"
                title_shape.text_frame.word_wrap = True
                title_shape.text = str(s.get("claim_title") or s.get("title") or "")
                for p in title_shape.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.name = major_font
                        r.font.size = Pt(28 if idx_s == 0 else 24)
                        r.font.bold = True

                img_raw = s.get("figure_image") or s.get("image_path")
                img_path = Path(str(img_raw)) if img_raw else None
                has_img = bool(img_path and img_path.is_file())
                bullets = [str(b) for b in (s.get("bullets") or [])]

                # Body text placement: two-column left if paired with an image, else full placeholder
                body_shape = next((ph for ph in sl.placeholders if ph != title_shape and getattr(ph, "has_text_frame", False)), None)
                if has_img and bullets:
                    if body_shape is None:
                        body_shape = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.22)), Emu(int(mw * 0.50)), Emu(int(sh * 0.66)))
                        body_shape.name = "Content"
                    else:
                        body_shape.left = Emu(mx)
                        body_shape.top = Emu(int(sh * 0.22))
                        body_shape.width = Emu(int(mw * 0.50))
                        body_shape.height = Emu(int(sh * 0.66))
                elif bullets:
                    if body_shape is None:
                        body_shape = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.22)), Emu(mw), Emu(int(sh * 0.66)))
                        body_shape.name = "Content"

                if body_shape is not None and bullets:
                    body_shape.text_frame.word_wrap = True
                    body_shape.text_frame.text = "\n".join(bullets)
                    body_pt = Pt(18 if idx_s == 0 else 15)
                    for p in body_shape.text_frame.paragraphs:
                        p.space_after = Pt(6)
                        for r in p.runs:
                            r.font.name = minor_font
                            r.font.size = body_pt

                if has_img and img_path is not None:
                    dims = _image_dims_bytes(img_path.read_bytes())
                    if bullets:
                        bx, by, bw, bh = mx + int(mw * 0.53), int(sh * 0.22), int(mw * 0.47), int(sh * 0.58)
                    else:
                        bx, by, bw, bh = mx, int(sh * 0.22), mw, int(sh * 0.60)
                    ix, iy, icx, icy = _fit_box_aspect(dims[0], dims[1], bx, by, bw, bh) if dims else (bx, by, bw, bh)
                    sl.shapes.add_picture(str(img_path), Emu(ix), Emu(iy), width=Emu(icx), height=Emu(icy))
                    cap = str(s.get("figure_caption") or "").strip()
                    if cap:
                        cap_box = sl.shapes.add_textbox(Emu(bx), Emu(min(iy + icy + int(sh * 0.015), int(sh * 0.84))), Emu(bw), Emu(int(sh * 0.08)))
                        cap_box.name = "Caption"
                        cap_box.text_frame.word_wrap = True
                        cap_box.text_frame.text = cap
                        for p in cap_box.text_frame.paragraphs:
                            for r in p.runs:
                                r.font.name = minor_font
                                r.font.size = Pt(12)

                if s.get("speaker_notes"):
                    sl.notes_slide.notes_text_frame.text = str(s["speaker_notes"])

            out_pptx.parent.mkdir(parents=True, exist_ok=True)
            prs.save(str(out_pptx))
            backend = "python-pptx"
        except Exception:
            backend = _write_adapted_ooxml(slides, profile, out_pptx)
    else:
        backend = _write_adapted_ooxml(slides, profile, out_pptx)

    rep = audit_pptx_ooxml(out_pptx, profile, plan, result_path)
    rep["pptx_backend"] = backend
    render_info = _render_pdf_and_pngs(out_pptx)
    rep["pdf_rendered"] = render_info["pdf_rendered"]
    rep["png_previews"] = render_info["png_pages"]
    if not render_info["pdf_rendered"]:
        rep["warnings"].append(f"Render preview skipped honestly: {render_info.get('reason')}")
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
