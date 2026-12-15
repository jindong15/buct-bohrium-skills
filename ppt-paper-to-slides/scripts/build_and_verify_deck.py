#!/usr/bin/env python3
"""
build_and_verify_deck.py (v2) — Builds an editable academic .pptx deck from
slide_plan.json + paper_registry.json:
  - Preserves template masters/layouts & theme fonts when python-pptx is installed
  - Supports aspect-ratio-locked figure embedding (<= 5% distortion), two-column
    text+figure layout, word_wrap, font floor (>= 12 pt), captions & distinct speaker notes
  - Verifies Figure/Table IDs against paper_registry.json & speaker-note Jaccard <= 0.88
  - Audits OOXML canvas overflow, crushed fonts (< 12 pt), and image distortion (> 5%)
  - Renders real LibreOffice PDF + PNG previews (pdftoppm / pymupdf) when available
  - Validates Harbor case_id & output_contract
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
    if nat_w <= 0 or nat_h <= 0:
        return box_x, box_y, box_w, box_h
    scale = min(box_w / float(nat_w), box_h / float(nat_h))
    cx = max(1, int(round(nat_w * scale)))
    cy = max(1, int(round(nat_h * scale)))
    return box_x + (box_w - cx) // 2, box_y + (box_h - cy) // 2, cx, cy


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "mandatory_fields", "required"):
            if isinstance(oc.get(k), list):
                for x in oc[k]:
                    keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
    elif isinstance(oc, list):
        for it in oc:
            keys.add(it["name"] if isinstance(it, dict) and "name" in it else str(it))
    return keys


def _write_minimal_ooxml_pptx(slides: List[Dict[str, Any]], out_pptx: Path) -> str:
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
            f"{slide_overrides}</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            "</Relationships>",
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
            f"{pres_rels}</Relationships>",
        )
        zf.writestr(
            "ppt/theme/theme1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="AcademicTheme">'
            '<a:themeElements><a:fontScheme name="Standard"><a:majorFont><a:latin typeface="Arial"/></a:majorFont><a:minorFont><a:latin typeface="Arial"/></a:minorFont></a:fontScheme></a:themeElements></a:theme>',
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
            paras_xml = "".join(f'<a:p><a:r><a:rPr sz="1600"/><a:t>{sax.escape(b)}</a:t></a:r></a:p>' for b in (bullets or [""]))
            zf.writestr(
                f"ppt/slides/slide{i}.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="609600" y="365760"/><a:ext cx="10972800" cy="822960"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr sz="2400" b="1"/><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="609600" y="1371600"/><a:ext cx="10972800" cy="4800600"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{paras_xml}</p:txBody></p:sp>'
                "</p:spTree></p:cSld></p:sld>",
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
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr sz="1200"/><a:t>{notes}</a:t></a:r></a:p></p:txBody></p:sp>'
                "</p:spTree></p:cSld></p:notes>",
            )
    return "stdlib_ooxml"


def _build_pptx(slides: List[Dict[str, Any]], out_pptx: Path, template_path: Optional[Path], theme_fonts: Dict[str, str]) -> str:
    if importlib.util.find_spec("pptx") is not None:
        try:
            from pptx import Presentation  # type: ignore
            from pptx.util import Emu, Pt  # type: ignore

            prs = Presentation(str(template_path)) if (template_path and template_path.is_file()) else Presentation()
            if template_path and template_path.is_file():
                while len(prs.slides) > 0:
                    r_id = prs.slides._sldIdLst[0].rId
                    prs.part.drop_rel(r_id)
                    del prs.slides._sldIdLst[0]
            sw, sh = int(prs.slide_width), int(prs.slide_height)
            mx, mw = int(sw * 0.06), int(sw * 0.88)
            maj_f = theme_fonts.get("major_latin") or "Arial"
            min_f = theme_fonts.get("minor_latin") or "Arial"

            for idx, sl in enumerate(slides):
                lidx = int(sl.get("layout_index", 0 if idx == 0 else (1 if len(prs.slide_layouts) > 1 else 0)))
                slide = prs.slides.add_slide(prs.slide_layouts[min(lidx, len(prs.slide_layouts) - 1)])
                title_shape = slide.shapes.title
                if title_shape is None:
                    title_shape = slide.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.06)), Emu(mw), Emu(int(sh * 0.13)))
                title_shape.text_frame.word_wrap = True
                title_shape.text = str(sl.get("claim_title") or sl.get("title") or "")
                for p in title_shape.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.name = maj_f
                        r.font.size = Pt(28 if idx == 0 else 24)
                        r.font.bold = True

                img_raw = sl.get("figure_image") or sl.get("image_path")
                img_path = Path(str(img_raw)) if img_raw else None
                has_img = bool(img_path and img_path.is_file())
                bullets = [str(b) for b in (sl.get("bullets") or [])]

                body = next((ph for ph in slide.placeholders if ph != title_shape and getattr(ph, "has_text_frame", False)), None)
                if has_img and bullets:
                    if body is None:
                        body = slide.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.22)), Emu(int(mw * 0.50)), Emu(int(sh * 0.66)))
                    else:
                        body.left, body.top = Emu(mx), Emu(int(sh * 0.22))
                        body.width, body.height = Emu(int(mw * 0.50)), Emu(int(sh * 0.66))
                elif bullets and body is None:
                    body = slide.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.22)), Emu(mw), Emu(int(sh * 0.66)))

                if body is not None and bullets:
                    tf = body.text_frame
                    tf.clear()
                    tf.word_wrap = True
                    for bi, b in enumerate(bullets):
                        p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                        p.text = b
                        p.space_after = Pt(6)
                        for r in p.runs:
                            r.font.name = min_f
                            r.font.size = Pt(18 if idx == 0 else 15)

                if has_img and img_path is not None:
                    dims = _image_dims_bytes(img_path.read_bytes())
                    bx, by, bw, bh = (mx + int(mw * 0.53), int(sh * 0.22), int(mw * 0.47), int(sh * 0.58)) if bullets else (mx, int(sh * 0.22), mw, int(sh * 0.60))
                    ix, iy, icx, icy = _fit_box_aspect(dims[0], dims[1], bx, by, bw, bh) if dims else (bx, by, bw, bh)
                    slide.shapes.add_picture(str(img_path), Emu(ix), Emu(iy), width=Emu(icx), height=Emu(icy))
                    cap = str(sl.get("figure_caption") or "").strip()
                    if cap:
                        cb = slide.shapes.add_textbox(Emu(bx), Emu(min(iy + icy + int(sh * 0.015), int(sh * 0.84))), Emu(bw), Emu(int(sh * 0.08)))
                        cb.text_frame.word_wrap = True
                        cb.text_frame.text = cap
                        for p in cb.text_frame.paragraphs:
                            for r in p.runs:
                                r.font.name = min_f
                                r.font.size = Pt(12)

                if sl.get("speaker_notes"):
                    slide.notes_slide.notes_text_frame.text = str(sl["speaker_notes"])

            out_pptx.parent.mkdir(parents=True, exist_ok=True)
            prs.save(str(out_pptx))
            return "python-pptx_v2"
        except Exception:
            pass
    return _write_minimal_ooxml_pptx(slides, out_pptx)


def _audit_ooxml_geometry(pptx_path: Path) -> Tuple[List[str], int]:
    errs: List[str] = []
    pic_count = 0
    ns_a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    ns_p = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    ns_r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = set(zf.namelist())
        pr = ET.fromstring(zf.read("ppt/presentation.xml"))
        ssz = pr.find(f"{ns_p}sldSz")
        sw = int(ssz.attrib.get("cx", 12192000)) if ssz is not None else 12192000
        sh = int(ssz.attrib.get("cy", 6858000)) if ssz is not None else 6858000
        for sf in sorted(n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)):
            s_num = re.findall(r"\d+", sf)[-1]
            rel_file = f"ppt/slides/_rels/slide{s_num}.xml.rels"
            rels_map: Dict[str, str] = {}
            if rel_file in names:
                for rel in ET.fromstring(zf.read(rel_file)):
                    rels_map[rel.attrib.get("Id", "")] = rel.attrib.get("Target", "")
            sr = ET.fromstring(zf.read(sf))
            for sp in sr.iter(f"{ns_p}sp"):
                xfrm = sp.find(f".//{ns_a}xfrm")
                if xfrm is not None:
                    off, ext = xfrm.find(f"{ns_a}off"), xfrm.find(f"{ns_a}ext")
                    if off is not None and ext is not None:
                        x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                        cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                        if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                            errs.append(f"{sf}: shape overflows slide canvas.")
                for rpr in sp.iter(f"{ns_a}rPr"):
                    if "sz" in rpr.attrib and int(rpr.attrib["sz"]) < 1200:
                        errs.append(f"{sf}: crushed font size {int(rpr.attrib['sz'])/100:.1f} pt (< 12 pt).")
            for pic in sr.iter(f"{ns_p}pic"):
                pic_count += 1
                xfrm, blip = pic.find(f".//{ns_a}xfrm"), pic.find(f".//{ns_a}blip")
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
                        dist = abs((cx / cy) - (dims[0] / dims[1])) / (dims[0] / dims[1])
                        if dist > 0.05:
                            errs.append(f"{sf}: image {media_rel} aspect distorted by {dist*100:.1f}%.")
    return errs, pic_count


def _try_render_preview(pptx_path: Path, out_dir: Path) -> Dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {"rendered": False, "png_pages": [], "reason": "LibreOffice (soffice) not installed; logged honestly without fabricating previews."}
    proc = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)], capture_output=True, text=True, check=False)
    pdf_out = out_dir / f"{pptx_path.stem}.pdf"
    if proc.returncode != 0 or not pdf_out.is_file() or pdf_out.stat().st_size == 0:
        return {"rendered": False, "png_pages": [], "reason": f"soffice render failed rc={proc.returncode}"}
    png_pages: List[str] = []
    pdir = out_dir / "slide_previews"
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        pdir.mkdir(parents=True, exist_ok=True)
        p2 = subprocess.run([pdftoppm, "-png", "-r", "140", str(pdf_out), str(pdir / "slide")], capture_output=True, text=True, check=False)
        if p2.returncode == 0:
            png_pages = [str(p) for p in sorted(pdir.glob("slide-*.png"))]
    elif importlib.util.find_spec("fitz") is not None:
        import fitz  # type: ignore
        pdir.mkdir(parents=True, exist_ok=True)
        doc = fitz.open(str(pdf_out))
        for i, pg in enumerate(doc, 1):
            out_png = pdir / f"slide-{i:02d}.png"
            pg.get_pixmap(dpi=140).save(str(out_png))
            png_pages.append(str(out_png))
        doc.close()
    return {"rendered": True, "pdf_path": str(pdf_out), "png_pages": png_pages}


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
    tpl_list = reg.get("templates") or []
    tpl_path = template_path or (Path(tpl_list[0]["path"]) if tpl_list and Path(tpl_list[0]["path"]).is_file() else None)
    theme_fonts = (tpl_list[0].get("theme_fonts") or {}) if tpl_list else {"major_latin": "Arial", "minor_latin": "Arial"}

    for idx, sl in enumerate(slides, 1):
        title = str(sl.get("claim_title") or sl.get("title") or "").strip()
        bullets = [str(b).strip() for b in (sl.get("bullets") or []) if str(b).strip()]
        notes = str(sl.get("speaker_notes") or "").strip()
        declared_refs = [str(r).strip() for r in (sl.get("figure_table_refs") or []) if str(r).strip()]
        inline_refs = [m.group(1) or m.group(2) for m in FIG_TAB_RE.finditer(f"{title} " + " ".join(bullets))]
        anchors = [str(a).strip() for a in (sl.get("paper_anchors") or []) if str(a).strip()]

        if not title:
            errors.append(f"Slide #{idx} missing claim_title.")
        if not anchors:
            errors.append(f"Slide #{idx} missing paper_anchors provenance.")
        elif valid_anchors:
            bad_a = [a for a in anchors if a not in valid_anchors]
            if bad_a:
                warnings.append(f"Slide #{idx} anchor(s) {bad_a} not in block IDs; verify manual reference.")

        for r in declared_refs + inline_refs:
            nr = _norm_ref(r)
            if known_figs and nr not in known_figs:
                errors.append(f"Slide #{idx} references unregistered/fabricated Figure/Table ID: '{r}'")
            elif nr in known_figs and known_figs[nr].get("is_schematic_not_data") and re.search(r"results?|accuracy|yield|p\s*<|%", " ".join(bullets), re.I):
                warnings.append(f"Slide #{idx} cites schematic '{r}' alongside quantitative result bullets; do not frame schematic as empirical data.")

        if len(bullets) > 5:
            warnings.append(f"Slide #{idx} has {len(bullets)} bullets (>5); risk of textbox overflow.")
        for b in bullets:
            if len(b) > 140:
                warnings.append(f"Slide #{idx} bullet exceeds 140 chars; trim to concise phrase.")

        if not notes:
            errors.append(f"Slide #{idx} missing speaker_notes.")
        elif bullets and _token_jaccard(notes, " ".join(bullets)) > 0.88:
            errors.append(f"Slide #{idx} speaker_notes copy-pastes slide bullets (Jaccard > 0.88).")

    backend = _build_pptx(slides, out_pptx, tpl_path, theme_fonts)
    if not out_pptx.is_file() or out_pptx.stat().st_size == 0:
        errors.append(f"Failed to generate valid editable .pptx at {out_pptx}")
        pic_count = 0
    else:
        ooxml_errs, pic_count = _audit_ooxml_geometry(out_pptx)
        errors.extend(ooxml_errs)

    render_info = _try_render_preview(out_pptx, out_pptx.parent)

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
        "embedded_picture_count": pic_count,
        "render_preview": render_info,
        "checked_contract_keys": sorted(ckeys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & verify editable academic PPTX (v2) with OOXML geometry audit.")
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
