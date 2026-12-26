#!/usr/bin/env python3
"""
build_and_verify_deck.py (v3) — Claim-driven, Template-Inheriting Editable Academic
PPT Builder & Hard-Gate OOXML/Provenance Auditor for ppt-paper-to-slides (ppt-c7b80f0d).

Capabilities:
  - Never silently falls back to synthetic OOXML when a real .pptx template exists.
  - Clears sample slides & dangling p14:sectionLst references; removes unused empty placeholders.
  - Placeholder-type matching (title/ctrtitle, subtitle, ftr, dt, sldnum, body/obj/pic/tbl/chart).
  - Supports single-column, two-column text, two-column text+visual, multi-figure aspect-locked
    tiling, native editable PowerPoint tables (theme header, zebra striping, WCAG contrast), and
    cover metadata/footer/slide-number strips.
  - Pairs Latin + CJK (a:ea) fonts, checks WCAG contrast, auto-fits readable text down to 12 pt.
  - Hard-gate audit: slide_size parity, valid template layouts, unused placeholders, title font &
    position consistency (slides 2..N), canvas bounds, font floor (>= 12 pt), vertical text-box
    overflow (with slideLayout -> slideMaster box fallback), image distortion (<= 5%), 2D shape
    overlap, paper_anchors, registered Fig/Table IDs, schematic-as-results blocking, speaker-note
    uniqueness (Jaccard <= 0.85, len >= 20), slide_count_rule, and LibreOffice PDF/PNG parity.
  - Supports --sync-result and --md-report-out (evidence_and_render_report.md).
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


FIG_TAB_RE = re.compile(
    r"\b((?:Fig(?:ure)?\.?|Table|Scheme|Chart)\s*S?\d+[A-Za-z]?)\b|(图\s*S?\d+[A-Za-z]?|表\s*S?\d+[A-Za-z]?)",
    re.I,
)
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
EMPIRICAL_TITLE_RE = re.compile(
    r"\b(?:results?|findings?|accuracy|yield|conversion|performance|ablation|outperform|benchmark|measurement)\b"
    r"|(?:结果|实验结果|准确率|产率|转化率|性能|消融|提升|定量)",
    re.I,
)

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"

A = f"{{{NS_A}}}"
P = f"{{{NS_P}}}"
R = f"{{{NS_R}}}"
P14 = f"{{{NS_P14}}}"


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


def _hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    h = hx.strip().lstrip("#")
    if len(h) != 6:
        return (0, 0, 0)
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return (0, 0, 0)


def _rel_luminance(hx: str) -> float:
    def _lin(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _hex_to_rgb(hx)
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1, l2 = _rel_luminance(fg_hex), _rel_luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _pick_contrast_color(bg_hex: str, preferred_hex: Optional[str], min_ratio: float = 4.5) -> str:
    if preferred_hex and _contrast_ratio(preferred_hex, bg_hex) >= min_ratio:
        return preferred_hex
    dark_c, light_c = "#1A1A1A", "#FFFFFF"
    return dark_c if _contrast_ratio(dark_c, bg_hex) >= _contrast_ratio(light_c, bg_hex) else light_c


def _fit_box_aspect(nat_w: int, nat_h: int, box_x: int, box_y: int, box_w: int, box_h: int) -> Tuple[int, int, int, int]:
    if nat_w <= 0 or nat_h <= 0:
        return box_x, box_y, box_w, box_h
    scale = min(box_w / float(nat_w), box_h / float(nat_h))
    cx = max(1, int(round(nat_w * scale)))
    cy = max(1, int(round(nat_h * scale)))
    return box_x + (box_w - cx) // 2, box_y + (box_h - cy) // 2, cx, cy


def _estimate_text_height_emu(paragraphs: List[str], box_w_emu: int, font_pt: float, space_after_pt: float = 5.0) -> int:
    usable_w_pt = max(36.0, (box_w_emu / 12700.0) - 14.0)
    total_lines = 0
    for para in paragraphs:
        if not para:
            total_lines += 1
            continue
        cur_w = 0.0
        lines_in_p = 1
        for ch in para:
            ch_w = font_pt * (1.02 if CJK_RE.match(ch) else 0.56)
            if cur_w + ch_w > usable_w_pt and cur_w > 0:
                lines_in_p += 1
                cur_w = ch_w
            else:
                cur_w += ch_w
        total_lines += lines_in_p
    line_h_pt = font_pt * 1.24
    total_pt = total_lines * line_h_pt + max(0, len(paragraphs) - 1) * space_after_pt + 10.0
    return int(round(total_pt * 12700.0))


def _choose_readable_font_pt(
    paragraphs: List[str], box_w_emu: int, box_h_emu: int, target_pt: float, floor_pt: float = 12.0, space_after_pt: float = 5.0
) -> Tuple[float, bool]:
    pt = float(target_pt)
    while pt > floor_pt:
        if _estimate_text_height_emu(paragraphs, box_w_emu, pt, space_after_pt) <= int(box_h_emu * 1.05):
            return pt, False
        pt = max(floor_pt, pt - 1.0)
    return floor_pt, _estimate_text_height_emu(paragraphs, box_w_emu, floor_pt, space_after_pt) > int(box_h_emu * 1.15)


def _resolve_font_pair(theme_fonts: Dict[str, str], is_major: bool) -> Tuple[str, str]:
    latin = theme_fonts.get("major_latin" if is_major else "minor_latin") or "Calibri"
    ea = theme_fonts.get("major_ea" if is_major else "minor_ea") or theme_fonts.get("minor_ea") or theme_fonts.get("major_ea") or "Microsoft YaHei"
    return latin, ea


def _set_run_ea_font(run_el: Any, ea_font: str) -> None:
    from lxml import etree  # type: ignore

    rpr = run_el.find(f"{A}rPr")
    if rpr is None:
        rpr = etree.Element(f"{A}rPr")
        run_el.insert(0, rpr)
    ea = rpr.find(f"{A}ea")
    if ea is None:
        ea = etree.SubElement(rpr, f"{A}ea")
    ea.set("typeface", ea_font)


def _style_text_frame(
    tf: Any,
    lines: List[str],
    latin_font: str,
    ea_font: str,
    font_pt: float,
    color_hex: str,
    bold: bool = False,
    space_after_pt: float = 5.0,
) -> None:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.util import Pt  # type: ignore

    r_c, g_c, b_c = _hex_to_rgb(color_hex)
    tf.word_wrap = True
    tf.text = "\n".join(lines) if lines else ""
    for p in tf.paragraphs:
        p.space_after = Pt(space_after_pt)
        if not p.runs:
            run = p.add_run()
            run.text = p.text
        for r in p.runs:
            r.font.name = latin_font
            r.font.size = Pt(font_pt)
            r.font.bold = bold
            r.font.color.rgb = RGBColor(r_c, g_c, b_c)
            _set_run_ea_font(r._r, ea_font)


def _clear_template_slides(prs: Any) -> None:
    while len(prs.slides) > 0:
        r_id = prs.slides._sldIdLst[0].rId
        prs.part.drop_rel(r_id)
        del prs.slides._sldIdLst[0]
    for sec_lst in prs.element.findall(f".//{P14}sectionLst"):
        parent = sec_lst.getparent()
        if parent is not None:
            parent.remove(sec_lst)


def _ph_type_str(ph: Any) -> str:
    ph_el = ph._element.find(f".//{P}ph")
    if ph_el is not None and ph_el.attrib.get("type"):
        return ph_el.attrib["type"].lower()
    raw = str(getattr(ph.placeholder_format, "type", "")).lower().replace("_", "")
    for k in ("ctrtitle", "title", "subtitle", "ftr", "dt", "sldnum", "pic", "tbl", "chart", "obj", "body"):
        if k in raw:
            return k
    return "body"


def _remove_unused_placeholders(sl: Any, used_elements: Set[Any]) -> None:
    preserve = {"ftr", "dt", "sldnum"}
    for ph in list(sl.placeholders):
        if ph._element in used_elements:
            continue
        if _ph_type_str(ph) in preserve:
            continue
        txt = (ph.text or "").strip() if getattr(ph, "has_text_frame", False) else ""
        if not txt:
            parent = ph._element.getparent()
            if parent is not None:
                parent.remove(ph._element)


def _populate_text_box(
    shape: Any,
    lines: List[str],
    bx: int,
    by: int,
    bw: int,
    bh: int,
    latin_font: str,
    ea_font: str,
    target_pt: float,
    fg_hex: str,
    bold: bool = False,
    space_after_pt: float = 5.0,
    move_box: bool = True,
) -> Optional[str]:
    from pptx.util import Emu  # type: ignore

    if move_box:
        shape.left, shape.top, shape.width, shape.height = Emu(bx), Emu(by), Emu(bw), Emu(bh)
    pt, still_ovf = _choose_readable_font_pt(lines, bw, bh, target_pt=target_pt, floor_pt=12.0, space_after_pt=space_after_pt)
    _style_text_frame(shape.text_frame, lines, latin_font, ea_font, pt, fg_hex, bold=bold, space_after_pt=space_after_pt)
    if still_ovf:
        return f"Text may overflow box even at 12pt ({len(lines)} lines)."
    if pt < target_pt:
        return f"Stepped font down from {target_pt:.0f}pt to {pt:.0f}pt to avoid box overflow."
    return None


def _embed_figures_in_box(
    sl: Any,
    figs: List[Dict[str, Any]],
    bx: int,
    by: int,
    bw: int,
    bh: int,
    minor_lat: str,
    minor_ea: str,
    fg_hex: str,
    sh: int,
) -> int:
    from pptx.util import Emu  # type: ignore

    valid_figs = [f for f in figs if f.get("image_path") and Path(str(f["image_path"])).is_file()]
    if not valid_figs:
        return 0
    k = len(valid_figs)
    gutter = int(bw * 0.03) if k > 1 else 0
    slot_w = max(1, (bw - gutter * (k - 1)) // k)
    cap_reserve = int(sh * 0.075) if any(f.get("caption") for f in valid_figs) else 0
    img_slot_h = max(1, bh - cap_reserve)
    added = 0
    for i, fig in enumerate(valid_figs):
        sx = bx + i * (slot_w + gutter)
        img_path = Path(str(fig["image_path"]))
        dims = _image_dims_bytes(img_path.read_bytes())
        ix, iy, icx, icy = _fit_box_aspect(dims[0], dims[1], sx, by, slot_w, img_slot_h) if dims else (sx, by, slot_w, img_slot_h)
        sl.shapes.add_picture(str(img_path), Emu(ix), Emu(iy), width=Emu(icx), height=Emu(icy))
        added += 1
        cap = str(fig.get("caption") or "").strip()
        if cap:
            cap_y = min(iy + icy + int(sh * 0.01), by + bh - int(sh * 0.055))
            cap_h = max(int(sh * 0.05), min(int(sh * 0.075), by + bh - cap_y))
            cap_box = sl.shapes.add_textbox(Emu(sx), Emu(cap_y), Emu(slot_w), Emu(cap_h))
            cap_box.name = f"Caption_{i + 1}"
            _style_text_frame(cap_box.text_frame, [cap], minor_lat, minor_ea, 12.0, fg_hex, bold=False, space_after_pt=2.0)
    return added


def _add_native_table(
    sl: Any,
    table_spec: Dict[str, Any],
    bx: int,
    by: int,
    bw: int,
    bh: int,
    minor_lat: str,
    minor_ea: str,
    theme_colors: Dict[str, str],
    fg_hex: str,
    sh: int,
) -> None:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.util import Emu  # type: ignore

    headers = [str(h) for h in (table_spec.get("headers") or [])]
    rows = [[str(c) for c in r] for r in (table_spec.get("rows") or [])]
    if not headers and not rows:
        return
    ncols = max([len(headers)] + [len(r) for r in rows] + [1])
    nrows = (1 if headers else 0) + len(rows)
    cap = str(table_spec.get("caption") or "").strip()
    cap_reserve = int(sh * 0.065) if cap else 0
    tbl_h = max(int(sh * 0.12), bh - cap_reserve)

    gf = sl.shapes.add_table(nrows, ncols, Emu(bx), Emu(by), Emu(bw), Emu(tbl_h))
    tbl = gf.table
    hdr_bg = theme_colors.get("accent1") or theme_colors.get("dk2") or "#1F4E79"
    hdr_fg = _pick_contrast_color(hdr_bg, "#FFFFFF", min_ratio=4.5)
    zebra_bg = theme_colors.get("lt2") or "#F3F6FA"
    hr, hg, hb = _hex_to_rgb(hdr_bg)
    zr, zg, zb = _hex_to_rgb(zebra_bg)

    max_cell_chars = max([len(h) for h in headers] + [len(c) for r in rows for c in r] + [1])
    cell_pt = 13.0 if (nrows <= 6 and ncols <= 5 and max_cell_chars <= 28) else 12.0

    all_rows = ([headers] if headers else []) + rows
    for r_idx, row_vals in enumerate(all_rows):
        is_hdr = bool(headers and r_idx == 0)
        for c_idx in range(ncols):
            cell = tbl.cell(r_idx, c_idx)
            val = row_vals[c_idx] if c_idx < len(row_vals) else ""
            if is_hdr:
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor(hr, hg, hb)
                c_fg = hdr_fg
            elif r_idx % 2 == 1:
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor(zr, zg, zb)
                c_fg = _pick_contrast_color(zebra_bg, fg_hex, min_ratio=4.5)
            else:
                c_fg = fg_hex
            _style_text_frame(cell.text_frame, [val], minor_lat, minor_ea, cell_pt, c_fg, bold=is_hdr, space_after_pt=1.0)

    if cap:
        cap_y = min(by + tbl_h + int(sh * 0.01), by + bh - int(sh * 0.05))
        cap_box = sl.shapes.add_textbox(Emu(bx), Emu(cap_y), Emu(bw), Emu(int(sh * 0.05)))
        cap_box.name = "TableCaption"
        _style_text_frame(cap_box.text_frame, [cap], minor_lat, minor_ea, 12.0, fg_hex, bold=False, space_after_pt=1.0)


def _write_minimal_ooxml_pptx(slides: List[Dict[str, Any]], theme_fonts: Dict[str, str], plan: Dict[str, Any], out_pptx: Path) -> str:
    major_lat, major_ea = _resolve_font_pair(theme_fonts, True)
    minor_lat, minor_ea = _resolve_font_pair(theme_fonts, False)
    footer_text = str(plan.get("footer_text") or "").strip()
    sw, sh = 12192000, 6858000
    mx, mw = int(sw * 0.06), int(sw * 0.88)
    ty, th = int(sh * 0.06), int(sh * 0.13)
    by, bh = int(sh * 0.22), int(sh * 0.66)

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
            f'<p:presentation xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldIdLst>{sld_ids}</p:sldIdLst>'
            f'<p:sldSz cx="{sw}" cy="{sh}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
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
            f'<a:theme xmlns:a="{NS_A}" name="AcademicTheme">'
            f'<a:themeElements><a:fontScheme name="Standard"><a:majorFont><a:latin typeface="{sax.escape(major_lat)}"/><a:ea typeface="{sax.escape(major_ea)}"/></a:majorFont>'
            f'<a:minorFont><a:latin typeface="{sax.escape(minor_lat)}"/><a:ea typeface="{sax.escape(minor_ea)}"/></a:minorFont></a:fontScheme></a:themeElements></a:theme>',
        )
        zf.writestr(
            "ppt/slideMasters/slideMaster1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sldMaster xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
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
            f'<p:sldLayout xmlns:a="{NS_A}" xmlns:p="{NS_P}" type="obj">'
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
            bullets = [str(b) for b in (sl.get("bullets") or sl.get("left_bullets") or [])]
            refs = [str(r) for r in (sl.get("figure_table_refs") or sl.get("figure_refs") or [])]
            if refs:
                bullets.append(f"Evidence: {', '.join(refs)}")
            paras_xml = "".join(
                f'<a:p><a:r><a:rPr lang="en-US" sz="1600"><a:latin typeface="{sax.escape(minor_lat)}"/><a:ea typeface="{sax.escape(minor_ea)}"/></a:rPr><a:t>{sax.escape(b)}</a:t></a:r></a:p>'
                for b in (bullets or [""])
            )
            ftr_sp = ""
            if footer_text and i > 1:
                ftr_sp = (
                    '<p:sp><p:nvSpPr><p:cNvPr id="4" name="Footer"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                    f'<p:spPr><a:xfrm><a:off x="{mx}" y="{int(sh*0.925)}"/><a:ext cx="{mw}" cy="{int(sh*0.045)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                    f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"><a:latin typeface="{sax.escape(minor_lat)}"/><a:ea typeface="{sax.escape(minor_ea)}"/></a:rPr><a:t>{sax.escape(footer_text)} | {i}/{n}</a:t></a:r></a:p></p:txBody></p:sp>'
                )
            zf.writestr(
                f"ppt/slides/slide{i}.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<p:sld xmlns:a="{NS_A}" xmlns:p="{NS_P}">'
                '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{mx}" y="{ty}"/><a:ext cx="{mw}" cy="{th}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2400" b="1"><a:latin typeface="{sax.escape(major_lat)}"/><a:ea typeface="{sax.escape(major_ea)}"/></a:rPr><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{mx}" y="{by}"/><a:ext cx="{mw}" cy="{bh}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{paras_xml}</p:txBody></p:sp>'
                f"{ftr_sp}</p:spTree></p:cSld></p:sld>",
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
                f'<p:notes xmlns:a="{NS_A}" xmlns:p="{NS_P}">'
                '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>{notes}</a:t></a:r></a:p></p:txBody></p:sp>'
                "</p:spTree></p:cSld></p:notes>",
            )
    return "stdlib_ooxml"


def _rgb_tuple(hx: str) -> Tuple[int, int, int]:
    return _hex_to_rgb(hx)


def _add_kpi_strip(
    sl: Any,
    kpis: List[Dict[str, Any]],
    bx: int,
    by: int,
    bw: int,
    bh: int,
    major_lat: str,
    major_ea: str,
    minor_lat: str,
    minor_ea: str,
    accent_hex: str,
    body_fg: str,
    muted_fg: str,
) -> None:
    """Render 2-4 crisp rounded KPI cards with accent top bar and anchor caption."""
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Emu, Pt  # type: ignore

    cards = [k for k in kpis if isinstance(k, dict)][:4]
    if not cards:
        return
    n = len(cards)
    gap = int(bw * 0.025)
    cw = int((bw - gap * (n - 1)) / n)
    ar, ag, ab = _rgb_tuple(accent_hex)
    for i, card in enumerate(cards):
        cx = bx + i * (cw + gap)
        box = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(cx), Emu(by), Emu(cw), Emu(bh))
        box.name = f"KPICard_{i+1}"
        box.fill.solid()
        box.fill.fore_color.rgb = RGBColor(246, 248, 252)
        box.line.color.rgb = RGBColor(218, 224, 233)
        box.line.width = Pt(0.75)

        bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(cx), Emu(by), Emu(cw), Emu(int(bh * 0.07)))
        bar.name = f"KPIBar_{i+1}"
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(ar, ag, ab)
        bar.line.fill.background()

        tf = box.text_frame
        tf.word_wrap = True
        tf.clear()
        p_val = tf.paragraphs[0]
        p_val.alignment = PP_ALIGN.CENTER
        r_val = p_val.add_run()
        r_val.text = str(card.get("value") or "")
        r_val.font.name = major_lat
        r_val.font.size = Pt(24)
        r_val.font.bold = True
        r_val.font.color.rgb = RGBColor(ar, ag, ab)
        _set_run_ea_font(r_val._r, major_ea)

        p_lbl = tf.add_paragraph()
        p_lbl.alignment = PP_ALIGN.CENTER
        r_lbl = p_lbl.add_run()
        r_lbl.text = str(card.get("label") or "")
        r_lbl.font.name = minor_lat
        r_lbl.font.size = Pt(13)
        r_lbl.font.bold = True
        r_lbl.font.color.rgb = RGBColor(*_rgb_tuple(body_fg))
        _set_run_ea_font(r_lbl._r, minor_ea)

        if card.get("anchor"):
            p_anc = tf.add_paragraph()
            p_anc.alignment = PP_ALIGN.CENTER
            r_anc = p_anc.add_run()
            r_anc.text = str(card.get("anchor"))
            r_anc.font.name = minor_lat
            r_anc.font.size = Pt(12)
            r_anc.font.color.rgb = RGBColor(*_rgb_tuple(muted_fg))
            _set_run_ea_font(r_anc._r, minor_ea)


def _add_two_column_cards(
    sl: Any,
    left_title: str,
    left_bullets: List[str],
    right_title: str,
    right_bullets: List[str],
    bx: int,
    by: int,
    bw: int,
    bh: int,
    major_lat: str,
    major_ea: str,
    minor_lat: str,
    minor_ea: str,
    accent1_hex: str,
    accent2_hex: str,
    body_fg: str,
) -> List[str]:
    """Symmetric side-by-side comparison cards with accent headers."""
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.util import Emu, Pt  # type: ignore

    warns: List[str] = []
    gap = int(bw * 0.035)
    cw = int((bw - gap) / 2)
    bar_h = int(bh * 0.018)
    hdr_h = int(bh * 0.13)
    specs = (
        ("LeftCard", bx, left_title, left_bullets, accent1_hex),
        ("RightCard", bx + cw + gap, right_title, right_bullets, accent2_hex),
    )
    for cname, cx, ctitle, cbullets, chex in specs:
        bg = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(cx), Emu(by), Emu(cw), Emu(bh))
        bg.name = cname
        bg.fill.solid()
        bg.fill.fore_color.rgb = RGBColor(248, 250, 253)
        bg.line.color.rgb = RGBColor(218, 224, 233)
        bg.line.width = Pt(0.75)

        bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(cx), Emu(by), Emu(cw), Emu(max(bar_h, 36000)))
        bar.name = f"{cname}_Bar"
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(*_rgb_tuple(chex))
        bar.line.fill.background()

        if ctitle:
            tb_h = sl.shapes.add_textbox(Emu(cx + int(cw * 0.05)), Emu(by + int(bh * 0.04)), Emu(int(cw * 0.90)), Emu(hdr_h))
            tb_h.name = f"{cname}_Header"
            _style_text_frame(tb_h.text_frame, [ctitle], major_lat, major_ea, 16.0, chex, bold=True, space_after_pt=2.0)

        body_top = by + (hdr_h + int(bh * 0.05) if ctitle else int(bh * 0.05))
        body_h = max(int(bh * 0.5), (by + bh) - body_top - int(bh * 0.04))
        tb_b = sl.shapes.add_textbox(Emu(cx + int(cw * 0.05)), Emu(body_top), Emu(int(cw * 0.90)), Emu(body_h))
        tb_b.name = f"{cname}_Body"
        w_msg = _populate_text_box(
            tb_b, cbullets, cx + int(cw * 0.05), body_top, int(cw * 0.90), body_h,
            minor_lat, minor_ea, 14.5, body_fg, move_box=True,
        )
        if w_msg:
            warns.append(f"{cname}: {w_msg}")
    return warns


def _add_academic_three_line_table(
    sl: Any,
    table_spec: Dict[str, Any],
    vx: int,
    vy: int,
    vw: int,
    vh: int,
    minor_lat: str,
    minor_ea: str,
    theme_colors: Dict[str, str],
    body_fg: str,
    sh: int,
) -> None:
    """Publication three-line native table (a:tbl) with header tint, zebra rows & numeric right-align."""
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
    from pptx.util import Emu, Pt  # type: ignore

    headers = [str(h) for h in (table_spec.get("headers") or [])]
    rows = [[str(c) for c in r] for r in (table_spec.get("rows") or []) if isinstance(r, (list, tuple))]
    if not headers:
        return
    cap = str(table_spec.get("caption") or "").strip()
    cap_h = int(sh * 0.055) if cap else 0
    th = max(int(sh * 0.18), vh - cap_h - int(sh * 0.015))
    nrows = len(rows) + 1
    ncols = len(headers)
    gf = sl.shapes.add_table(nrows, ncols, Emu(vx), Emu(vy), Emu(vw), Emu(th))
    tbl = gf.table
    accent = theme_colors.get("accent1") or "#1E3A5F"
    hdr_fg = _pick_contrast_color(accent, "#FFFFFF", min_ratio=4.5)

    def _set_cell_borders(cell: Any, top: Optional[str] = None, bottom: Optional[str] = None, width_emu: int = 12700) -> None:
        tcPr = cell._tc.get_or_add_tcPr()
        for side, col in (("lnL", None), ("lnR", None), ("lnT", top), ("lnB", bottom)):
            for old in list(tcPr.findall(f"{{http://schemas.openxmlformats.org/drawingml/2006/main}}{side}")):
                tcPr.remove(old)
            ln = OxmlElement(f"a:{side}")
            ln.set("w", str(width_emu))
            if col is None:
                ln.append(OxmlElement("a:noFill"))
            else:
                sf = OxmlElement("a:solidFill")
                sc = OxmlElement("a:srgbClr")
                sc.set("val", col.lstrip("#").upper())
                sf.append(sc)
                ln.append(sf)
            tcPr.append(ln)

    num_re = re.compile(r"^[-+]?\d+(?:\.\d+)?(?:\s*(?:±|\+/-)\s*\d+(?:\.\d+)?)?\s*[%x×]?$")
    for ci, htext in enumerate(headers):
        cell = tbl.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor(*_rgb_tuple(accent))
        _set_cell_borders(cell, top=accent, bottom=accent, width_emu=19050)
        _style_text_frame(cell.text_frame, [htext], minor_lat, minor_ea, 12.5, hdr_fg, bold=True, space_after_pt=0.0)
        cell.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    for ri, rdata in enumerate(rows, 1):
        is_last = (ri == len(rows))
        for ci in range(ncols):
            val = rdata[ci] if ci < len(rdata) else ""
            cell = tbl.cell(ri, ci)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor(246, 248, 252) if ri % 2 == 0 else RGBColor(255, 255, 255)
            _set_cell_borders(cell, top=None, bottom=("#1E293B" if is_last else None), width_emu=19050 if is_last else 6350)
            _style_text_frame(cell.text_frame, [val], minor_lat, minor_ea, 12.0, body_fg, space_after_pt=0.0)
            if ci > 0 and num_re.match(val.strip()):
                cell.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
    if cap:
        cb = sl.shapes.add_textbox(Emu(vx), Emu(vy + th + int(sh * 0.01)), Emu(vw), Emu(cap_h))
        cb.name = "TableCaption"
        _style_text_frame(cb.text_frame, [cap], minor_lat, minor_ea, 12.0, "#475569", space_after_pt=0.0)


def _build_pptx(
    slides: List[Dict[str, Any]],
    out_pptx: Path,
    template_path: Optional[Path],
    tmpl_info: Dict[str, Any],
    plan: Dict[str, Any],
) -> Tuple[str, List[str], List[str]]:
    has_real_tmpl = bool(template_path and template_path.is_file())
    theme_fonts = tmpl_info.get("theme_fonts") or {"major_latin": "Calibri", "minor_latin": "Calibri"}
    theme_colors = tmpl_info.get("theme_colors") or {}
    bg_hex = tmpl_info.get("master_background") or theme_colors.get("lt1") or "#FFFFFF"
    build_errors: List[str] = []
    build_warnings: List[str] = []

    if has_real_tmpl and importlib.util.find_spec("pptx") is None:
        return "missing_python_pptx", ["Real template file exists, but python-pptx is not installed to preserve template layouts."], build_warnings

    if importlib.util.find_spec("pptx") is not None:
        try:
            from pptx import Presentation  # type: ignore
            from pptx.util import Emu  # type: ignore

            prs = Presentation(str(template_path)) if has_real_tmpl else Presentation()
            if has_real_tmpl:
                _clear_template_slides(prs)
            else:
                prs.slide_width = Emu(12192000)
                prs.slide_height = Emu(6858000)

            sw, sh = int(prs.slide_width), int(prs.slide_height)
            mx, mw = int(sw * 0.06), int(sw * 0.88)
            major_lat, major_ea = _resolve_font_pair(theme_fonts, True)
            minor_lat, minor_ea = _resolve_font_pair(theme_fonts, False)
            title_fg = _pick_contrast_color(bg_hex, theme_colors.get("dk1"), min_ratio=3.0)
            body_fg = _pick_contrast_color(bg_hex, theme_colors.get("dk1"), min_ratio=4.5)
            muted_fg = _pick_contrast_color(bg_hex, theme_colors.get("dk2"), min_ratio=4.5)

            footer_text = str(plan.get("footer_text") or "").strip()
            date_text = str(plan.get("date_text") or "").strip()
            hide_cover_ftr = bool(plan.get("hide_footer_on_cover", True))
            total_slides = len(slides)

            for idx_s, s in enumerate(slides):
                slide_no = idx_s + 1
                l_idx = min(int(s.get("layout_index", 0 if idx_s == 0 else (1 if len(prs.slide_layouts) > 1 else 0))), max(0, len(prs.slide_layouts) - 1))
                sl = prs.slides.add_slide(prs.slide_layouts[l_idx])
                used_ph_elements: Set[Any] = set()

                by_type: Dict[str, List[Any]] = {}
                for ph in sl.placeholders:
                    by_type.setdefault(_ph_type_str(ph), []).append(ph)

                title_ph = (by_type.get("title") or by_type.get("ctrtitle") or [sl.shapes.title])[0]
                if title_ph is None:
                    title_ph = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.05)), Emu(mw), Emu(int(sh * 0.13)))
                    title_ph.name = "Title"
                    t_move = True
                else:
                    used_ph_elements.add(title_ph._element)
                    t_move = False
                title_txt = str(s.get("claim_title") or s.get("title") or f"Slide {slide_no}")
                t_warn = _populate_text_box(
                    title_ph,
                    [title_txt],
                    int(title_ph.left),
                    int(title_ph.top),
                    int(title_ph.width),
                    int(title_ph.height),
                    major_lat,
                    major_ea,
                    28.0 if idx_s == 0 else 24.0,
                    title_fg,
                    bold=True,
                    space_after_pt=2.0,
                    move_box=t_move,
                )
                if t_warn:
                    build_warnings.append(f"Slide {slide_no} title: {t_warn}")

                subtitle_lines: List[str] = []
                if s.get("subtitle"):
                    subtitle_lines.append(str(s["subtitle"]))
                for mk in ("authors", "affiliation", "date"):
                    if s.get(mk):
                        subtitle_lines.append(str(s[mk]))
                sub_ph = (by_type.get("subtitle") or [None])[0]
                if subtitle_lines and sub_ph is not None:
                    used_ph_elements.add(sub_ph._element)
                    w_sub = _populate_text_box(
                        sub_ph,
                        subtitle_lines,
                        int(sub_ph.left),
                        int(sub_ph.top),
                        int(sub_ph.width),
                        int(sub_ph.height),
                        minor_lat,
                        minor_ea,
                        18.0,
                        muted_fg,
                        move_box=False,
                    )
                    if w_sub:
                        build_warnings.append(f"Slide {slide_no} subtitle: {w_sub}")

                apply_ftr = bool(footer_text) and not (idx_s == 0 and hide_cover_ftr)
                ftr_ph = (by_type.get("ftr") or [None])[0]
                if apply_ftr and ftr_ph is not None and getattr(ftr_ph, "has_text_frame", False):
                    used_ph_elements.add(ftr_ph._element)
                    _style_text_frame(ftr_ph.text_frame, [footer_text], minor_lat, minor_ea, 12.0, muted_fg, space_after_pt=0.0)

                snum_ph = (by_type.get("sldnum") or [None])[0]
                if not (idx_s == 0 and hide_cover_ftr) and snum_ph is not None and getattr(snum_ph, "has_text_frame", False):
                    used_ph_elements.add(snum_ph._element)
                    _style_text_frame(snum_ph.text_frame, [f"{slide_no}/{total_slides}"], minor_lat, minor_ea, 12.0, muted_fg, space_after_pt=0.0)

                dt_ph = (by_type.get("dt") or [None])[0]
                if date_text and dt_ph is not None and getattr(dt_ph, "has_text_frame", False):
                    used_ph_elements.add(dt_ph._element)
                    _style_text_frame(dt_ph.text_frame, [date_text], minor_lat, minor_ea, 12.0, muted_fg, space_after_pt=0.0)

                bullets = [str(b) for b in (s.get("bullets") or [])]
                left_bullets = [str(b) for b in (s.get("left_bullets") or [])] or bullets
                right_bullets = [str(b) for b in (s.get("right_bullets") or [])]

                figs: List[Dict[str, Any]] = []
                if isinstance(s.get("figures"), list):
                    for fg_item in s["figures"]:
                        if isinstance(fg_item, dict):
                            figs.append(fg_item)
                        elif isinstance(fg_item, str):
                            figs.append({"image_path": fg_item})
                single_img = s.get("figure_image") or s.get("image_path")
                if single_img:
                    figs.insert(0, {"image_path": single_img, "caption": s.get("figure_caption") or ""})
                valid_figs = [f for f in figs if f.get("image_path") and Path(str(f["image_path"])).is_file()]
                table_spec = s.get("table") if isinstance(s.get("table"), dict) else None

                content_phs = [ph for ph in sl.placeholders if _ph_type_str(ph) in {"body", "obj", "pic", "tbl", "chart"}]
                default_bx, default_by = mx, int(sh * 0.21)
                default_bw, default_bh = mw, int(sh * (0.68 if apply_ftr and ftr_ph is None else 0.72))

                has_right_visual = bool(valid_figs or table_spec)
                has_two_text_cols = bool(left_bullets and right_bullets)
                layout_style = str(s.get("layout_style") or "").strip().lower()
                kpis = s.get("kpis") if isinstance(s.get("kpis"), list) else []
                accent1 = theme_colors.get("accent1") or "#0072B2"
                accent2 = theme_colors.get("accent2") or "#D55E00"

                if layout_style == "kpi_strip" and kpis:
                    kpi_h = int(default_bh * 0.30)
                    _add_kpi_strip(sl, kpis, default_bx, default_by, default_bw, kpi_h, major_lat, major_ea, minor_lat, minor_ea, accent1, body_fg, muted_fg)
                    if left_bullets:
                        by2 = default_by + kpi_h + int(sh * 0.04)
                        bh2 = max(int(sh * 0.25), default_bh - kpi_h - int(sh * 0.04))
                        tb2 = sl.shapes.add_textbox(Emu(default_bx), Emu(by2), Emu(default_bw), Emu(bh2))
                        tb2.name = "KPIBullets"
                        wk = _populate_text_box(tb2, left_bullets, default_bx, by2, default_bw, bh2, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
                        if wk:
                            build_warnings.append(f"Slide {slide_no} kpi_bullets: {wk}")

                elif layout_style == "two_column_cards" and has_two_text_cols:
                    cwarns = _add_two_column_cards(
                        sl,
                        str(s.get("left_title") or ""),
                        left_bullets,
                        str(s.get("right_title") or ""),
                        right_bullets,
                        default_bx, default_by, default_bw, default_bh,
                        major_lat, major_ea, minor_lat, minor_ea,
                        accent1, accent2, body_fg,
                    )
                    build_warnings.extend(f"Slide {slide_no} {w}" for w in cwarns)

                elif layout_style == "academic_table" and table_spec:
                    if left_bullets:
                        tbl_h = int(default_bh * 0.62)
                        _add_academic_three_line_table(sl, table_spec, default_bx, default_by, default_bw, tbl_h, minor_lat, minor_ea, theme_colors, body_fg, sh)
                        by2 = default_by + tbl_h + int(sh * 0.03)
                        bh2 = max(int(sh * 0.16), default_bh - tbl_h - int(sh * 0.03))
                        tb2 = sl.shapes.add_textbox(Emu(default_bx), Emu(by2), Emu(default_bw), Emu(bh2))
                        tb2.name = "TableTakeaways"
                        wt = _populate_text_box(tb2, left_bullets, default_bx, by2, default_bw, bh2, minor_lat, minor_ea, 14.0, body_fg, move_box=True)
                        if wt:
                            build_warnings.append(f"Slide {slide_no} table_takeaways: {wt}")
                    else:
                        _add_academic_three_line_table(sl, table_spec, default_bx, default_by, default_bw, default_bh, minor_lat, minor_ea, theme_colors, body_fg, sh)

                elif layout_style == "figure_evidence" and valid_figs and left_bullets:
                    # 58% figure left / 40% takeaways right golden split
                    fw = int(default_bw * 0.57)
                    tx = default_bx + fw + int(default_bw * 0.03)
                    tw = default_bw - fw - int(default_bw * 0.03)
                    _embed_figures_in_box(sl, valid_figs, default_bx, default_by, fw, default_bh, minor_lat, minor_ea, muted_fg, sh)
                    tb_r = sl.shapes.add_textbox(Emu(tx), Emu(default_by), Emu(tw), Emu(default_bh))
                    tb_r.name = "FigureTakeaways"
                    wf = _populate_text_box(tb_r, left_bullets, tx, default_by, tw, default_bh, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
                    if wf:
                        build_warnings.append(f"Slide {slide_no} figure_evidence: {wf}")

                elif has_two_text_cols:
                    if len(content_phs) >= 2:
                        p_l, p_r = content_phs[0], content_phs[1]
                        used_ph_elements.update([p_l._element, p_r._element])
                        wl = _populate_text_box(p_l, left_bullets, int(p_l.left), int(p_l.top), int(p_l.width), int(p_l.height), minor_lat, minor_ea, 15.0, body_fg, move_box=False)
                        wr = _populate_text_box(p_r, right_bullets, int(p_r.left), int(p_r.top), int(p_r.width), int(p_r.height), minor_lat, minor_ea, 15.0, body_fg, move_box=False)
                    else:
                        p0 = content_phs[0] if content_phs else None
                        bx, by, bw, bh = (int(p0.left), int(p0.top), int(p0.width), int(p0.height)) if p0 else (default_bx, default_by, default_bw, default_bh)
                        if p0 is not None:
                            used_ph_elements.add(p0._element)
                        else:
                            p0 = sl.shapes.add_textbox(Emu(bx), Emu(by), Emu(int(bw * 0.48)), Emu(bh))
                            p0.name = "LeftCol"
                        wl = _populate_text_box(p0, left_bullets, bx, by, int(bw * 0.48), bh, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
                        p1 = sl.shapes.add_textbox(Emu(bx + int(bw * 0.52)), Emu(by), Emu(int(bw * 0.48)), Emu(bh))
                        p1.name = "RightCol"
                        wr = _populate_text_box(p1, right_bullets, bx + int(bw * 0.52), by, int(bw * 0.48), bh, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
                    if wl:
                        build_warnings.append(f"Slide {slide_no} left_col: {wl}")
                    if wr:
                        build_warnings.append(f"Slide {slide_no} right_col: {wr}")

                elif left_bullets and has_right_visual:
                    if len(content_phs) >= 2:
                        p_txt, p_vis = content_phs[0], content_phs[1]
                        used_ph_elements.add(p_txt._element)
                        wl = _populate_text_box(p_txt, left_bullets, int(p_txt.left), int(p_txt.top), int(p_txt.width), int(p_txt.height), minor_lat, minor_ea, 15.0, body_fg, move_box=False)
                        vx, vy, vw, vh = int(p_vis.left), int(p_vis.top), int(p_vis.width), int(p_vis.height)
                    else:
                        p_txt = content_phs[0] if content_phs else None
                        bx, by, bw, bh = (int(p_txt.left), int(p_txt.top), int(p_txt.width), int(p_txt.height)) if p_txt else (default_bx, default_by, default_bw, default_bh)
                        if p_txt is not None:
                            used_ph_elements.add(p_txt._element)
                        else:
                            p_txt = sl.shapes.add_textbox(Emu(bx), Emu(by), Emu(int(bw * 0.49)), Emu(bh))
                            p_txt.name = "Content"
                        wl = _populate_text_box(p_txt, left_bullets, bx, by, int(bw * 0.49), bh, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
                        vx, vy, vw, vh = bx + int(bw * 0.52), by, int(bw * 0.48), bh
                    if wl:
                        build_warnings.append(f"Slide {slide_no} body: {wl}")
                    if valid_figs:
                        _embed_figures_in_box(sl, valid_figs, vx, vy, vw, vh, minor_lat, minor_ea, muted_fg, sh)
                    elif table_spec:
                        _add_native_table(sl, table_spec, vx, vy, vw, vh, minor_lat, minor_ea, theme_colors, body_fg, sh)

                elif has_right_visual:
                    p0 = content_phs[0] if content_phs else None
                    vx, vy, vw, vh = (int(p0.left), int(p0.top), int(p0.width), int(p0.height)) if p0 else (default_bx, default_by, default_bw, default_bh)
                    if valid_figs:
                        _embed_figures_in_box(sl, valid_figs, vx, vy, vw, vh, minor_lat, minor_ea, muted_fg, sh)
                    elif table_spec:
                        _add_native_table(sl, table_spec, vx, vy, vw, vh, minor_lat, minor_ea, theme_colors, body_fg, sh)

                elif left_bullets:
                    p0 = content_phs[0] if content_phs else None
                    if p0 is not None:
                        used_ph_elements.add(p0._element)
                        bx, by, bw, bh = int(p0.left), int(p0.top), int(p0.width), int(p0.height)
                        move = False
                    else:
                        bx, by, bw, bh = default_bx, default_by, default_bw, default_bh
                        p0 = sl.shapes.add_textbox(Emu(bx), Emu(by), Emu(bw), Emu(bh))
                        p0.name = "Content"
                        move = True
                    wb = _populate_text_box(p0, left_bullets, bx, by, bw, bh, minor_lat, minor_ea, 18.0 if idx_s == 0 else 16.0, body_fg, move_box=move)
                    if wb:
                        build_warnings.append(f"Slide {slide_no} body: {wb}")

                if apply_ftr and ftr_ph is None:
                    ftr_box = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.935)), Emu(mw), Emu(int(sh * 0.045)))
                    ftr_box.name = "FooterStrip"
                    _style_text_frame(
                        ftr_box.text_frame,
                        [f"{footer_text}   |   {slide_no}/{total_slides}"],
                        minor_lat,
                        minor_ea,
                        12.0,
                        muted_fg,
                        space_after_pt=0.0,
                    )

                _remove_unused_placeholders(sl, used_ph_elements)

                if s.get("speaker_notes"):
                    sl.notes_slide.notes_text_frame.text = str(s["speaker_notes"])

            out_pptx.parent.mkdir(parents=True, exist_ok=True)
            prs.save(str(out_pptx))
            return "python-pptx_v3", build_errors, build_warnings
        except Exception as exc:
            if has_real_tmpl:
                return "failed_python_pptx", [f"python-pptx template build failed: {exc}"], build_warnings
            build_warnings.append(f"python-pptx unavailable for blank deck ({exc}); falling back to stdlib_ooxml.")

    return _write_minimal_ooxml_pptx(slides, theme_fonts, plan, out_pptx), build_errors, build_warnings


def _boxes_overlap(b1: Tuple[int, int, int, int], b2: Tuple[int, int, int, int], tol_emu: int = 36000) -> bool:
    x1, y1, cx1, cy1 = b1
    x2, y2, cx2, cy2 = b2
    return (min(x1 + cx1, x2 + cx2) - max(x1, x2)) > tol_emu and (min(y1 + cy1, y2 + cy2) - max(y1, y2)) > tol_emu


def _audit_ooxml_geometry(
    pptx_path: Path, tmpl_info: Dict[str, Any], has_real_tmpl: bool, backend_used: str
) -> Tuple[List[str], List[str], Dict[str, Any]]:
    errors: List[str] = []
    warnings: List[str] = []
    metrics: Dict[str, Any] = {
        "slide_count": 0,
        "embedded_picture_count": 0,
        "table_count": 0,
        "slides_with_notes": 0,
        "unused_placeholder_count": 0,
        "inherited_layouts": [],
        "title_fonts": [],
        "body_fonts": [],
        "min_font_pt": None,
    }
    if has_real_tmpl and backend_used == "stdlib_ooxml":
        errors.append("Real template exists, but stdlib_ooxml synthetic fallback was used.")

    tmpl_sz = tmpl_info.get("slide_size") or {}
    tmpl_layout_names = {l.get("name", "") for l in (tmpl_info.get("layouts") or []) if l.get("name")}
    title_fonts: Set[str] = set()
    body_fonts: Set[str] = set()
    content_title_boxes: List[Tuple[int, int, int]] = []
    min_sz_seen: Optional[int] = None

    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = set(zf.namelist())
        if "ppt/presentation.xml" not in names:
            return ["Invalid PPTX archive: missing ppt/presentation.xml"], warnings, metrics

        pr = ET.fromstring(zf.read("ppt/presentation.xml"))
        ssz = pr.find(f"{P}sldSz")
        sw = int(ssz.attrib.get("cx", 12192000)) if ssz is not None else 12192000
        sh = int(ssz.attrib.get("cy", 6858000)) if ssz is not None else 6858000
        slide_area = max(1, sw * sh)

        if has_real_tmpl and tmpl_sz.get("width_emu") and tmpl_sz.get("height_emu"):
            if abs(sw - int(tmpl_sz["width_emu"])) > 1000 or abs(sh - int(tmpl_sz["height_emu"])) > 1000:
                errors.append(f"Output slide_size ({sw}x{sh}) != template slide_size ({tmpl_sz['width_emu']}x{tmpl_sz['height_emu']}).")

        master_ph_boxes: Dict[Tuple[str, str], Tuple[int, int, int, int]] = {}
        for mf in sorted(n for n in names if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml$", n)):
            mr = ET.fromstring(zf.read(mf))
            for msp in mr.iter(f"{P}sp"):
                mph = msp.find(f".//{P}ph")
                mxf = msp.find(f".//{A}xfrm")
                if mph is not None and mxf is not None:
                    moff, mext = mxf.find(f"{A}off"), mxf.find(f"{A}ext")
                    if moff is not None and mext is not None:
                        master_ph_boxes[(mph.attrib.get("type", "body").lower(), mph.attrib.get("idx", "0"))] = (
                            int(moff.attrib.get("x", 0)),
                            int(moff.attrib.get("y", 0)),
                            int(mext.attrib.get("cx", 0)),
                            int(mext.attrib.get("cy", 0)),
                        )

        layout_name_map: Dict[str, str] = {}
        layout_ph_boxes: Dict[str, Dict[Tuple[str, str], Tuple[int, int, int, int]]] = {}
        for lf in sorted(n for n in names if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n)):
            lr = ET.fromstring(zf.read(lf))
            csld = lr.find(f"{P}cSld")
            layout_name_map[lf] = csld.attrib.get("name", Path(lf).name) if csld is not None else Path(lf).name
            ph_map: Dict[Tuple[str, str], Tuple[int, int, int, int]] = {}
            for lsp in lr.iter(f"{P}sp"):
                lph = lsp.find(f".//{P}ph")
                lxf = lsp.find(f".//{A}xfrm")
                if lph is not None and lxf is not None:
                    loff, lext = lxf.find(f"{A}off"), lxf.find(f"{A}ext")
                    if loff is not None and lext is not None:
                        ph_map[(lph.attrib.get("type", "body").lower(), lph.attrib.get("idx", "0"))] = (
                            int(loff.attrib.get("x", 0)),
                            int(loff.attrib.get("y", 0)),
                            int(lext.attrib.get("cx", 0)),
                            int(lext.attrib.get("cy", 0)),
                        )
            layout_ph_boxes[lf] = ph_map

        slide_files = sorted(
            (n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        metrics["slide_count"] = len(slide_files)

        for s_idx, sf in enumerate(slide_files, 1):
            s_num = re.findall(r"\d+", sf)[-1]
            rel_file = f"ppt/slides/_rels/slide{s_num}.xml.rels"
            rels_map: Dict[str, str] = {}
            has_layout = False
            has_notes = False
            s_layout_name = ""
            s_layout_file = ""
            if rel_file in names:
                for rel in ET.fromstring(zf.read(rel_file)):
                    rid, rtype, tgt = rel.attrib.get("Id", ""), rel.attrib.get("Type", ""), rel.attrib.get("Target", "")
                    rels_map[rid] = tgt
                    if rtype.endswith("/slideLayout"):
                        has_layout = True
                        s_layout_file = tgt.replace("../", "ppt/")
                        s_layout_name = layout_name_map.get(s_layout_file, Path(tgt).name)
                    if rtype.endswith("/notesSlide"):
                        has_notes = True
            if has_notes:
                metrics["slides_with_notes"] += 1
            if not has_layout:
                errors.append(f"{sf}: missing slideLayout relationship.")
            else:
                metrics["inherited_layouts"].append(s_layout_name)
                if has_real_tmpl and tmpl_layout_names and s_layout_name not in tmpl_layout_names:
                    errors.append(f"{sf}: slideLayout {s_layout_name!r} not in template layouts {sorted(tmpl_layout_names)}.")

            sr = ET.fromstring(zf.read(sf))
            collidable: List[Tuple[str, Tuple[int, int, int, int]]] = []

            for sp in sr.iter(f"{P}sp"):
                cnv = sp.find(f".//{P}cNvPr")
                sp_name = str(cnv.attrib.get("name", "") if cnv is not None else "")
                ph = sp.find(f".//{P}ph")
                ph_type = ph.attrib.get("type", "body").lower() if ph is not None else ""
                is_title = ph_type in {"title", "ctrtitle"} or ("title" in sp_name.lower() and "subtitle" not in sp_name.lower())

                txt_paras = ["".join(t.text or "" for t in p_el.iter(f"{A}t")) for p_el in sp.findall(f".//{A}p")]
                full_txt = "\n".join(txt_paras).strip()

                if ph is not None and ph_type not in {"ftr", "dt", "sldnum"} and not full_txt:
                    metrics["unused_placeholder_count"] += 1
                    errors.append(f"{sf}: empty unpopulated placeholder left on slide (type={ph_type or 'body'}).")

                xfrm = sp.find(f".//{A}xfrm")
                box_tuple: Optional[Tuple[int, int, int, int]] = None
                if xfrm is not None:
                    off, ext = xfrm.find(f"{A}off"), xfrm.find(f"{A}ext")
                    if off is not None and ext is not None:
                        box_tuple = (
                            int(off.attrib.get("x", 0)),
                            int(off.attrib.get("y", 0)),
                            int(ext.attrib.get("cx", 0)),
                            int(ext.attrib.get("cy", 0)),
                        )
                elif ph is not None:
                    pi = ph.attrib.get("idx", "0")
                    if s_layout_file in layout_ph_boxes:
                        box_tuple = layout_ph_boxes[s_layout_file].get((ph_type, pi))
                        if box_tuple is None:
                            box_tuple = next((vb for (kt, _), vb in layout_ph_boxes[s_layout_file].items() if kt == ph_type), None)
                    if box_tuple is None:
                        box_tuple = master_ph_boxes.get((ph_type, pi))
                        if box_tuple is None:
                            box_tuple = next((vb for (kt, _), vb in master_ph_boxes.items() if kt == ph_type), None)

                if box_tuple is not None:
                    x, y, cx, cy = box_tuple
                    if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                        errors.append(f"{sf}: shape {sp_name!r} overflows slide canvas.")
                    if cx > 0 and cy > 0 and full_txt and (cx * cy) < int(slide_area * 0.85):
                        collidable.append((sp_name or ph_type or "shape", box_tuple))
                    if is_title and s_idx > 1:
                        content_title_boxes.append((s_idx, x, y))

                run_pts: List[float] = []
                for rpr in sp.iter(f"{A}rPr"):
                    if "sz" in rpr.attrib:
                        sz_val = int(rpr.attrib["sz"])
                        min_sz_seen = sz_val if min_sz_seen is None else min(min_sz_seen, sz_val)
                        run_pts.append(sz_val / 100.0)
                        if sz_val < 1200:
                            errors.append(f"{sf}: crushed font size {sz_val/100:.1f} pt (< 12 pt floor).")
                    lat = rpr.find(f"{A}latin")
                    if lat is not None and lat.attrib.get("typeface"):
                        (title_fonts if is_title else body_fonts).add(lat.attrib["typeface"])

                if box_tuple is not None and full_txt and box_tuple[3] > 0:
                    max_pt = max(run_pts) if run_pts else 15.0
                    est_h = _estimate_text_height_emu([p for p in txt_paras if p.strip()] or [full_txt], box_tuple[2], max_pt, space_after_pt=4.0)
                    if est_h > int(box_tuple[3] * 1.18):
                        errors.append(f"{sf}: text overflows box {sp_name or ph_type!r} vertically (est {est_h/12700:.0f}pt > {box_tuple[3]/12700:.0f}pt).")

            for pic in sr.iter(f"{P}pic"):
                metrics["embedded_picture_count"] += 1
                xfrm, blip = pic.find(f".//{A}xfrm"), pic.find(f".//{A}blip")
                if xfrm is None or blip is None:
                    continue
                off, ext = xfrm.find(f"{A}off"), xfrm.find(f"{A}ext")
                rid = blip.attrib.get(f"{R}embed")
                if ext is None or not rid or rid not in rels_map:
                    continue
                cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                if off is not None:
                    x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                    if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                        errors.append(f"{sf}: picture overflows slide canvas.")
                    if cx > 0 and cy > 0 and (cx * cy) < int(slide_area * 0.85):
                        collidable.append(("picture", (x, y, cx, cy)))
                media_rel = rels_map[rid].replace("../", "ppt/")
                if media_rel in names and cx > 0 and cy > 0:
                    dims = _image_dims_bytes(zf.read(media_rel))
                    if dims and dims[1] > 0:
                        dist = abs((cx / cy) - (dims[0] / dims[1])) / (dims[0] / dims[1])
                        if dist > 0.05:
                            errors.append(f"{sf}: image {media_rel} aspect distorted by {dist*100:.1f}% (> 5%).")

            for gf in sr.iter(f"{P}graphicFrame"):
                if gf.find(f".//{A}tbl") is not None:
                    metrics["table_count"] += 1
                    xfrm = gf.find(f"{P}xfrm") or gf.find(f".//{A}xfrm")
                    if xfrm is not None:
                        off, ext = xfrm.find(f"{A}off"), xfrm.find(f"{A}ext")
                        if off is not None and ext is not None:
                            x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                            cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                            if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                                errors.append(f"{sf}: table overflows slide canvas.")
                            if cx > 0 and cy > 0:
                                collidable.append(("table", (x, y, cx, cy)))

            for i in range(len(collidable)):
                n1, b1 = collidable[i]
                for j in range(i + 1, len(collidable)):
                    n2, b2 = collidable[j]
                    if _boxes_overlap(b1, b2):
                        errors.append(f"{sf}: 2D shape overlap between {n1!r} and {n2!r}.")

    if len(title_fonts) > 1:
        errors.append(f"Inconsistent title font families across slides: {sorted(title_fonts)}")
    if len(body_fonts) > 1:
        warnings.append(f"Multiple body font families across slides: {sorted(body_fonts)}")
    if len(content_title_boxes) >= 2:
        xs = [t[1] for t in content_title_boxes]
        ys = [t[2] for t in content_title_boxes]
        if max(xs) - min(xs) > 182880 or max(ys) - min(ys) > 182880:
            errors.append(f"Inconsistent title box position across slides 2..N (dx={max(xs)-min(xs)}, dy={max(ys)-min(ys)} EMU > 182880).")

    metrics["title_fonts"] = sorted(title_fonts)
    metrics["body_fonts"] = sorted(body_fonts)
    metrics["min_font_pt"] = (min_sz_seen / 100.0) if min_sz_seen is not None else None
    return errors, warnings, metrics


def _try_render_preview(pptx_path: Path, expected_slides: int) -> Dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {
            "rendered": False,
            "pdf_page_count": 0,
            "page_count_match": None,
            "png_pages": [],
            "pdf_fonts": [],
            "blank_pages": [],
            "reason": "LibreOffice (soffice) not installed; logged honestly without fabricating previews.",
        }
    proc = subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(pptx_path.parent), str(pptx_path)],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    pdf_out = pptx_path.parent / f"{pptx_path.stem}.pdf"
    if proc.returncode != 0 or not pdf_out.is_file() or pdf_out.stat().st_size == 0:
        return {
            "rendered": False,
            "pdf_page_count": 0,
            "page_count_match": False,
            "png_pages": [],
            "pdf_fonts": [],
            "blank_pages": [],
            "reason": f"soffice render failed rc={proc.returncode}",
        }

    png_pages: List[str] = []
    pdf_fonts: Set[str] = set()
    pdf_pages = 0
    pdir = pptx_path.parent / "slide_previews"
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        pdir.mkdir(parents=True, exist_ok=True)
        p2 = subprocess.run([pdftoppm, "-png", "-r", "140", str(pdf_out), str(pdir / "slide")], capture_output=True, text=True, timeout=90, check=False)
        if p2.returncode == 0:
            png_pages = [str(p) for p in sorted(pdir.glob("slide-*.png"))]
            pdf_pages = len(png_pages)
    if importlib.util.find_spec("fitz") is not None or importlib.util.find_spec("pymupdf") is not None:
        try:
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
            doc = fitz.open(str(pdf_out))
            pdf_pages = len(doc)
            for pg in doc:
                for finfo in pg.get_fonts():
                    if len(finfo) > 3 and finfo[3]:
                        pdf_fonts.add(str(finfo[3]))
            if not png_pages:
                pdir.mkdir(parents=True, exist_ok=True)
                for i, pg in enumerate(doc, 1):
                    out_png = pdir / f"slide-{i:02d}.png"
                    pg.get_pixmap(dpi=140).save(str(out_png))
                    png_pages.append(str(out_png))
            doc.close()
        except Exception:
            pass

    pdffonts_bin = shutil.which("pdffonts")
    if pdffonts_bin and not pdf_fonts:
        try:
            pf = subprocess.run([pdffonts_bin, str(pdf_out)], capture_output=True, text=True, timeout=30, check=False)
            for line in pf.stdout.splitlines()[2:]:
                parts = line.split()
                if parts:
                    pdf_fonts.add(parts[0])
        except Exception:
            pass

    blank_pages: List[str] = []
    contact_sheet_path: Optional[str] = None
    if png_pages and importlib.util.find_spec("PIL") is not None:
        try:
            from PIL import Image, ImageDraw  # type: ignore

            tiles = []
            for p_str in png_pages:
                im_p = Image.open(p_str).convert("RGB")
                extrema = im_p.convert("L").getextrema()
                if extrema and (extrema[1] - extrema[0]) < 8:
                    blank_pages.append(Path(p_str).name)
                th = im_p.copy()
                th.thumbnail((360, 220))
                tiles.append((Path(p_str).name, th))
            if tiles:
                cols = 3 if len(tiles) >= 3 else len(tiles)
                rows_n = (len(tiles) + cols - 1) // cols
                tw = max(t.width for _, t in tiles)
                th_h = max(t.height for _, t in tiles)
                cs_dir = pptx_path.parent.parent / "work" / "ppt"
                cs_dir.mkdir(parents=True, exist_ok=True)
                cs_path = cs_dir / "deck_contact_sheet.png"
                sheet = Image.new("RGB", (cols * (tw + 16) + 16, rows_n * (th_h + 30) + 16), (241, 245, 249))
                dr = ImageDraw.Draw(sheet)
                for idx_t, (nm, tile) in enumerate(tiles):
                    r_i, c_i = divmod(idx_t, cols)
                    x0 = 16 + c_i * (tw + 16)
                    y0 = 16 + r_i * (th_h + 30)
                    sheet.paste(tile, (x0, y0 + 18))
                    dr.text((x0, y0 + 2), nm, fill=(30, 41, 59))
                sheet.save(cs_path)
                contact_sheet_path = str(cs_path)
        except Exception:
            pass

    return {
        "rendered": True,
        "pdf_path": str(pdf_out),
        "pdf_page_count": pdf_pages,
        "page_count_match": (pdf_pages == expected_slides) if pdf_pages > 0 else None,
        "png_pages": png_pages,
        "pdf_fonts": sorted(pdf_fonts),
        "blank_pages": blank_pages,
        "contact_sheet": contact_sheet_path,
    }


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


def _sync_result_json(
    result_path: Path,
    reg: Dict[str, Any],
    slides: List[Dict[str, Any]],
    out_pptx: Path,
    rep: Dict[str, Any],
    ckeys: Set[str],
) -> None:
    res: Dict[str, Any] = {}
    if result_path.is_file():
        try:
            res = json.loads(result_path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            res = {}

    tmpl = reg.get("template") or {}
    layouts = rep.get("inherited_layouts") or []
    evidence_map = [
        {
            "slide_no": i,
            "role": s.get("role") or "content",
            "claim_title": s.get("claim_title") or s.get("title"),
            "layout_name": layouts[i - 1] if i - 1 < len(layouts) else None,
            "paper_anchors": s.get("paper_anchors") or [],
            "figure_table_refs": s.get("figure_table_refs") or s.get("figure_refs") or [],
        }
        for i, s in enumerate(slides, 1)
    ]

    unc = res.get("uncertainty")
    if not isinstance(unc, list):
        unc = [str(unc)] if unc else []
    rv = rep.get("render_preview") or {}
    if not rv.get("rendered"):
        msg = f"PDF/PNG preview skipped: {rv.get('reason', 'soffice unavailable')}"
        if msg not in unc:
            unc.append(msg)
    fa = reg.get("font_availability") or {}
    if fa.get("missing"):
        fmsg = f"Theme fonts missing locally (possible render substitution): {fa['missing']}"
        if fmsg not in unc:
            unc.append(fmsg)

    sources = res.get("sources")
    if not isinstance(sources, list) or not sources:
        sources = [{"file": sf} for sf in (reg.get("source_files") or [])]

    updates: Dict[str, Any] = {
        "case_id": res.get("case_id") or reg.get("case_id") or "",
        "status": res.get("status") or ("success" if rep.get("passed") else "partial"),
        "pptx_path": str(out_pptx),
        "slide_count": rep.get("slide_count"),
        "slide_evidence_map": evidence_map,
        "template_inheritance": {
            "template_file": tmpl.get("file"),
            "backend": rep.get("pptx_backend"),
            "inherited_layouts": layouts,
            "unused_placeholder_count": rep.get("unused_placeholder_count", 0),
        },
        "layout_audit": {
            "passed": rep.get("passed"),
            "error_count": rep.get("error_count"),
            "warning_count": rep.get("warning_count"),
            "min_font_pt": rep.get("min_font_pt"),
            "title_fonts": rep.get("title_fonts"),
            "body_fonts": rep.get("body_fonts"),
            "embedded_picture_count": rep.get("embedded_picture_count"),
            "table_count": rep.get("table_count"),
            "slides_with_notes": rep.get("slides_with_notes"),
        },
        "render_verification": rv,
        "font_availability": fa,
        "sources": sources,
        "uncertainty": unc,
        "change_records": res.get("change_records") or [
            f"Built {rep.get('slide_count')}-slide editable deck via {rep.get('pptx_backend')} with OOXML & provenance audit."
        ],
    }

    # v4 merge-safe sync: only populate MISSING keys; NEVER overwrite custom agent-authored fields
    for k, v in updates.items():
        if k not in res or res[k] is None or res[k] == "":
            res[k] = v
    if isinstance(res.get("result"), dict):
        for k, v in updates.items():
            if (k in res["result"] and (res["result"][k] is None or res["result"][k] == "")) or (k in ckeys and k not in res["result"]):
                res["result"][k] = v

    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_md_report(
    md_path: Path, reg: Dict[str, Any], slides: List[Dict[str, Any]], out_pptx: Path, rep: Dict[str, Any]
) -> None:
    tmpl = reg.get("template") or {}
    rv = rep.get("render_preview") or {}
    lines = [
        f"# Paper-to-Slides Evidence & Render Report (`{reg.get('case_id', '')}`)",
        "",
        "## 1. Deck, Template & Render Summary",
        f"- Output PPTX: `{out_pptx}` (backend: `{rep.get('pptx_backend')}`)",
        f"- Template: `{tmpl.get('file')}` | Slide size: `{tmpl.get('slide_size')}`",
        f"- Audit Status: `passed={rep.get('passed')}` | `errors={rep.get('error_count')}` | `warnings={rep.get('warning_count')}`",
        f"- Slides: `{rep.get('slide_count')}` | Notes: `{rep.get('slides_with_notes')}` | Pictures: `{rep.get('embedded_picture_count')}` | Tables: `{rep.get('table_count')}`",
        f"- Fonts: `title_fonts={rep.get('title_fonts')}`, `body_fonts={rep.get('body_fonts')}`, `min_font_pt={rep.get('min_font_pt')}`",
        f"- Missing Local Theme Fonts: `{(reg.get('font_availability') or {}).get('missing', [])}`",
        f"- Render Parity: `rendered={rv.get('rendered')}`, `pdf_pages={rv.get('pdf_page_count')}`, `pdf_fonts={rv.get('pdf_fonts')}`",
        "",
        "## 2. Slide-by-Slide Page-to-Paper Evidence Map",
    ]
    layouts = rep.get("inherited_layouts") or []
    for i, s in enumerate(slides, 1):
        lname = layouts[i - 1] if i - 1 < len(layouts) else "N/A"
        lines.append(
            f"- Slide {i} (`{s.get('role', 'content')}` / layout=`{lname}`): **{s.get('claim_title') or s.get('title')}** "
            f"| anchors=`{s.get('paper_anchors', [])}` | refs=`{s.get('figure_table_refs') or s.get('figure_refs') or []}`"
        )
    if rep.get("errors"):
        lines += ["", "## 3. Errors", *(f"- {e}" for e in rep["errors"])]
    if rep.get("warnings"):
        lines += ["", "## 4. Warnings", *(f"- {w}" for w in rep["warnings"])]

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _check_result_json(result_path: Path, exp_cid: str, ckeys: Set[str]) -> List[str]:
    errs: List[str] = []
    if not result_path.is_file():
        return [f"result.json not found at {result_path}"]
    try:
        res = json.loads(result_path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        return [f"Invalid result.json: {exc}"]
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    got_cid = res.get("case_id") or inner.get("case_id")
    if not got_cid:
        errs.append("result.json missing 'case_id'")
    elif exp_cid and str(got_cid) != str(exp_cid):
        errs.append(f"case_id mismatch: '{got_cid}' != '{exp_cid}'")
    missing_ck = sorted(k for k in ckeys if k not in res and k not in inner)
    if missing_ck:
        errs.append(f"result.json missing output_contract fields: {missing_ck}")
    for req in ("status", "sources", "uncertainty"):
        if req not in res and req not in inner:
            errs.append(f"result.json missing required Harbor field '{req}'")
    return errs


def verify_and_build(
    registry_path: Path,
    plan_path: Path,
    out_pptx: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    template_path: Optional[Path] = None,
    sync_result: bool = False,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    reg = json.loads(registry_path.read_text(encoding="utf-8"))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    slides = plan.get("slides") if isinstance(plan, dict) else (plan if isinstance(plan, list) else [])
    plan_dict = plan if isinstance(plan, dict) else {"slides": slides}
    if not slides:
        errors.append("slide_plan.json contains 0 slides.")

    constraints = reg.get("constraints") or {}
    rule = constraints.get("slide_count_rule") or {}
    if isinstance(rule.get("exact_slides"), int) and len(slides) != rule["exact_slides"]:
        errors.append(f"Slide count {len(slides)} violates exact_slides={rule['exact_slides']}.")
    if isinstance(rule.get("min_slides"), int) and len(slides) < rule["min_slides"]:
        errors.append(f"Slide count {len(slides)} is below min_slides={rule['min_slides']}.")
    if isinstance(rule.get("max_slides"), int) and len(slides) > rule["max_slides"]:
        errors.append(f"Slide count {len(slides)} exceeds max_slides={rule['max_slides']}.")

    known_figs = {f["norm_id"]: f for f in (reg.get("figures_and_tables") or [])}
    valid_anchors = {b["anchor"] for b in (reg.get("blocks") or [])}
    tmpl_info = reg.get("template") or ((reg.get("templates") or [{}])[0] if reg.get("templates") else {})
    tpl_path = template_path or (Path(tmpl_info["path"]) if tmpl_info.get("path") and Path(str(tmpl_info["path"])).is_file() else None)
    has_real_tmpl = bool(tpl_path and tpl_path.is_file())

    total_note_words = 0
    for idx, sl in enumerate(slides, 1):
        role = str(sl.get("role") or "").lower().strip()
        title = str(sl.get("claim_title") or sl.get("title") or "").strip()
        bullets = [str(b).strip() for b in (sl.get("bullets") or sl.get("left_bullets") or []) if str(b).strip()]
        right_bullets = [str(b).strip() for b in (sl.get("right_bullets") or []) if str(b).strip()]
        all_bullets = bullets + right_bullets
        notes = str(sl.get("speaker_notes") or "").strip()
        declared_refs = [str(r).strip() for r in (sl.get("figure_table_refs") or sl.get("figure_refs") or []) if str(r).strip()]
        inline_refs = [m.group(1) or m.group(2) for m in FIG_TAB_RE.finditer(f"{title} " + " ".join(all_bullets))]
        all_refs = declared_refs + inline_refs
        anchors = [str(a).strip() for a in (sl.get("paper_anchors") or []) if str(a).strip()]

        if not title:
            errors.append(f"Slide #{idx} missing claim_title.")
        if not anchors:
            errors.append(f"Slide #{idx} missing paper_anchors provenance.")
        elif valid_anchors:
            bad_a = [a for a in anchors if a not in valid_anchors]
            if bad_a:
                warnings.append(f"Slide #{idx} anchor(s) {bad_a} not in block IDs; verify manual reference.")

        schematic_cited: List[str] = []
        empirical_cited: List[str] = []
        for r in all_refs:
            nr = _norm_ref(r)
            if known_figs and nr not in known_figs:
                errors.append(f"Slide #{idx} references unregistered/fabricated Figure/Table ID: '{r}'")
            elif nr in known_figs:
                if known_figs[nr].get("is_schematic_not_data"):
                    schematic_cited.append(r)
                else:
                    empirical_cited.append(r)

        if schematic_cited and not empirical_cited:
            if role == "results" or EMPIRICAL_TITLE_RE.search(title):
                errors.append(
                    f"Slide #{idx} frames empirical results but cites ONLY schematic figure(s) {sorted(set(schematic_cited))}; "
                    "never present schematics as quantitative evidence."
                )
            elif re.search(r"accuracy|yield|p\s*<|%", " ".join(all_bullets), re.I):
                warnings.append(
                    f"Slide #{idx} cites schematic {sorted(set(schematic_cited))} alongside quantitative bullets; verify distinction."
                )
        elif schematic_cited and re.search(r"results?|accuracy|yield|p\s*<|%", " ".join(all_bullets), re.I):
            warnings.append(
                f"Slide #{idx} mixes schematic {sorted(set(schematic_cited))} with quantitative bullets; label schematic clearly."
            )

        if len(all_bullets) > 5:
            warnings.append(f"Slide #{idx} has {len(all_bullets)} bullets (>5); risk of textbox overflow.")
        for b in all_bullets:
            if len(b) > 140:
                warnings.append(f"Slide #{idx} bullet exceeds 140 chars; trim to concise phrase.")

        if not notes or len(notes) < 20:
            errors.append(f"Slide #{idx} missing substantive speaker_notes (>= 20 chars).")
        else:
            total_note_words += len(notes.split()) + len(CJK_RE.findall(notes))
            if all_bullets and _token_jaccard(notes, " ".join(all_bullets)) > 0.85:
                errors.append(f"Slide #{idx} speaker_notes copy-pastes slide bullets (Jaccard > 0.85).")

    dur_min = constraints.get("duration_minutes")
    if isinstance(dur_min, int) and dur_min > 0 and slides:
        est_min = max(total_note_words / 135.0, len(slides) * 0.8)
        if total_note_words > 0 and est_min > dur_min * 1.8:
            warnings.append(f"Speaking pace check: ~{est_min:.1f} min estimated notes vs {dur_min} min target duration.")

    backend, build_errs, build_warns = _build_pptx(slides, out_pptx, tpl_path, tmpl_info, plan_dict)
    errors.extend(build_errs)
    warnings.extend(build_warns)

    geom_metrics: Dict[str, Any] = {
        "slide_count": 0,
        "embedded_picture_count": 0,
        "table_count": 0,
        "slides_with_notes": 0,
        "unused_placeholder_count": 0,
        "inherited_layouts": [],
        "title_fonts": [],
        "body_fonts": [],
        "min_font_pt": None,
    }
    if not out_pptx.is_file() or out_pptx.stat().st_size == 0:
        errors.append(f"Failed to generate valid editable .pptx at {out_pptx}")
    else:
        g_errs, g_warns, geom_metrics = _audit_ooxml_geometry(out_pptx, tmpl_info, has_real_tmpl, backend)
        errors.extend(g_errs)
        warnings.extend(g_warns)

    render_info = _try_render_preview(out_pptx, geom_metrics["slide_count"] or len(slides)) if out_pptx.is_file() else {
        "rendered": False, "pdf_page_count": 0, "page_count_match": None, "png_pages": [], "pdf_fonts": [], "blank_pages": [], "reason": "pptx not built"
    }
    if render_info.get("rendered"):
        if render_info.get("page_count_match") is False:
            errors.append(f"PDF page count ({render_info.get('pdf_page_count')}) != PPTX slide count ({geom_metrics['slide_count']}).")
        if render_info.get("blank_pages"):
            warnings.append(f"Nearly blank rendered PNG previews: {render_info['blank_pages']}")
    else:
        warnings.append(f"Render preview skipped honestly: {render_info.get('reason')}")

    case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
    ckeys = _extract_contract_keys(case_data) | set(reg.get("output_contract_keys") or [])
    exp_cid = str(reg.get("case_id") or case_data.get("case_id") or case_data.get("id") or "")

    rep: Dict[str, Any] = {
        "passed": len(errors) == 0,
        "pptx_path": str(out_pptx),
        "pptx_backend": backend,
        **geom_metrics,
        "render_preview": render_info,
        "checked_contract_keys": sorted(ckeys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }

    if result_path:
        if sync_result:
            _sync_result_json(result_path, reg, slides, out_pptx, rep, ckeys)
        r_errs = _check_result_json(result_path, exp_cid, ckeys)
        errors.extend(r_errs)
        rep["errors"] = errors
        rep["error_count"] = len(errors)
        rep["passed"] = len(errors) == 0

    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & verify editable academic PPTX (v3) with OOXML & provenance audit.")
    parser.add_argument("--registry", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--out-pptx", required=True)
    parser.add_argument("--template", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-report", default=None)
    parser.add_argument("--md-report-out", default=None)
    parser.add_argument("--sync-result", action="store_true")
    args = parser.parse_args()

    rep = verify_and_build(
        Path(args.registry),
        Path(args.plan),
        Path(args.out_pptx),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.template) if args.template else None,
        sync_result=args.sync_result,
    )
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out_report:
        Path(args.out_report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_report).write_text(payload + "\n", encoding="utf-8")
    if args.md_report_out:
        reg = json.loads(Path(args.registry).read_text(encoding="utf-8"))
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        slides = plan.get("slides") if isinstance(plan, dict) else (plan if isinstance(plan, list) else [])
        _write_md_report(Path(args.md_report_out), reg, slides, Path(args.out_pptx), rep)
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
