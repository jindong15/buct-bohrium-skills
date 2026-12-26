#!/usr/bin/env python3
"""
adapt_and_audit_deck.py — v3 Template-Inheriting Deck Adapter & OOXML Batch Auditor
for ppt-template-layout-adapt (ppt-710fbc72).

Capabilities:
  - Never silently replaces a real .pptx template with a blank synthetic deck.
  - Safely clears sample slides (including p14:sectionLst references) & removes unused placeholders.
  - True placeholder-type matching (TITLE/CENTER_TITLE, SUBTITLE, BODY/OBJECT/PICTURE, FOOTER, SLIDE_NUMBER, DATE).
  - Supports single-column, two-column text/figure/table, multi-figure tiling, and native editable PowerPoint tables.
  - Pairs Latin + CJK (a:ea) fonts, checks WCAG contrast, and prevents text-box overflow without crushing < 12 pt.
  - Audits template inheritance, slide_size parity, 2D shape overlap, canvas bounds, text-box overflow,
    title position/font consistency across 2..N, image aspect distortion (<= 5%), provenance, notes,
    constraints, and LibreOffice PDF/PNG render parity.
  - Optionally syncs verified metrics into result.json (--sync-result) and writes adaptation_report.md.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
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
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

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
    l1 = _rel_luminance(fg_hex)
    l2 = _rel_luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _pick_contrast_color(bg_hex: str, preferred_hex: Optional[str], min_ratio: float = 4.5) -> str:
    if preferred_hex and _contrast_ratio(preferred_hex, bg_hex) >= min_ratio:
        return preferred_hex
    dark_cand = "#1A1A1A"
    light_cand = "#FFFFFF"
    return dark_cand if _contrast_ratio(dark_cand, bg_hex) >= _contrast_ratio(light_cand, bg_hex) else light_cand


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
        est_h = _estimate_text_height_emu(paragraphs, box_w_emu, pt, space_after_pt)
        if est_h <= int(box_h_emu * 1.05):
            return pt, False
        pt = max(floor_pt, pt - 1.0)
    est_floor = _estimate_text_height_emu(paragraphs, box_w_emu, floor_pt, space_after_pt)
    return floor_pt, est_floor > int(box_h_emu * 1.15)


def _resolve_font_pair(tmpl: Dict[str, Any], is_major: bool) -> Tuple[str, str]:
    tf = tmpl.get("theme_fonts") or {}
    latin = tf.get("major_latin" if is_major else "minor_latin") or "Calibri"
    ea = tf.get("major_ea" if is_major else "minor_ea") or tf.get("minor_ea") or tf.get("major_ea") or "Microsoft YaHei"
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
        rid = prs.slides._sldIdLst[0].rId
        prs.part.drop_rel(rid)
        del prs.slides._sldIdLst[0]
    # Remove any dangling p14:sectionLst slide references so PowerPoint/LibreOffice stay happy
    for sec_lst in prs.element.findall(f".//{P14}sectionLst"):
        parent = sec_lst.getparent()
        if parent is not None:
            parent.remove(sec_lst)


def _ph_type_str(ph: Any) -> str:
    ph_el = ph._element.find(f".//{P}ph")
    if ph_el is not None and ph_el.attrib.get("type"):
        return ph_el.attrib["type"].lower()
    raw = str(getattr(ph.placeholder_format, "type", "")).lower()
    for k in ("ctrtitle", "title", "subtitle", "ftr", "dt", "sldnum", "pic", "tbl", "chart", "obj", "body"):
        if k in raw.replace("_", ""):
            return k
    return "body"


def _remove_unused_placeholders(sl: Any, used_elements: Set[Any]) -> None:
    preserve_types = {"ftr", "dt", "sldnum"}
    for ph in list(sl.placeholders):
        if ph._element in used_elements:
            continue
        ptype = _ph_type_str(ph)
        if ptype in preserve_types:
            continue
        txt = (ph.text or "").strip() if getattr(ph, "has_text_frame", False) else ""
        if not txt:
            parent = ph._element.getparent()
            if parent is not None:
                parent.remove(ph._element)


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
            cap_box.name = f"Caption_{i+1}"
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
    bg_hex: str,
    fg_hex: str,
    sh: int,
) -> None:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.util import Emu, Pt  # type: ignore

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
        cap_box.text_frame.paragraphs[0].text = cap
        _style_text_frame(cap_box.text_frame, [cap], minor_lat, minor_ea, 12.0, fg_hex, bold=False, space_after_pt=1.0)
        for p in cap_box.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(12)


def _add_kpi_strip(sl: Any, kpis: List[Dict[str, Any]], bx: int, by: int, bw: int, bh: int, major_lat: str, major_ea: str, minor_lat: str, minor_ea: str, accent_hex: str, body_fg: str, muted_fg: str) -> None:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Emu, Pt  # type: ignore

    cards = [k for k in kpis if isinstance(k, dict)][:4]
    if not cards:
        return
    gap = int(bw * 0.025)
    cw = int((bw - gap * (len(cards) - 1)) / len(cards))
    ar, ag, ab = _hex_to_rgb(accent_hex)
    for i, card in enumerate(cards):
        cx = bx + i * (cw + gap)
        box = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(cx), Emu(by), Emu(cw), Emu(bh))
        box.name = f"KPICard_{i+1}"
        box.fill.solid(); box.fill.fore_color.rgb = RGBColor(246, 248, 252)
        box.line.color.rgb = RGBColor(218, 224, 233); box.line.width = Pt(0.75)
        bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(cx), Emu(by), Emu(cw), Emu(int(bh * 0.07)))
        bar.name = f"KPIBar_{i+1}"
        bar.fill.solid(); bar.fill.fore_color.rgb = RGBColor(ar, ag, ab); bar.line.fill.background()
        tf = box.text_frame; tf.word_wrap = True; tf.clear()
        p0 = tf.paragraphs[0]; p0.alignment = PP_ALIGN.CENTER
        r0 = p0.add_run(); r0.text = str(card.get("value") or ""); r0.font.name = major_lat; r0.font.size = Pt(24); r0.font.bold = True; r0.font.color.rgb = RGBColor(ar, ag, ab); _set_run_ea_font(r0._r, major_ea)
        p1 = tf.add_paragraph(); p1.alignment = PP_ALIGN.CENTER
        r1 = p1.add_run(); r1.text = str(card.get("label") or ""); r1.font.name = minor_lat; r1.font.size = Pt(13); r1.font.bold = True; r1.font.color.rgb = RGBColor(*_hex_to_rgb(body_fg)); _set_run_ea_font(r1._r, minor_ea)
        if card.get("anchor"):
            p2 = tf.add_paragraph(); p2.alignment = PP_ALIGN.CENTER
            r2 = p2.add_run(); r2.text = str(card["anchor"]); r2.font.name = minor_lat; r2.font.size = Pt(12); r2.font.color.rgb = RGBColor(*_hex_to_rgb(muted_fg)); _set_run_ea_font(r2._r, minor_ea)


def _add_two_column_cards(sl: Any, left_title: str, left_b: List[str], right_title: str, right_b: List[str], bx: int, by: int, bw: int, bh: int, major_lat: str, major_ea: str, minor_lat: str, minor_ea: str, accent1: str, accent2: str, body_fg: str) -> List[str]:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.util import Emu, Pt  # type: ignore

    warns: List[str] = []
    gap = int(bw * 0.035)
    cw = int((bw - gap) / 2)
    hdr_h = int(bh * 0.13)
    for cname, cx, ctitle, cbullets, chex in (("LeftCard", bx, left_title, left_b, accent1), ("RightCard", bx + cw + gap, right_title, right_b, accent2)):
        bg = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(cx), Emu(by), Emu(cw), Emu(bh))
        bg.name = cname; bg.fill.solid(); bg.fill.fore_color.rgb = RGBColor(248, 250, 253)
        bg.line.color.rgb = RGBColor(218, 224, 233); bg.line.width = Pt(0.75)
        bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(cx), Emu(by), Emu(cw), Emu(max(int(bh * 0.018), 36000)))
        bar.name = f"{cname}_Bar"; bar.fill.solid(); bar.fill.fore_color.rgb = RGBColor(*_hex_to_rgb(chex)); bar.line.fill.background()
        if ctitle:
            tb_h = sl.shapes.add_textbox(Emu(cx + int(cw * 0.05)), Emu(by + int(bh * 0.04)), Emu(int(cw * 0.90)), Emu(hdr_h))
            tb_h.name = f"{cname}_Header"  # avoid matching 'title' in geometry consistency audit
            _style_text_frame(tb_h.text_frame, [ctitle], major_lat, major_ea, 16.0, chex, bold=True, space_after_pt=2.0)
        body_top = by + (hdr_h + int(bh * 0.05) if ctitle else int(bh * 0.05))
        body_h = max(int(bh * 0.5), (by + bh) - body_top - int(bh * 0.04))
        tb_b = sl.shapes.add_textbox(Emu(cx + int(cw * 0.05)), Emu(body_top), Emu(int(cw * 0.90)), Emu(body_h))
        tb_b.name = f"{cname}_Body"
        wm = _populate_text_box(tb_b, cbullets, cx + int(cw * 0.05), body_top, int(cw * 0.90), body_h, minor_lat, minor_ea, 14.5, body_fg, move_box=True)
        if wm:
            warns.append(f"{cname}: {wm}")
    return warns


def _add_academic_three_line_table(sl: Any, table_spec: Dict[str, Any], vx: int, vy: int, vw: int, vh: int, lat: str, ea: str, theme_colors: Dict[str, str], fg_hex: str, sh: int) -> None:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
    from pptx.util import Emu  # type: ignore

    headers = [str(h) for h in (table_spec.get("headers") or [])]
    rows = [[str(c) for c in r] for r in (table_spec.get("rows") or []) if isinstance(r, (list, tuple))]
    if not headers:
        return
    cap = str(table_spec.get("caption") or "").strip()
    cap_h = int(sh * 0.055) if cap else 0
    th = max(int(sh * 0.18), vh - cap_h - int(sh * 0.015))
    tbl = sl.shapes.add_table(len(rows) + 1, len(headers), Emu(vx), Emu(vy), Emu(vw), Emu(th)).table
    accent = theme_colors.get("accent1") or "#1E3A5F"
    hdr_fg = _pick_contrast_color(accent, "#FFFFFF", 4.5)

    def _borders(cell: Any, top: Optional[str] = None, bot: Optional[str] = None, w: int = 12700) -> None:
        tcPr = cell._tc.get_or_add_tcPr()
        for side, col in (("lnL", None), ("lnR", None), ("lnT", top), ("lnB", bot)):
            for old in list(tcPr.findall(f"{{http://schemas.openxmlformats.org/drawingml/2006/main}}{side}")):
                tcPr.remove(old)
            ln = OxmlElement(f"a:{side}"); ln.set("w", str(w))
            if col is None:
                ln.append(OxmlElement("a:noFill"))
            else:
                sf = OxmlElement("a:solidFill"); sc = OxmlElement("a:srgbClr"); sc.set("val", col.lstrip("#").upper()); sf.append(sc); ln.append(sf)
            tcPr.append(ln)

    num_re = re.compile(r"^[-+]?\d+(?:\.\d+)?(?:\s*(?:±|\+/-)\s*\d+(?:\.\d+)?)?\s*[%x×]?$")
    for ci, ht in enumerate(headers):
        cell = tbl.cell(0, ci); cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor(*_hex_to_rgb(accent))
        _borders(cell, top=accent, bot=accent, w=19050)
        _style_text_frame(cell.text_frame, [ht], lat, ea, 12.5, hdr_fg, bold=True, space_after_pt=0.0)
        cell.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    for ri, rdata in enumerate(rows, 1):
        is_last = (ri == len(rows))
        for ci in range(len(headers)):
            val = rdata[ci] if ci < len(rdata) else ""
            cell = tbl.cell(ri, ci); cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor(246, 248, 252) if ri % 2 == 0 else RGBColor(255, 255, 255)
            _borders(cell, top=None, bot=("#1E293B" if is_last else None), w=19050 if is_last else 6350)
            _style_text_frame(cell.text_frame, [val], lat, ea, 12.0, fg_hex, space_after_pt=0.0)
            if ci > 0 and num_re.match(val.strip()):
                cell.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
    if cap:
        cb = sl.shapes.add_textbox(Emu(vx), Emu(vy + th + int(sh * 0.01)), Emu(vw), Emu(cap_h))
        cb.name = "TableCaption"
        _style_text_frame(cb.text_frame, [cap], lat, ea, 12.0, "#475569", space_after_pt=0.0)


def _write_adapted_ooxml(slides: List[Dict[str, Any]], profile: Dict[str, Any], plan: Dict[str, Any], out_pptx: Path) -> str:
    tmpl = profile.get("template") or {}
    sz = tmpl.get("slide_size") or {"width_emu": 12192000, "height_emu": 6858000}
    sw, sh = int(sz["width_emu"]), int(sz["height_emu"])
    major_lat, major_ea = _resolve_font_pair(tmpl, True)
    minor_lat, minor_ea = _resolve_font_pair(tmpl, False)
    n = max(1, len(slides))
    footer_text = str(plan.get("footer_text") or "").strip()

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
            f'<p:presentation xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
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
            f'<p:sldMaster xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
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
            f'<p:sldLayout xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}" type="obj">'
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
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<a:theme xmlns:a="{NS_A}" name="Adapted">'
            f'<a:themeElements><a:fontScheme name="Adapted"><a:majorFont><a:latin typeface="{sax.escape(major_lat)}"/><a:ea typeface="{sax.escape(major_ea)}"/></a:majorFont>'
            f'<a:minorFont><a:latin typeface="{sax.escape(minor_lat)}"/><a:ea typeface="{sax.escape(minor_ea)}"/></a:minorFont></a:fontScheme></a:themeElements></a:theme>',
        )

        mx = int(sw * 0.06)
        mw = sw - 2 * mx
        ty, th = int(sh * 0.06), int(sh * 0.13)
        by, bh = int(sh * 0.22), int(sh * 0.66)

        for idx, s in enumerate(slides, 1):
            title = sax.escape(str(s.get("claim_title") or s.get("title") or f"Slide {idx}"))
            bullets = [str(b) for b in (s.get("bullets") or s.get("left_bullets") or [""])]
            paras = "".join(
                f'<a:p><a:r><a:rPr lang="en-US" sz="1600"><a:latin typeface="{sax.escape(minor_lat)}"/><a:ea typeface="{sax.escape(minor_ea)}"/></a:rPr><a:t>{sax.escape(b)}</a:t></a:r></a:p>'
                for b in bullets
            )
            ftr_sp = ""
            if footer_text and idx > 1:
                ftr_sp = (
                    '<p:sp><p:nvSpPr><p:cNvPr id="4" name="Footer"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                    f'<p:spPr><a:xfrm><a:off x="{mx}" y="{int(sh*0.92)}"/><a:ext cx="{mw}" cy="{int(sh*0.05)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                    f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"><a:latin typeface="{sax.escape(minor_lat)}"/><a:ea typeface="{sax.escape(minor_ea)}"/></a:rPr><a:t>{sax.escape(footer_text)} | {idx}/{n}</a:t></a:r></a:p></p:txBody></p:sp>'
                )
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<p:sld xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
                '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{mx}" y="{ty}"/><a:ext cx="{mw}" cy="{th}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2400" b="1"><a:latin typeface="{sax.escape(major_lat)}"/><a:ea typeface="{sax.escape(major_ea)}"/></a:rPr><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{mx}" y="{by}"/><a:ext cx="{mw}" cy="{bh}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{paras}</p:txBody></p:sp>'
                f"{ftr_sp}</p:spTree></p:cSld></p:sld>"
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
                f'<p:notes xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
                '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>{notes}</a:t></a:r></a:p></p:txBody></p:sp>'
                "</p:spTree></p:cSld></p:notes>"
            )
            zf.writestr(f"ppt/notesSlides/notesSlide{idx}.xml", notes_xml)
    return "stdlib_ooxml"


def _boxes_overlap(b1: Tuple[int, int, int, int], b2: Tuple[int, int, int, int], tol_emu: int = 36000) -> bool:
    x1, y1, cx1, cy1 = b1
    x2, y2, cx2, cy2 = b2
    ox = min(x1 + cx1, x2 + cx2) - max(x1, x2)
    oy = min(y1 + cy1, y2 + cy2) - max(y1, y2)
    return ox > tol_emu and oy > tol_emu


def audit_pptx_ooxml(
    pptx_path: Path,
    profile: Dict[str, Any],
    plan: Dict[str, Any],
    result_path: Path,
    backend_used: Optional[str] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not pptx_path.is_file() or pptx_path.stat().st_size == 0:
        return {"passed": False, "error_count": 1, "warning_count": 0, "errors": [f"Missing or empty pptx: {pptx_path}"], "warnings": []}

    tmpl = profile.get("template") or {}
    tmpl_sz = tmpl.get("slide_size") or {}
    tmpl_layout_names = {l.get("name", "") for l in (tmpl.get("layouts") or []) if l.get("name")}
    tmpl_has_file = bool(tmpl.get("path") and Path(str(tmpl["path"])).is_file())

    if tmpl_has_file and backend_used == "stdlib_ooxml":
        errors.append("Real template file exists, but stdlib_ooxml synthetic fallback was used instead of python-pptx template inheritance.")

    title_fonts: Set[str] = set()
    body_fonts: Set[str] = set()
    content_title_boxes: List[Tuple[int, int, int]] = []
    min_sz_seen: Optional[int] = None
    slide_count = 0
    embedded_pics = 0
    table_count = 0
    notes_count = 0
    inherited_layouts: List[str] = []
    unused_placeholder_count = 0

    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = set(zf.namelist())
        if "ppt/presentation.xml" not in names:
            errors.append("Invalid PPTX archive: missing ppt/presentation.xml")
            return {"passed": False, "error_count": len(errors), "warning_count": 0, "errors": errors, "warnings": warnings}

        pr = ET.fromstring(zf.read("ppt/presentation.xml"))
        ssz = pr.find(f"{P}sldSz")
        sw = int(ssz.attrib.get("cx", 12192000)) if ssz is not None else 12192000
        sh = int(ssz.attrib.get("cy", 6858000)) if ssz is not None else 6858000

        if tmpl_sz.get("width_emu") and tmpl_sz.get("height_emu"):
            if abs(sw - int(tmpl_sz["width_emu"])) > 1000 or abs(sh - int(tmpl_sz["height_emu"])) > 1000:
                errors.append(
                    f"Output slide_size ({sw}x{sh}) does not match template slide_size ({tmpl_sz['width_emu']}x{tmpl_sz['height_emu']})."
                )

        master_ph_boxes: Dict[Tuple[str, str], Tuple[int, int, int, int]] = {}
        for mf in sorted(n for n in names if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml$", n)):
            mr = ET.fromstring(zf.read(mf))
            for msp in mr.iter(f"{P}sp"):
                mph = msp.find(f".//{P}ph")
                mxf = msp.find(f".//{A}xfrm")
                if mph is not None and mxf is not None:
                    moff, mext = mxf.find(f"{A}off"), mxf.find(f"{A}ext")
                    if moff is not None and mext is not None:
                        pt = mph.attrib.get("type", "body").lower()
                        pi = mph.attrib.get("idx", "0")
                        master_ph_boxes[(pt, pi)] = (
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
                        pt = lph.attrib.get("type", "body").lower()
                        pi = lph.attrib.get("idx", "0")
                        ph_map[(pt, pi)] = (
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
        slide_count = len(slide_files)
        if slide_count == 0:
            errors.append("PPTX contains zero slides.")

        rule = (profile.get("constraints") or {}).get("slide_count_rule") or {}
        ex_s = rule.get("exact_slides")
        min_s = rule.get("min_slides")
        max_s = rule.get("max_slides") or profile.get("slide_limit")
        if isinstance(ex_s, int) and slide_count != ex_s:
            errors.append(f"Slide count {slide_count} violates exact_slides={ex_s}.")
        if isinstance(min_s, int) and slide_count < min_s:
            errors.append(f"Slide count {slide_count} is below min_slides={min_s}.")
        if isinstance(max_s, int) and slide_count > max_s:
            errors.append(f"Slide count {slide_count} exceeds max/slide_limit={max_s}.")

        slide_area = max(1, sw * sh)

        for s_idx, sf in enumerate(slide_files, 1):
            s_num = re.findall(r"\d+", sf)[-1]
            rel_file = f"ppt/slides/_rels/slide{s_num}.xml.rels"
            rels_map: Dict[str, str] = {}
            has_layout = False
            has_notes = False
            s_layout_name = ""
            s_layout_file = ""
            if rel_file in names:
                rr = ET.fromstring(zf.read(rel_file))
                for rel in rr:
                    rid = rel.attrib.get("Id", "")
                    rtype = rel.attrib.get("Type", "")
                    tgt = rel.attrib.get("Target", "")
                    rels_map[rid] = tgt
                    if rtype.endswith("/slideLayout"):
                        has_layout = True
                        s_layout_file = tgt.replace("../", "ppt/")
                        s_layout_name = layout_name_map.get(s_layout_file, Path(tgt).name)
                    if rtype.endswith("/notesSlide"):
                        has_notes = True
            if not has_layout:
                errors.append(f"{sf}: missing template slideLayout relationship.")
            else:
                inherited_layouts.append(s_layout_name)
                if tmpl_layout_names and s_layout_name not in tmpl_layout_names:
                    errors.append(f"{sf}: slideLayout {s_layout_name!r} is not from template layouts {sorted(tmpl_layout_names)}.")
            if has_notes:
                notes_count += 1

            sr = ET.fromstring(zf.read(sf))
            collidable_boxes: List[Tuple[str, Tuple[int, int, int, int]]] = []

            for sp in sr.iter(f"{P}sp"):
                cnv = sp.find(f".//{P}cNvPr")
                sp_name = str(cnv.attrib.get("name", "") if cnv is not None else "")
                ph = sp.find(f".//{P}ph")
                ph_type = ph.attrib.get("type", "body").lower() if ph is not None else ""
                is_title = ph_type in {"title", "ctrtitle"} or ("title" in sp_name.lower() and "subtitle" not in sp_name.lower())

                txt_paras = []
                for p_el in sp.findall(f".//{A}p"):
                    txt_paras.append("".join(t.text or "" for t in p_el.iter(f"{A}t")))
                full_txt = "\n".join(txt_paras).strip()

                if ph is not None and ph_type not in {"ftr", "dt", "sldnum"} and not full_txt:
                    unused_placeholder_count += 1
                    errors.append(f"{sf}: empty unpopulated placeholder left on slide (type={ph_type or 'body'}).")

                xfrm = sp.find(f".//{A}xfrm")
                box_tuple: Optional[Tuple[int, int, int, int]] = None
                if xfrm is not None:
                    off, ext = xfrm.find(f"{A}off"), xfrm.find(f"{A}ext")
                    if off is not None and ext is not None:
                        x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                        cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                        box_tuple = (x, y, cx, cy)
                elif ph is not None:
                    pi = ph.attrib.get("idx", "0")
                    if s_layout_file in layout_ph_boxes:
                        box_tuple = layout_ph_boxes[s_layout_file].get((ph_type, pi))
                        if box_tuple is None:
                            for (k_pt, _), v_box in layout_ph_boxes[s_layout_file].items():
                                if k_pt == ph_type:
                                    box_tuple = v_box
                                    break
                    if box_tuple is None:
                        box_tuple = master_ph_boxes.get((ph_type, pi))
                        if box_tuple is None:
                            for (k_pt, _), v_box in master_ph_boxes.items():
                                if k_pt == ph_type:
                                    box_tuple = v_box
                                    break

                if box_tuple is not None:
                    x, y, cx, cy = box_tuple
                    if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                        errors.append(f"{sf}: shape {sp_name!r} overflows slide canvas ({x}+{cx}>{sw} or {y}+{cy}>{sh}).")
                    if cx > 0 and cy > 0 and full_txt and (cx * cy) < int(slide_area * 0.85):
                        collidable_boxes.append((sp_name or ph_type or "shape", box_tuple))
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
                max_run_pt = max(run_pts) if run_pts else 15.0

                # Text-box vertical overflow check on populated boxes with explicit geometry
                if box_tuple is not None and full_txt and box_tuple[3] > 0:
                    est_h = _estimate_text_height_emu(
                        [p for p in txt_paras if p.strip()] or [full_txt], box_tuple[2], max_run_pt, space_after_pt=4.0
                    )
                    if est_h > int(box_tuple[3] * 1.18):
                        errors.append(
                            f"{sf}: text overflows box {sp_name or ph_type!r} vertically "
                            f"(estimated {est_h/12700:.0f}pt > box {box_tuple[3]/12700:.0f}pt at {max_run_pt:.1f}pt)."
                        )

            for pic in sr.iter(f"{P}pic"):
                embedded_pics += 1
                xfrm = pic.find(f".//{A}xfrm")
                blip = pic.find(f".//{A}blip")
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
                        collidable_boxes.append(("picture", (x, y, cx, cy)))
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

            for gf in sr.iter(f"{P}graphicFrame"):
                if gf.find(f".//{A}tbl") is not None:
                    table_count += 1
                    xfrm = gf.find(f"{P}xfrm") or gf.find(f".//{A}xfrm")
                    if xfrm is not None:
                        off, ext = xfrm.find(f"{A}off"), xfrm.find(f"{A}ext")
                        if off is not None and ext is not None:
                            x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                            cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                            if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                                errors.append(f"{sf}: table overflows slide canvas.")
                            if cx > 0 and cy > 0:
                                collidable_boxes.append(("table", (x, y, cx, cy)))

            for i in range(len(collidable_boxes)):
                n1, b1 = collidable_boxes[i]
                for j in range(i + 1, len(collidable_boxes)):
                    n2, b2 = collidable_boxes[j]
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
            errors.append(
                f"Inconsistent title box position across non-cover slides 2..N (dx={max(xs)-min(xs)}, dy={max(ys)-min(ys)} EMU > 182880)."
            )

    # Audit plan provenance, notes uniqueness, paper anchors & speaking pace
    reg_norm = {
        _norm_ref(x): x
        for x in (profile.get("registered_figures") or []) + (profile.get("registered_tables") or [])
    }
    total_note_words = 0
    for idx, s in enumerate(plan.get("slides") or [], 1):
        bullets = [str(b) for b in (s.get("bullets") or s.get("left_bullets") or [])] + [str(b) for b in (s.get("right_bullets") or [])]
        if len(bullets) > 6:
            warnings.append(f"Slide {idx} has {len(bullets)} bullets (> 6 dense slide).")
        notes = str(s.get("speaker_notes") or "").strip()
        if not notes:
            warnings.append(f"Slide {idx} is missing speaker_notes.")
        else:
            total_note_words += len(notes.split()) + len(CJK_RE.findall(notes))
            if bullets and _token_jaccard(notes, " ".join(bullets)) > 0.85:
                errors.append(f"Slide {idx} speaker_notes copy-pasted verbatim from slide bullets.")
        if not s.get("paper_anchors"):
            warnings.append(f"Slide {idx} is missing explicit paper_anchors provenance.")
        if reg_norm:
            refs = list(s.get("figure_refs") or s.get("figure_table_refs") or [])
            refs += [m.group(1) or m.group(2) for m in FIG_TAB_RE.finditer(f"{s.get('claim_title','')} " + " ".join(bullets))]
            for ref in refs:
                if _norm_ref(str(ref)) not in reg_norm:
                    errors.append(f"Slide {idx} references unregistered Figure/Table: {ref!r}")

    dur_min = (profile.get("constraints") or {}).get("duration_minutes")
    if isinstance(dur_min, int) and dur_min > 0 and slide_count > 0:
        est_min = max(total_note_words / 135.0, slide_count * 0.8)
        if total_note_words > 0 and est_min > dur_min * 1.8:
            warnings.append(f"Speaking pace check: ~{est_min:.1f} min estimated notes vs {dur_min} min target duration.")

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
        "inherited_layouts": inherited_layouts,
        "unused_placeholder_count": unused_placeholder_count,
        "embedded_picture_count": embedded_pics,
        "table_count": table_count,
        "slides_with_notes": notes_count,
        "min_font_pt": (min_sz_seen / 100.0) if min_sz_seen is not None else None,
        "title_fonts": sorted(title_fonts),
        "body_fonts": sorted(body_fonts),
    }


def _render_pdf_and_pngs(pptx_path: Path, expected_slides: int) -> Dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {
            "pdf_rendered": False,
            "pdf_page_count": 0,
            "page_count_match": None,
            "png_pages": [],
            "pdf_fonts": [],
            "blank_pages": [],
            "reason": "soffice not installed in runtime environment",
        }
    proc = subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(pptx_path.parent), str(pptx_path)],
        capture_output=True,
        text=True,
        timeout=90,
    )
    pdf_path = pptx_path.parent / (pptx_path.stem + ".pdf")
    if proc.returncode != 0 or not pdf_path.is_file():
        return {
            "pdf_rendered": False,
            "pdf_page_count": 0,
            "page_count_match": False,
            "png_pages": [],
            "pdf_fonts": [],
            "blank_pages": [],
            "reason": f"soffice exit={proc.returncode}",
        }

    png_pages: List[str] = []
    pdf_fonts: Set[str] = set()
    pdf_pages = 0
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
            pdf_pages = len(png_pages)
    if importlib.util.find_spec("fitz") is not None:
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(pdf_path))
            pdf_pages = len(doc)
            for pg in doc:
                for f_info in pg.get_fonts():
                    if len(f_info) > 3 and f_info[3]:
                        pdf_fonts.add(str(f_info[3]))
            if not png_pages:
                preview_dir.mkdir(parents=True, exist_ok=True)
                for i, pg in enumerate(doc, 1):
                    pix = pg.get_pixmap(dpi=140)
                    out_png = preview_dir / f"slide-{i:02d}.png"
                    pix.save(str(out_png))
                    png_pages.append(str(out_png))
        except Exception:
            pass

    pdffonts_bin = shutil.which("pdffonts")
    if pdffonts_bin and not pdf_fonts:
        try:
            pf = subprocess.run([pdffonts_bin, str(pdf_path)], capture_output=True, text=True, timeout=30)
            for line in pf.stdout.splitlines()[2:]:
                parts = line.split()
                if parts:
                    pdf_fonts.add(parts[0])
        except Exception:
            pass

    blank_pages: List[str] = []
    cs_path: Optional[str] = None
    if png_pages and importlib.util.find_spec("PIL") is not None:
        try:
            from PIL import Image, ImageDraw  # type: ignore

            tiles = []
            for p_str in png_pages:
                im = Image.open(p_str).convert("RGB")
                extrema = im.convert("L").getextrema()
                if extrema and (extrema[1] - extrema[0]) < 8:
                    blank_pages.append(Path(p_str).name)
                th = im.copy(); th.thumbnail((360, 220))
                tiles.append((Path(p_str).name, th))
            if tiles:
                cols = 3 if len(tiles) >= 3 else len(tiles)
                rows_n = (len(tiles) + cols - 1) // cols
                tw, th_h = max(t.width for _, t in tiles), max(t.height for _, t in tiles)
                cs_dir = pptx_path.parent.parent / "work" / "ppt"; cs_dir.mkdir(parents=True, exist_ok=True)
                cp = cs_dir / "deck_contact_sheet.png"
                sheet = Image.new("RGB", (cols * (tw + 16) + 16, rows_n * (th_h + 30) + 16), (241, 245, 249))
                dr = ImageDraw.Draw(sheet)
                for idx_t, (nm, tile) in enumerate(tiles):
                    ri, ci = divmod(idx_t, cols)
                    x0, y0 = 16 + ci * (tw + 16), 16 + ri * (th_h + 30)
                    sheet.paste(tile, (x0, y0 + 18)); dr.text((x0, y0 + 2), nm, fill=(30, 41, 59))
                sheet.save(cp); cs_path = str(cp)
        except Exception:
            pass

    return {
        "pdf_rendered": True,
        "contact_sheet": cs_path,
        "pdf_path": str(pdf_path),
        "pdf_page_count": pdf_pages,
        "page_count_match": (pdf_pages == expected_slides) if pdf_pages > 0 else None,
        "png_pages": png_pages,
        "pdf_fonts": sorted(pdf_fonts),
        "blank_pages": blank_pages,
    }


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
    pt, still_overflow = _choose_readable_font_pt(lines, bw, bh, target_pt=target_pt, floor_pt=12.0, space_after_pt=space_after_pt)
    _style_text_frame(shape.text_frame, lines, latin_font, ea_font, pt, fg_hex, bold=bold, space_after_pt=space_after_pt)
    if still_overflow:
        return f"Text may overflow box even at 12pt ({len(lines)} lines)."
    if pt < target_pt:
        return f"Stepped font down from {target_pt:.0f}pt to {pt:.0f}pt to avoid box overflow."
    return None


def adapt_and_audit(profile: Dict[str, Any], plan: Dict[str, Any], out_pptx: Path, result_path: Path) -> Dict[str, Any]:
    slides = plan.get("slides") or []
    tmpl = profile.get("template") or {}
    tmpl_path = tmpl.get("path")
    has_real_tmpl = bool(tmpl_path and Path(str(tmpl_path)).is_file())
    backend = "stdlib_ooxml"
    adapt_errors: List[str] = []
    adapt_warnings: List[str] = []

    if has_real_tmpl and importlib.util.find_spec("pptx") is not None:
        try:
            from pptx import Presentation  # type: ignore
            from pptx.util import Emu  # type: ignore

            prs = Presentation(str(tmpl_path))
            sw, sh = int(prs.slide_width), int(prs.slide_height)
            major_lat, major_ea = _resolve_font_pair(tmpl, True)
            minor_lat, minor_ea = _resolve_font_pair(tmpl, False)
            theme_colors = tmpl.get("theme_colors") or {}
            bg_hex = tmpl.get("master_background") or theme_colors.get("lt1") or "#FFFFFF"
            title_fg = _pick_contrast_color(bg_hex, theme_colors.get("dk1"), min_ratio=3.0)
            body_fg = _pick_contrast_color(bg_hex, theme_colors.get("dk1"), min_ratio=4.5)
            muted_fg = _pick_contrast_color(bg_hex, theme_colors.get("dk2"), min_ratio=4.5)

            _clear_template_slides(prs)

            mx, mw = int(sw * 0.06), int(sw * 0.88)
            footer_text = str(plan.get("footer_text") or "").strip()
            date_text = str(plan.get("date_text") or "").strip()
            hide_cover_ftr = bool(plan.get("hide_footer_on_cover", True))
            total_slides = len(slides)

            for idx_s, s in enumerate(slides):
                slide_no = idx_s + 1
                l_idx = min(int(s.get("layout_index", 0 if idx_s == 0 else 1)), max(0, len(prs.slide_layouts) - 1))
                sl = prs.slides.add_slide(prs.slide_layouts[l_idx])
                used_ph_elements: Set[Any] = set()

                by_type: Dict[str, List[Any]] = {}
                for ph in sl.placeholders:
                    by_type.setdefault(_ph_type_str(ph), []).append(ph)

                title_ph = (by_type.get("title") or by_type.get("ctrtitle") or [sl.shapes.title])[0]
                if title_ph is None:
                    title_ph = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.05)), Emu(mw), Emu(int(sh * 0.13)))
                    title_ph.name = "Title"
                else:
                    used_ph_elements.add(title_ph._element)
                title_txt = str(s.get("claim_title") or s.get("title") or f"Slide {slide_no}")
                t_bx, t_by = int(title_ph.left), int(title_ph.top)
                t_bw, t_bh = int(title_ph.width), int(title_ph.height)
                t_warn = _populate_text_box(
                    title_ph,
                    [title_txt],
                    t_bx,
                    t_by,
                    t_bw,
                    t_bh,
                    major_lat,
                    major_ea,
                    28.0 if idx_s == 0 else 24.0,
                    title_fg,
                    bold=True,
                    space_after_pt=2.0,
                    move_box=False,
                )
                if t_warn:
                    adapt_warnings.append(f"Slide {slide_no} title: {t_warn}")

                # Subtitle / cover metadata
                subtitle_lines: List[str] = []
                if s.get("subtitle"):
                    subtitle_lines.append(str(s["subtitle"]))
                for mk in ("authors", "affiliation", "date"):
                    if s.get(mk):
                        subtitle_lines.append(str(s[mk]))
                sub_ph = (by_type.get("subtitle") or [None])[0]
                if subtitle_lines:
                    if sub_ph is not None:
                        used_ph_elements.add(sub_ph._element)
                        sb_x, sb_y, sb_w, sb_h = int(sub_ph.left), int(sub_ph.top), int(sub_ph.width), int(sub_ph.height)
                        w_sub = _populate_text_box(sub_ph, subtitle_lines, sb_x, sb_y, sb_w, sb_h, minor_lat, minor_ea, 18.0, muted_fg, move_box=False)
                        if w_sub:
                            adapt_warnings.append(f"Slide {slide_no} subtitle: {w_sub}")

                # Footer / slide number / date placeholders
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

                # Gather body/figure/table content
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

                content_phs = [
                    ph for ph in sl.placeholders if _ph_type_str(ph) in {"body", "obj", "pic", "tbl", "chart"}
                ]
                # Fallback box if layout lacks body placeholders (e.g., cover with bullets or blank layout)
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
                        tb2 = sl.shapes.add_textbox(Emu(default_bx), Emu(by2), Emu(default_bw), Emu(bh2)); tb2.name = "KPIBullets"
                        wk = _populate_text_box(tb2, left_bullets, default_bx, by2, default_bw, bh2, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
                        if wk:
                            build_warnings.append(f"Slide {slide_no} kpi_bullets: {wk}")
                elif layout_style == "two_column_cards" and has_two_text_cols:
                    build_warnings.extend(f"Slide {slide_no} {w}" for w in _add_two_column_cards(sl, str(s.get("left_title") or ""), left_bullets, str(s.get("right_title") or ""), right_bullets, default_bx, default_by, default_bw, default_bh, major_lat, major_ea, minor_lat, minor_ea, accent1, accent2, body_fg))
                elif layout_style == "academic_table" and table_spec:
                    if left_bullets:
                        tbl_h = int(default_bh * 0.62)
                        _add_academic_three_line_table(sl, table_spec, default_bx, default_by, default_bw, tbl_h, minor_lat, minor_ea, theme_colors, body_fg, sh)
                        by2 = default_by + tbl_h + int(sh * 0.03); bh2 = max(int(sh * 0.16), default_bh - tbl_h - int(sh * 0.03))
                        tb2 = sl.shapes.add_textbox(Emu(default_bx), Emu(by2), Emu(default_bw), Emu(bh2)); tb2.name = "TableTakeaways"
                        wt = _populate_text_box(tb2, left_bullets, default_bx, by2, default_bw, bh2, minor_lat, minor_ea, 14.0, body_fg, move_box=True)
                        if wt:
                            build_warnings.append(f"Slide {slide_no} table_takeaways: {wt}")
                    else:
                        _add_academic_three_line_table(sl, table_spec, default_bx, default_by, default_bw, default_bh, minor_lat, minor_ea, theme_colors, body_fg, sh)
                elif layout_style == "figure_evidence" and valid_figs and left_bullets:
                    fw = int(default_bw * 0.57); tx = default_bx + fw + int(default_bw * 0.03); tw = default_bw - fw - int(default_bw * 0.03)
                    _embed_figures_in_box(sl, valid_figs, default_bx, default_by, fw, default_bh, minor_lat, minor_ea, muted_fg, sh)
                    tbr = sl.shapes.add_textbox(Emu(tx), Emu(default_by), Emu(tw), Emu(default_bh)); tbr.name = "FigureTakeaways"
                    wf = _populate_text_box(tbr, left_bullets, tx, default_by, tw, default_bh, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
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
                        adapt_warnings.append(f"Slide {slide_no} left_col: {wl}")
                    if wr:
                        adapt_warnings.append(f"Slide {slide_no} right_col: {wr}")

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
                        adapt_warnings.append(f"Slide {slide_no} body: {wl}")
                    if valid_figs:
                        _embed_figures_in_box(sl, valid_figs, vx, vy, vw, vh, minor_lat, minor_ea, muted_fg, sh)
                    elif table_spec:
                        _add_native_table(sl, table_spec, vx, vy, vw, vh, minor_lat, minor_ea, theme_colors, bg_hex, body_fg, sh)

                elif has_right_visual:
                    p0 = content_phs[0] if content_phs else None
                    vx, vy, vw, vh = (int(p0.left), int(p0.top), int(p0.width), int(p0.height)) if p0 else (default_bx, default_by, default_bw, default_bh)
                    if valid_figs:
                        _embed_figures_in_box(sl, valid_figs, vx, vy, vw, vh, minor_lat, minor_ea, muted_fg, sh)
                    elif table_spec:
                        _add_native_table(sl, table_spec, vx, vy, vw, vh, minor_lat, minor_ea, theme_colors, bg_hex, body_fg, sh)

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
                    target_pt = 18.0 if idx_s == 0 else 16.0
                    wb = _populate_text_box(p0, left_bullets, bx, by, bw, bh, minor_lat, minor_ea, target_pt, body_fg, move_box=move)
                    if wb:
                        adapt_warnings.append(f"Slide {slide_no} body: {wb}")

                # Consistent footer fallback strip if template lacks footer placeholder
                if apply_ftr and ftr_ph is None:
                    ftr_y = int(sh * 0.935)
                    ftr_box = sl.shapes.add_textbox(Emu(mx), Emu(ftr_y), Emu(mw), Emu(int(sh * 0.045)))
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
            backend = "python-pptx"
        except Exception as exc:
            adapt_errors.append(f"python-pptx template adaptation failed: {exc}")
            backend = "failed_python_pptx"
    elif has_real_tmpl and importlib.util.find_spec("pptx") is None:
        adapt_errors.append("Real template file exists, but python-pptx is not installed to preserve template layouts.")
        backend = "missing_python_pptx"
    else:
        backend = _write_adapted_ooxml(slides, profile, plan, out_pptx)

    rep = audit_pptx_ooxml(out_pptx, profile, plan, result_path, backend_used=backend)
    if adapt_errors:
        rep["errors"] = adapt_errors + rep["errors"]
        rep["error_count"] = len(rep["errors"])
        rep["passed"] = False
    if adapt_warnings:
        rep["warnings"] = adapt_warnings + rep["warnings"]
        rep["warning_count"] = len(rep["warnings"])

    rep["pptx_backend"] = backend
    render_info = _render_pdf_and_pngs(out_pptx, rep.get("slide_count", len(slides))) if out_pptx.is_file() else {
        "pdf_rendered": False, "pdf_page_count": 0, "page_count_match": None, "png_pages": [], "pdf_fonts": [], "blank_pages": [], "reason": "pptx not built"
    }
    rep["render_verification"] = render_info
    rep["pdf_rendered"] = render_info["pdf_rendered"]
    rep["png_previews"] = render_info["png_pages"]

    if render_info.get("pdf_rendered"):
        if render_info.get("page_count_match") is False:
            rep["errors"].append(
                f"PDF render page count ({render_info.get('pdf_page_count')}) != PPTX slide count ({rep.get('slide_count')})."
            )
        if render_info.get("blank_pages"):
            rep["warnings"].append(f"Nearly blank rendered PNG previews detected: {render_info['blank_pages']}")
    else:
        rep["warnings"].append(f"Render preview skipped honestly: {render_info.get('reason')}")

    rep["error_count"] = len(rep["errors"])
    rep["warning_count"] = len(rep["warnings"])
    rep["passed"] = rep["error_count"] == 0
    return rep


def _build_change_log(profile: Dict[str, Any], rep: Dict[str, Any]) -> Dict[str, Any]:
    start = profile.get("starting_deck") or {}
    baseline = start.get("baseline_issues") or []
    return {
        "starting_deck_file": start.get("file"),
        "starting_deck_issues_detected": baseline,
        "post_adaptation_passed": rep.get("passed"),
        "post_adaptation_error_count": rep.get("error_count"),
        "post_adaptation_min_font_pt": rep.get("min_font_pt"),
        "post_adaptation_title_fonts": rep.get("title_fonts"),
        "unused_placeholders_remaining": rep.get("unused_placeholder_count", 0),
    }


def _sync_result_json(result_path: Path, profile: Dict[str, Any], plan: Dict[str, Any], out_pptx: Path, rep: Dict[str, Any]) -> None:
    res: Dict[str, Any] = {}
    if result_path.is_file():
        try:
            res = json.loads(result_path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            res = {}

    tmpl = profile.get("template") or {}
    slides = plan.get("slides") or []
    layout_map = [
        {
            "slide_no": i,
            "role": s.get("role") or "content",
            "layout_index": s.get("layout_index"),
            "inherited_layout": rep["inherited_layouts"][i - 1] if i - 1 < len(rep.get("inherited_layouts") or []) else None,
            "claim_title": s.get("claim_title") or s.get("title"),
        }
        for i, s in enumerate(slides, 1)
    ]
    evidence_map = [
        {
            "slide_no": i,
            "paper_anchors": s.get("paper_anchors") or [],
            "figure_refs": s.get("figure_refs") or s.get("figure_table_refs") or [],
        }
        for i, s in enumerate(slides, 1)
    ]

    summary = {
        "pptx_file": str(out_pptx),
        "slide_count": rep.get("slide_count"),
        "template_inheritance": {
            "template_file": tmpl.get("file"),
            "backend": rep.get("pptx_backend"),
            "inherited_layouts": rep.get("inherited_layouts"),
            "unused_placeholder_count": rep.get("unused_placeholder_count", 0),
        },
        "layout_mapping": layout_map,
        "slide_evidence_map": evidence_map,
        "batch_consistency": {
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
        "render_verification": rep.get("render_verification"),
        "before_after_changes": _build_change_log(profile, rep),
    }

    # v4 merge-safe sync: only populate missing keys; NEVER overwrite custom agent fields
    if not res.get("case_id") and profile.get("case_id"):
        res["case_id"] = profile["case_id"]
    for k, v in summary.items():
        if k not in res or res[k] is None or res[k] == "":
            res[k] = v
    if isinstance(res.get("result"), dict):
        for k, v in summary.items():
            if (k in res["result"] and (res["result"][k] is None or res["result"][k] == "")) or (k in (profile.get("contract_keys") or []) and k not in res["result"]):
                res["result"][k] = v

    unc = res.get("uncertainty")
    if not isinstance(unc, list):
        unc = [str(unc)] if unc else []
    rv = rep.get("render_verification") or {}
    if not rv.get("pdf_rendered"):
        msg = f"PDF/PNG preview skipped: {rv.get('reason', 'soffice unavailable')}"
        if msg not in unc:
            unc.append(msg)
    fa = profile.get("font_availability") or {}
    if fa.get("missing"):
        fmsg = f"Theme fonts missing locally (possible render substitution): {fa['missing']}"
        if fmsg not in unc:
            unc.append(fmsg)
    res["uncertainty"] = unc

    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_md_report(md_path: Path, profile: Dict[str, Any], plan: Dict[str, Any], out_pptx: Path, rep: Dict[str, Any]) -> None:
    tmpl = profile.get("template") or {}
    chg = _build_change_log(profile, rep)
    rv = rep.get("render_verification") or {}
    lines = [
        f"# Academic PPT Adaptation & Batch Consistency Report (`{profile.get('case_id', '')}`)",
        "",
        "## 1. Template Inheritance & Batch Summary",
        f"- Output PPTX: `{out_pptx}` (backend: `{rep.get('pptx_backend')}`)",
        f"- Source Template: `{tmpl.get('file')}` | Slide size: `{tmpl.get('slide_size')}`",
        f"- Audit Status: `passed={rep.get('passed')}` | `errors={rep.get('error_count')}` | `warnings={rep.get('warning_count')}`",
        f"- Slides: `{rep.get('slide_count')}` | Notes: `{rep.get('slides_with_notes')}` | Pictures: `{rep.get('embedded_picture_count')}` | Tables: `{rep.get('table_count')}`",
        f"- Fonts: `title_fonts={rep.get('title_fonts')}`, `body_fonts={rep.get('body_fonts')}`, `min_font_pt={rep.get('min_font_pt')}`",
        f"- Render Parity: `pdf_rendered={rv.get('pdf_rendered')}`, `pdf_pages={rv.get('pdf_page_count')}`, `pdf_fonts={rv.get('pdf_fonts')}`",
        "",
        "## 2. Before-vs-After Baseline Issues",
        f"- Starting Deck: `{chg.get('starting_deck_file')}`",
        f"- Baseline Issues Detected: `{chg.get('starting_deck_issues_detected')}`",
        f"- Unused Placeholders Remaining: `{chg.get('unused_placeholders_remaining')}`",
        "",
        "## 3. Slide-by-Slide Layout & Provenance Map",
    ]
    layouts = rep.get("inherited_layouts") or []
    for idx, s in enumerate(plan.get("slides") or [], 1):
        lname = layouts[idx - 1] if idx - 1 < len(layouts) else "N/A"
        lines.append(
            f"- Slide {idx} (`{s.get('role', 'content')}` / layout=`{lname}`): **{s.get('claim_title') or s.get('title')}** "
            f"| anchors=`{s.get('paper_anchors', [])}` | refs=`{s.get('figure_refs', [])}`"
        )
    if rep.get("errors"):
        lines += ["", "## 4. Errors", *(f"- {e}" for e in rep["errors"])]
    if rep.get("warnings"):
        lines += ["", "## 5. Warnings", *(f"- {w}" for w in rep["warnings"])]

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Adapt deck to template and run OOXML batch audit.")
    parser.add_argument("--profile", default="/app/work/ppt/template_profile.json")
    parser.add_argument("--plan", default="/app/work/ppt/adapt_plan.json")
    parser.add_argument("--out-pptx", default="/app/output/adapted_presentation.pptx")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report-out", default="/app/work/ppt/layout_audit.json")
    parser.add_argument("--md-report-out", default=None, help="Optional Markdown adaptation report path")
    parser.add_argument("--sync-result", action="store_true", help="Sync verified audit metrics back into result.json")
    args = parser.parse_args()

    profile = json.loads(Path(args.profile).read_text(encoding="utf-8", errors="replace"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8", errors="replace"))
    out_pptx = Path(args.out_pptx)
    res_path = Path(args.result)

    rep = adapt_and_audit(profile, plan, out_pptx, res_path)
    if args.sync_result:
        _sync_result_json(res_path, profile, plan, out_pptx, rep)
        res_check = audit_pptx_ooxml(out_pptx, profile, plan, res_path, backend_used=rep.get("pptx_backend"))
        for k in ("error_count", "passed", "errors"):
            if k == "errors":
                # Keep any python-pptx/render errors while refreshing OOXML + result.json errors
                extra = [e for e in rep["errors"] if "python-pptx" in e or "PDF render" in e]
                rep["errors"] = extra + [e for e in res_check["errors"] if e not in extra]
        rep["error_count"] = len(rep["errors"])
        rep["passed"] = rep["error_count"] == 0

    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.md_report_out:
        _write_md_report(Path(args.md_report_out), profile, plan, out_pptx, rep)

    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
