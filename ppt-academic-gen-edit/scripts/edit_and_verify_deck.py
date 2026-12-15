#!/usr/bin/env python3
"""
edit_and_verify_deck.py — Builds or surgically edits an editable .pptx deck from
slide_plan.json + source_registry.json (v2):
  - Preserves template masters/layouts & untouched slides in surgical edit mode
  - Supports aspect-ratio-locked figure embedding (<= 5% distortion), two-column
    text+figure layout, word_wrap, theme font sizing, captions, and distinct speaker notes
  - Computes per-slide before/after slide_diff.json & rollback metadata
  - Audits OOXML canvas overflow, crushed fonts (< 12 pt), image distortion (> 5%),
    fabricated Fig/Table IDs, bullet density, speaker-note uniqueness & output_contract
  - Attempts real LibreOffice PDF + PNG preview rendering (pdftoppm/pymupdf)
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
from typing import Any, Dict, List, Optional, Tuple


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


def _write_ooxml_pptx(slides: List[Dict[str, Any]], out_pptx: Path) -> str:
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, len(slides))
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
            '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldIdLst>{sld_ids}</p:sldIdLst>'
            '<p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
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
            '<p:cSld name="Title and Content"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld></p:sldLayout>',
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
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Academic"><a:themeElements/></a:theme>',
        )

        for idx, s in enumerate(slides, 1):
            title = sax.escape(str(s.get("claim_title") or s.get("title") or f"Slide {idx}"))
            bullets = [str(b) for b in (s.get("bullets") or [])]
            paras = "".join(
                f'<a:p><a:r><a:rPr lang="en-US" sz="1600"/><a:t>{sax.escape(b)}</a:t></a:r></a:p>'
                for b in (bullets or [""])
            )
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>"
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="685800" y="365760"/><a:ext cx="10820400" cy="822960"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2600" b="1"/><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="685800" y="1371600"/><a:ext cx="10820400" cy="4800600"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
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


def _populate_slide_python_pptx(sl: Any, s: Dict[str, Any], sw: int, sh: int, major_font: str, minor_font: str, is_cover: bool) -> None:
    from pptx.util import Emu, Pt  # type: ignore

    mx, mw = int(sw * 0.06), int(sw * 0.88)
    title_shape = sl.shapes.title
    if title_shape is None:
        t_shapes = [sp for sp in sl.shapes if getattr(sp, "has_text_frame", False)]
        title_shape = t_shapes[0] if t_shapes else sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.06)), Emu(mw), Emu(int(sh * 0.13)))
    title_shape.text_frame.word_wrap = True
    title_shape.text = str(s.get("claim_title") or s.get("title") or "")
    for p in title_shape.text_frame.paragraphs:
        for r in p.runs:
            r.font.name = major_font
            r.font.size = Pt(28 if is_cover else 24)
            r.font.bold = True

    img_raw = s.get("figure_image") or s.get("image_path")
    img_path = Path(str(img_raw)) if img_raw else None
    has_img = bool(img_path and img_path.is_file())
    bullets = [str(b) for b in (s.get("bullets") or [])]

    body_shape = next((ph for ph in sl.placeholders if ph != title_shape and getattr(ph, "has_text_frame", False)), None)
    if body_shape is None:
        t_shapes = [sp for sp in sl.shapes if sp != title_shape and getattr(sp, "has_text_frame", False)]
        body_shape = t_shapes[0] if t_shapes else None

    if has_img and bullets:
        if body_shape is None:
            body_shape = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.22)), Emu(int(mw * 0.50)), Emu(int(sh * 0.66)))
        else:
            body_shape.left, body_shape.top = Emu(mx), Emu(int(sh * 0.22))
            body_shape.width, body_shape.height = Emu(int(mw * 0.50)), Emu(int(sh * 0.66))
    elif bullets and body_shape is None:
        body_shape = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.22)), Emu(mw), Emu(int(sh * 0.66)))

    if body_shape is not None and bullets:
        body_shape.text_frame.word_wrap = True
        body_shape.text_frame.text = "\n".join(bullets)
        for p in body_shape.text_frame.paragraphs:
            p.space_after = Pt(6)
            for r in p.runs:
                r.font.name = minor_font
                r.font.size = Pt(18 if is_cover else 15)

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
            cap_box.text_frame.word_wrap = True
            cap_box.text_frame.text = cap
            for p in cap_box.text_frame.paragraphs:
                for r in p.runs:
                    r.font.name = minor_font
                    r.font.size = Pt(12)

    if s.get("speaker_notes"):
        sl.notes_slide.notes_text_frame.text = str(s["speaker_notes"])


def _build_pptx(registry: Dict[str, Any], plan: Dict[str, Any], out_pptx: Path) -> str:
    slides = plan.get("slides") or []
    base_deck = registry.get("starting_deck") or registry.get("template_deck")
    if importlib.util.find_spec("pptx") is not None and base_deck and Path(base_deck["path"]).is_file():
        try:
            from pptx import Presentation  # type: ignore

            prs = Presentation(base_deck["path"])
            sw, sh = int(prs.slide_width), int(prs.slide_height)
            tf = (base_deck.get("theme_fonts") or {})
            major_font = tf.get("major_latin") or "Arial"
            minor_font = tf.get("minor_latin") or "Arial"
            is_template_only = base_deck is registry.get("template_deck") and registry.get("starting_deck") is None
            if is_template_only:
                while len(prs.slides) > 0:
                    r_id = prs.slides._sldIdLst[0].rId
                    prs.part.drop_rel(r_id)
                    del prs.slides._sldIdLst[0]
                for idx, s in enumerate(slides):
                    l_idx = int(s.get("layout_index", 0 if idx == 0 else 1))
                    lay = prs.slide_layouts[min(l_idx, max(0, len(prs.slide_layouts) - 1))]
                    sl = prs.slides.add_slide(lay)
                    _populate_slide_python_pptx(sl, s, sw, sh, major_font, minor_font, idx == 0)
            else:
                for idx, s in enumerate(slides):
                    action = str(s.get("action") or "edit").lower()
                    if action == "keep" and idx < len(prs.slides):
                        continue
                    if idx < len(prs.slides):
                        sl = prs.slides[idx]
                    else:
                        l_idx = int(s.get("layout_index", 1))
                        lay = prs.slide_layouts[min(l_idx, max(0, len(prs.slide_layouts) - 1))]
                        sl = prs.slides.add_slide(lay)
                    _populate_slide_python_pptx(sl, s, sw, sh, major_font, minor_font, idx == 0)
            out_pptx.parent.mkdir(parents=True, exist_ok=True)
            prs.save(str(out_pptx))
            return "python-pptx_template_preserved"
        except Exception:
            pass
    return _write_ooxml_pptx(slides, out_pptx)


def _audit_ooxml_geometry(pptx_path: Path) -> Tuple[List[str], int]:
    """Check canvas overflow, crushed fonts (<12 pt), and image aspect distortion (>5%)."""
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
        slide_files = sorted(n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n))
        for sf in slide_files:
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


def _compute_slide_diff(registry: Dict[str, Any], plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    before_slides = (registry.get("starting_deck") or {}).get("slides") or []
    before_map = {s["slide_no"]: s for s in before_slides}
    diffs: List[Dict[str, Any]] = []
    for idx, s in enumerate(plan.get("slides") or [], 1):
        sno = int(s.get("slide_no", idx))
        b = before_map.get(sno)
        after_title = str(s.get("claim_title") or s.get("title") or "")
        after_bullets = [str(x) for x in (s.get("bullets") or [])]
        if b is None:
            status = "added"
        elif str(s.get("action", "")).lower() == "keep" or (b.get("title") == after_title and b.get("texts", [None])[1:] == after_bullets):
            status = "unchanged"
        else:
            status = "modified"
        diffs.append(
            {
                "slide_no": sno,
                "change_status": status,
                "before_title": b.get("title") if b else None,
                "after_title": after_title,
                "reason": str(s.get("edit_reason") or s.get("rollback_note") or "aligned to paper claim"),
            }
        )
    return diffs


def _try_render_preview(pptx_path: Path, out_dir: Path) -> Dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {"rendered": False, "png_pages": [], "reason": "soffice/libreoffice not installed in runtime environment"}
    try:
        proc = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)],
            capture_output=True,
            text=True,
            timeout=90,
        )
        pdf_path = out_dir / (pptx_path.stem + ".pdf")
        if proc.returncode != 0 or not pdf_path.is_file():
            return {"rendered": False, "png_pages": [], "reason": f"soffice exit={proc.returncode}: {proc.stderr[:200]}"}
        png_pages: List[str] = []
        pdir = out_dir / "slide_previews"
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm:
            pdir.mkdir(parents=True, exist_ok=True)
            p2 = subprocess.run([pdftoppm, "-png", "-r", "140", str(pdf_path), str(pdir / "slide")], capture_output=True, text=True, timeout=90)
            if p2.returncode == 0:
                png_pages = [str(p) for p in sorted(pdir.glob("slide-*.png"))]
        elif importlib.util.find_spec("fitz") is not None:
            import fitz  # type: ignore

            pdir.mkdir(parents=True, exist_ok=True)
            doc = fitz.open(str(pdf_path))
            for i, pg in enumerate(doc, 1):
                out_png = pdir / f"slide-{i:02d}.png"
                pg.get_pixmap(dpi=140).save(str(out_png))
                png_pages.append(str(out_png))
        return {"rendered": True, "pdf_path": str(pdf_path), "png_pages": png_pages}
    except Exception as exc:
        return {"rendered": False, "png_pages": [], "reason": str(exc)}


def verify_and_emit(
    registry: Dict[str, Any],
    plan: Dict[str, Any],
    out_pptx: Path,
    diff_out: Path,
    result_path: Path,
    case_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    slides = plan.get("slides") or []
    if not slides:
        errors.append("slide_plan contains zero slides.")

    slide_limit = registry.get("slide_limit")
    if isinstance(slide_limit, int) and len(slides) > slide_limit:
        errors.append(f"Slide count {len(slides)} exceeds contract slide_limit {slide_limit}.")

    reg_norm = {_norm_ref(x): x for x in (registry.get("registered_figures") or []) + (registry.get("registered_tables") or [])}

    for idx, s in enumerate(slides, 1):
        sno = s.get("slide_no", idx)
        bullets = [str(b) for b in (s.get("bullets") or [])]
        if len(bullets) > 5:
            errors.append(f"Slide {sno} bullet overflow: {len(bullets)} bullets (max 5).")
        for b in bullets:
            if len(b.split()) > 26:
                warnings.append(f"Slide {sno} dense bullet ({len(b.split())} words): {b[:40]!r}")

        declared_refs = list(s.get("figure_table_refs") or s.get("figure_refs") or [])
        inline_refs = [m.group(1) or m.group(2) for m in FIG_TAB_RE.finditer(f"{s.get('claim_title','')} " + " ".join(bullets))]
        for ref in declared_refs + inline_refs:
            nr = _norm_ref(str(ref))
            if reg_norm and nr not in reg_norm:
                errors.append(f"Slide {sno} references unregistered/fabricated Figure or Table: {ref!r}")

        notes = str(s.get("speaker_notes") or "").strip()
        if not notes:
            warnings.append(f"Slide {sno} is missing speaker_notes.")
        elif bullets and _token_jaccard(notes, " ".join(bullets)) > 0.88:
            errors.append(f"Slide {sno} speaker_notes are copy-pasted from slide bullets (similarity > 0.88).")

    backend = _build_pptx(registry, plan, out_pptx)
    ooxml_errs, pic_count = _audit_ooxml_geometry(out_pptx)
    errors.extend(ooxml_errs)

    diffs = _compute_slide_diff(registry, plan)
    diff_out.parent.mkdir(parents=True, exist_ok=True)
    diff_out.write_text(json.dumps({"case_id": registry.get("case_id", ""), "slides": diffs}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    render_info = _try_render_preview(out_pptx, out_pptx.parent)
    if not render_info.get("rendered"):
        warnings.append(f"Preview render skipped honestly: {render_info.get('reason')}")

    if not result_path.is_file():
        errors.append(f"Missing result.json at {result_path}")
    else:
        try:
            res = json.loads(result_path.read_text(encoding="utf-8", errors="replace"))
            exp_cid = str(registry.get("case_id") or "").strip()
            if exp_cid and str(res.get("case_id") or "").strip() != exp_cid:
                errors.append(f"case_id mismatch: expected {exp_cid!r}, got {res.get('case_id')!r}")
            inner = res.get("result") if isinstance(res.get("result"), dict) else {}
            for ck in registry.get("contract_keys") or []:
                if ck not in res and ck not in inner:
                    errors.append(f"Missing output_contract field in result.json: {ck}")
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in result.json: {exc}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "pptx_backend": backend,
        "pptx_bytes": out_pptx.stat().st_size if out_pptx.is_file() else 0,
        "embedded_picture_count": pic_count,
        "preview_render": render_info,
        "diff_summary": {"modified_or_added": sum(1 for d in diffs if d["change_status"] != "unchanged"), "total": len(diffs)},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build/edit academic .pptx and verify provenance, diff & contract.")
    parser.add_argument("--registry", default="/app/work/ppt/source_registry.json")
    parser.add_argument("--plan", default="/app/work/ppt/slide_plan.json")
    parser.add_argument("--out-pptx", default="/app/output/presentation.pptx")
    parser.add_argument("--diff-out", default="/app/output/slide_diff.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--case", default=None)
    parser.add_argument("--report-out", default="/app/work/ppt/verify_report.json")
    args = parser.parse_args()

    registry = json.loads(Path(args.registry).read_text(encoding="utf-8", errors="replace"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8", errors="replace"))
    rep = verify_and_emit(
        registry,
        plan,
        Path(args.out_pptx),
        Path(args.diff_out),
        Path(args.result),
        Path(args.case) if args.case else None,
    )
    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
