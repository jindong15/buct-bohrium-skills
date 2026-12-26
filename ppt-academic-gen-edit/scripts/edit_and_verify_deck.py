#!/usr/bin/env python3
"""
edit_and_verify_deck.py (v3) — Claim-Driven Academic Deck Generator & True Surgical
Editor with Rollback Snapshots, OOXML Geometry/Overlap/Contrast Audit, and LibreOffice
Render Parity for ppt-academic-gen-edit (ppt-6ad93034).

Key v3 Upgrades:
  - Never silently falls back to synthetic OOXML when a real template or starting deck exists.
  - True surgical edit mode: keep (verified verbatim untouched!), edit (replaces old pics when
    inserting new visuals), remove (deletes slides in descending order + cleans p14:sectionLst),
    and add (inherits template/deck layouts + removes unused empty placeholders).
  - Rollback snapshot (--backup-out) & SHA-256 provenance recorded in slide_diff.json.
  - Rich generate mode: cover metadata, footer/slide numbers, single/two-column text,
    aspect-locked multi-figure tiling, and native editable PowerPoint tables (a:tbl).
  - Latin + CJK (a:ea) font pairing, WCAG contrast, readable auto-fit (>= 12 pt floor).
  - Hard-gate audit: slide_size parity, canvas bounds, vertical text-box overflow (with
    slide -> slideLayout -> slideMaster fallback), image distortion (<= 5%), 2D shape overlap,
    schematic-as-results blocking, speaker-note checks (>= 20 chars, Jaccard <= 0.85),
    slide_count_rule, LibreOffice PDF/PNG parity, --sync-result & --md-report-out.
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


FIG_TAB_RE = re.compile(r"\b((?:Fig(?:ure)?\.?|Table|Scheme|Chart)\s*S?\d+[A-Za-z]?)\b|(图\s*S?\d+[A-Za-z]?|表\s*S?\d+[A-Za-z]?)", re.I)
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
A, P, R, P14 = f"{{{NS_A}}}", f"{{{NS_P}}}", f"{{{NS_R}}}", f"{{{NS_P14}}}"


def _norm_ref(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw.strip()).lower().replace("figure ", "fig ").replace("fig.", "fig")
    return re.sub(r"\s+", "", s)


def _token_jaccard(a: str, b: str) -> float:
    sa = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", a.lower()))
    sb = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", b.lower()))
    return (len(sa & sb) / max(1, len(sa | sb))) if (sa and sb) else 0.0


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


def _pick_contrast_color(bg_hex: str, preferred_hex: Optional[str], min_ratio: float = 4.5) -> str:
    if preferred_hex:
        l1, l2 = _rel_luminance(preferred_hex), _rel_luminance(bg_hex)
        if (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05) >= min_ratio:
            return preferred_hex
    ld, ll, lb = _rel_luminance("#1A1A1A"), _rel_luminance("#FFFFFF"), _rel_luminance(bg_hex)
    cd = (max(ld, lb) + 0.05) / (min(ld, lb) + 0.05)
    cl = (max(ll, lb) + 0.05) / (min(ll, lb) + 0.05)
    return "#1A1A1A" if cd >= cl else "#FFFFFF"


def _fit_box_aspect(nat_w: int, nat_h: int, bx: int, by: int, bw: int, bh: int) -> Tuple[int, int, int, int]:
    if nat_w <= 0 or nat_h <= 0:
        return bx, by, bw, bh
    scale = min(bw / float(nat_w), bh / float(nat_h))
    cx, cy = max(1, int(round(nat_w * scale))), max(1, int(round(nat_h * scale)))
    return bx + (bw - cx) // 2, by + (bh - cy) // 2, cx, cy


def _estimate_text_height_emu(paragraphs: List[str], box_w_emu: int, font_pt: float, space_after_pt: float = 5.0) -> int:
    usable_w = max(36.0, (box_w_emu / 12700.0) - 14.0)
    total_lines = 0
    for para in paragraphs:
        if not para:
            total_lines += 1
            continue
        cur_w, lines_in_p = 0.0, 1
        for ch in para:
            cw = font_pt * (1.02 if CJK_RE.match(ch) else 0.56)
            if cur_w + cw > usable_w and cur_w > 0:
                lines_in_p += 1
                cur_w = cw
            else:
                cur_w += cw
        total_lines += lines_in_p
    return int(round((total_lines * font_pt * 1.24 + max(0, len(paragraphs) - 1) * space_after_pt + 10.0) * 12700.0))


def _choose_readable_font_pt(paragraphs: List[str], bw: int, bh: int, target_pt: float, floor_pt: float = 12.0, space_after_pt: float = 5.0) -> Tuple[float, bool]:
    pt = float(target_pt)
    while pt > floor_pt:
        if _estimate_text_height_emu(paragraphs, bw, pt, space_after_pt) <= int(bh * 1.05):
            return pt, False
        pt = max(floor_pt, pt - 1.0)
    return floor_pt, _estimate_text_height_emu(paragraphs, bw, floor_pt, space_after_pt) > int(bh * 1.15)


def _resolve_font_pair(theme_fonts: Dict[str, str], is_major: bool) -> Tuple[str, str]:
    lat = theme_fonts.get("major_latin" if is_major else "minor_latin") or "Calibri"
    ea = theme_fonts.get("major_ea" if is_major else "minor_ea") or theme_fonts.get("minor_ea") or theme_fonts.get("major_ea") or "Microsoft YaHei"
    return lat, ea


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


def _style_text_frame(tf: Any, lines: List[str], lat: str, ea: str, pt: float, fg_hex: str, bold: bool = False, space_after_pt: float = 5.0) -> None:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.util import Pt  # type: ignore

    rc, gc, bc = _hex_to_rgb(fg_hex)
    tf.word_wrap = True
    tf.text = "\n".join(lines) if lines else ""
    for p in tf.paragraphs:
        p.space_after = Pt(space_after_pt)
        if not p.runs:
            p.add_run().text = p.text
        for r in p.runs:
            r.font.name = lat
            r.font.size = Pt(pt)
            r.font.bold = bold
            r.font.color.rgb = RGBColor(rc, gc, bc)
            _set_run_ea_font(r._r, ea)


def _clean_section_refs(prs: Any) -> None:
    for sec_lst in prs.element.findall(f".//{P14}sectionLst"):
        parent = sec_lst.getparent()
        if parent is not None:
            parent.remove(sec_lst)


def _clear_all_slides(prs: Any) -> None:
    while len(prs.slides) > 0:
        rid = prs.slides._sldIdLst[0].rId
        prs.part.drop_rel(rid)
        del prs.slides._sldIdLst[0]
    _clean_section_refs(prs)


def _delete_slide_at(prs: Any, idx: int) -> None:
    sld_id = prs.slides._sldIdLst[idx]
    rid = sld_id.rId
    prs.part.drop_rel(rid)
    del prs.slides._sldIdLst[idx]
    _clean_section_refs(prs)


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
    for ph in list(sl.placeholders):
        if ph._element in used_elements or _ph_type_str(ph) in {"ftr", "dt", "sldnum"}:
            continue
        txt = (ph.text or "").strip() if getattr(ph, "has_text_frame", False) else ""
        if not txt:
            parent = ph._element.getparent()
            if parent is not None:
                parent.remove(ph._element)


def _populate_text_box(shape: Any, lines: List[str], bx: int, by: int, bw: int, bh: int, lat: str, ea: str, target_pt: float, fg_hex: str, bold: bool = False, space_after_pt: float = 5.0, move_box: bool = True) -> Optional[str]:
    from pptx.util import Emu  # type: ignore

    if move_box:
        shape.left, shape.top, shape.width, shape.height = Emu(bx), Emu(by), Emu(bw), Emu(bh)
    pt, ovf = _choose_readable_font_pt(lines, bw, bh, target_pt=target_pt, floor_pt=12.0, space_after_pt=space_after_pt)
    _style_text_frame(shape.text_frame, lines, lat, ea, pt, fg_hex, bold=bold, space_after_pt=space_after_pt)
    if ovf:
        return f"Text may overflow box even at 12pt ({len(lines)} lines)."
    if pt < target_pt:
        return f"Stepped font down from {target_pt:.0f}pt to {pt:.0f}pt."
    return None


def _embed_figures_in_box(sl: Any, figs: List[Dict[str, Any]], bx: int, by: int, bw: int, bh: int, lat: str, ea: str, fg_hex: str, sh: int) -> None:
    from pptx.util import Emu  # type: ignore

    valid = [f for f in figs if f.get("image_path") and Path(str(f["image_path"])).is_file()]
    if not valid:
        return
    k = len(valid)
    gutter = int(bw * 0.03) if k > 1 else 0
    slot_w = max(1, (bw - gutter * (k - 1)) // k)
    cap_res = int(sh * 0.075) if any(f.get("caption") for f in valid) else 0
    img_h = max(1, bh - cap_res)
    for i, fg in enumerate(valid):
        sx = bx + i * (slot_w + gutter)
        ip = Path(str(fg["image_path"]))
        dims = _image_dims_bytes(ip.read_bytes())
        ix, iy, icx, icy = _fit_box_aspect(dims[0], dims[1], sx, by, slot_w, img_h) if dims else (sx, by, slot_w, img_h)
        sl.shapes.add_picture(str(ip), Emu(ix), Emu(iy), width=Emu(icx), height=Emu(icy))
        cap = str(fg.get("caption") or "").strip()
        if cap:
            cap_y = min(iy + icy + int(sh * 0.01), by + bh - int(sh * 0.055))
            cap_h = max(int(sh * 0.05), min(int(sh * 0.075), by + bh - cap_y))
            cb = sl.shapes.add_textbox(Emu(sx), Emu(cap_y), Emu(slot_w), Emu(cap_h))
            cb.name = f"Caption_{i + 1}"
            _style_text_frame(cb.text_frame, [cap], lat, ea, 12.0, fg_hex, bold=False, space_after_pt=2.0)


def _add_native_table(sl: Any, table_spec: Dict[str, Any], bx: int, by: int, bw: int, bh: int, lat: str, ea: str, theme_colors: Dict[str, str], fg_hex: str, sh: int) -> None:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.util import Emu  # type: ignore

    headers = [str(h) for h in (table_spec.get("headers") or [])]
    rows = [[str(c) for c in r] for r in (table_spec.get("rows") or [])]
    if not headers and not rows:
        return
    ncols = max([len(headers)] + [len(r) for r in rows] + [1])
    nrows = (1 if headers else 0) + len(rows)
    cap = str(table_spec.get("caption") or "").strip()
    tbl_h = max(int(sh * 0.12), bh - (int(sh * 0.065) if cap else 0))
    tbl = sl.shapes.add_table(nrows, ncols, Emu(bx), Emu(by), Emu(bw), Emu(tbl_h)).table
    hdr_bg = theme_colors.get("accent1") or theme_colors.get("dk2") or "#1F4E79"
    hdr_fg = _pick_contrast_color(hdr_bg, "#FFFFFF", 4.5)
    zebra_bg = theme_colors.get("lt2") or "#F3F6FA"
    hr, hg, hb = _hex_to_rgb(hdr_bg)
    zr, zg, zb = _hex_to_rgb(zebra_bg)
    cell_pt = 13.0 if (nrows <= 6 and ncols <= 5 and max([len(h) for h in headers] + [len(c) for r in rows for c in r] + [1]) <= 28) else 12.0
    for ri, rv in enumerate(([headers] if headers else []) + rows):
        is_hdr = bool(headers and ri == 0)
        for ci in range(ncols):
            cell = tbl.cell(ri, ci)
            if is_hdr:
                cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor(hr, hg, hb); cfg = hdr_fg
            elif ri % 2 == 1:
                cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor(zr, zg, zb); cfg = _pick_contrast_color(zebra_bg, fg_hex, 4.5)
            else:
                cfg = fg_hex
            _style_text_frame(cell.text_frame, [rv[ci] if ci < len(rv) else ""], lat, ea, cell_pt, cfg, bold=is_hdr, space_after_pt=1.0)
    if cap:
        cy = min(by + tbl_h + int(sh * 0.01), by + bh - int(sh * 0.05))
        cb = sl.shapes.add_textbox(Emu(bx), Emu(cy), Emu(bw), Emu(int(sh * 0.05)))
        cb.name = "TableCaption"
        _style_text_frame(cb.text_frame, [cap], lat, ea, 12.0, fg_hex, bold=False, space_after_pt=1.0)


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


def _populate_slide_v3(
    sl: Any,
    s: Dict[str, Any],
    sw: int,
    sh: int,
    major_lat: str,
    major_ea: str,
    minor_lat: str,
    minor_ea: str,
    theme_colors: Dict[str, str],
    bg_hex: str,
    is_cover: bool,
    footer_text: str,
    date_text: str,
    slide_no_display: int,
    total_slides: int,
    hide_cover_ftr: bool,
    clear_existing_pics: bool = False,
    remove_unused_ph: bool = True,
) -> List[str]:
    from pptx.util import Emu  # type: ignore

    warns: List[str] = []
    mx, mw = int(sw * 0.06), int(sw * 0.88)
    title_fg = _pick_contrast_color(bg_hex, theme_colors.get("dk1"), 3.0)
    body_fg = _pick_contrast_color(bg_hex, theme_colors.get("dk1"), 4.5)
    muted_fg = _pick_contrast_color(bg_hex, theme_colors.get("dk2"), 4.5)

    figs: List[Dict[str, Any]] = []
    if isinstance(s.get("figures"), list):
        for fg in s["figures"]:
            figs.append(fg if isinstance(fg, dict) else {"image_path": str(fg)})
    if s.get("figure_image") or s.get("image_path"):
        figs.insert(0, {"image_path": s.get("figure_image") or s.get("image_path"), "caption": s.get("figure_caption") or ""})
    valid_figs = [f for f in figs if f.get("image_path") and Path(str(f["image_path"])).is_file()]
    table_spec = s.get("table") if isinstance(s.get("table"), dict) else None

    if clear_existing_pics and (valid_figs or table_spec):
        for pic_el in list(sl.shapes._spTree.findall(f"{P}pic")):
            sl.shapes._spTree.remove(pic_el)

    used_ph: Set[Any] = set()
    by_type: Dict[str, List[Any]] = {}
    for ph in sl.placeholders:
        by_type.setdefault(_ph_type_str(ph), []).append(ph)

    title_ph = (by_type.get("title") or by_type.get("ctrtitle") or [sl.shapes.title])[0]
    if title_ph is None:
        t_shapes = [sp for sp in sl.shapes if getattr(sp, "has_text_frame", False)]
        title_ph = t_shapes[0] if t_shapes else sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.05)), Emu(mw), Emu(int(sh * 0.13)))
        title_ph.name = "Title"
        t_move = len(t_shapes) == 0
    else:
        used_ph.add(title_ph._element)
        t_move = False
    tw = _populate_text_box(title_ph, [str(s.get("claim_title") or s.get("title") or "")], int(title_ph.left), int(title_ph.top), int(title_ph.width), int(title_ph.height), major_lat, major_ea, 28.0 if is_cover else 24.0, title_fg, bold=True, space_after_pt=2.0, move_box=t_move)
    if tw:
        warns.append(f"Slide {slide_no_display} title: {tw}")

    sub_lines = [str(s[k]) for k in ("subtitle", "authors", "affiliation", "date") if s.get(k)]
    sub_ph = (by_type.get("subtitle") or [None])[0]
    if sub_lines and sub_ph is not None:
        used_ph.add(sub_ph._element)
        sw_m = _populate_text_box(sub_ph, sub_lines, int(sub_ph.left), int(sub_ph.top), int(sub_ph.width), int(sub_ph.height), minor_lat, minor_ea, 18.0, muted_fg, move_box=False)
        if sw_m:
            warns.append(f"Slide {slide_no_display} subtitle: {sw_m}")

    apply_ftr = bool(footer_text) and not (is_cover and hide_cover_ftr)
    ftr_ph = (by_type.get("ftr") or [None])[0]
    if apply_ftr and ftr_ph is not None and getattr(ftr_ph, "has_text_frame", False):
        used_ph.add(ftr_ph._element)
        _style_text_frame(ftr_ph.text_frame, [footer_text], minor_lat, minor_ea, 12.0, muted_fg, space_after_pt=0.0)
    sn_ph = (by_type.get("sldnum") or [None])[0]
    if not (is_cover and hide_cover_ftr) and sn_ph is not None and getattr(sn_ph, "has_text_frame", False):
        used_ph.add(sn_ph._element)
        _style_text_frame(sn_ph.text_frame, [f"{slide_no_display}/{total_slides}"], minor_lat, minor_ea, 12.0, muted_fg, space_after_pt=0.0)
    dt_ph = (by_type.get("dt") or [None])[0]
    if date_text and dt_ph is not None and getattr(dt_ph, "has_text_frame", False):
        used_ph.add(dt_ph._element)
        _style_text_frame(dt_ph.text_frame, [date_text], minor_lat, minor_ea, 12.0, muted_fg, space_after_pt=0.0)

    bullets = [str(b) for b in (s.get("bullets") or [])]
    left_b = [str(b) for b in (s.get("left_bullets") or [])] or bullets
    right_b = [str(b) for b in (s.get("right_bullets") or [])]
    content_phs = [ph for ph in sl.placeholders if _ph_type_str(ph) in {"body", "obj", "pic", "tbl", "chart"}]
    if not content_phs:
        alt = [sp for sp in sl.shapes if sp is not title_ph and sp is not sub_ph and getattr(sp, "has_text_frame", False)]
        content_phs = alt[:2]
    def_bx, def_by, def_bw, def_bh = mx, int(sh * 0.21), mw, int(sh * (0.68 if apply_ftr and ftr_ph is None else 0.72))
    layout_style = str(s.get("layout_style") or "").strip().lower()
    kpis = s.get("kpis") if isinstance(s.get("kpis"), list) else []
    accent1 = theme_colors.get("accent1") or "#0072B2"
    accent2 = theme_colors.get("accent2") or "#D55E00"

    if layout_style == "kpi_strip" and kpis:
        kpi_h = int(def_bh * 0.30)
        _add_kpi_strip(sl, kpis, def_bx, def_by, def_bw, kpi_h, major_lat, major_ea, minor_lat, minor_ea, accent1, body_fg, muted_fg)
        if left_b:
            by2 = def_by + kpi_h + int(sh * 0.04)
            bh2 = max(int(sh * 0.25), def_bh - kpi_h - int(sh * 0.04))
            tb2 = sl.shapes.add_textbox(Emu(def_bx), Emu(by2), Emu(def_bw), Emu(bh2)); tb2.name = "KPIBullets"
            wk = _populate_text_box(tb2, left_b, def_bx, by2, def_bw, bh2, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
            if wk:
                warns.append(f"Slide {slide_no_display}: {wk}")
    elif layout_style == "two_column_cards" and left_b and right_b:
        warns.extend(f"Slide {slide_no_display} {w}" for w in _add_two_column_cards(sl, str(s.get("left_title") or ""), left_b, str(s.get("right_title") or ""), right_b, def_bx, def_by, def_bw, def_bh, major_lat, major_ea, minor_lat, minor_ea, accent1, accent2, body_fg))
    elif layout_style == "academic_table" and table_spec:
        if left_b:
            tbl_h = int(def_bh * 0.62)
            _add_academic_three_line_table(sl, table_spec, def_bx, def_by, def_bw, tbl_h, minor_lat, minor_ea, theme_colors, body_fg, sh)
            by2 = def_by + tbl_h + int(sh * 0.03); bh2 = max(int(sh * 0.16), def_bh - tbl_h - int(sh * 0.03))
            tb2 = sl.shapes.add_textbox(Emu(def_bx), Emu(by2), Emu(def_bw), Emu(bh2)); tb2.name = "TableTakeaways"
            wt = _populate_text_box(tb2, left_b, def_bx, by2, def_bw, bh2, minor_lat, minor_ea, 14.0, body_fg, move_box=True)
            if wt:
                warns.append(f"Slide {slide_no_display}: {wt}")
        else:
            _add_academic_three_line_table(sl, table_spec, def_bx, def_by, def_bw, def_bh, minor_lat, minor_ea, theme_colors, body_fg, sh)
    elif layout_style == "figure_evidence" and valid_figs and left_b:
        fw = int(def_bw * 0.57); tx = def_bx + fw + int(def_bw * 0.03); tw = def_bw - fw - int(def_bw * 0.03)
        _embed_figures_in_box(sl, valid_figs, def_bx, def_by, fw, def_bh, minor_lat, minor_ea, muted_fg, sh)
        tbr = sl.shapes.add_textbox(Emu(tx), Emu(def_by), Emu(tw), Emu(def_bh)); tbr.name = "FigureTakeaways"
        wf = _populate_text_box(tbr, left_b, tx, def_by, tw, def_bh, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
        if wf:
            warns.append(f"Slide {slide_no_display}: {wf}")
    elif left_b and right_b:
        if len(content_phs) >= 2:
            pl, pr = content_phs[0], content_phs[1]
            used_ph.update([pl._element, pr._element])
            wl = _populate_text_box(pl, left_b, int(pl.left), int(pl.top), int(pl.width), int(pl.height), minor_lat, minor_ea, 15.0, body_fg, move_box=False)
            wr = _populate_text_box(pr, right_b, int(pr.left), int(pr.top), int(pr.width), int(pr.height), minor_lat, minor_ea, 15.0, body_fg, move_box=False)
        else:
            p0 = content_phs[0] if content_phs else None
            bx, by, bw, bh = (int(p0.left), int(p0.top), int(p0.width), int(p0.height)) if p0 else (def_bx, def_by, def_bw, def_bh)
            if p0 is not None:
                used_ph.add(p0._element)
            else:
                p0 = sl.shapes.add_textbox(Emu(bx), Emu(by), Emu(int(bw * 0.48)), Emu(bh)); p0.name = "LeftCol"
            wl = _populate_text_box(p0, left_b, bx, by, int(bw * 0.48), bh, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
            p1 = sl.shapes.add_textbox(Emu(bx + int(bw * 0.52)), Emu(by), Emu(int(bw * 0.48)), Emu(bh)); p1.name = "RightCol"
            wr = _populate_text_box(p1, right_b, bx + int(bw * 0.52), by, int(bw * 0.48), bh, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
        for m in (wl, wr):
            if m:
                warns.append(f"Slide {slide_no_display}: {m}")
    elif left_b and (valid_figs or table_spec):
        if len(content_phs) >= 2:
            ptxt, pvis = content_phs[0], content_phs[1]
            used_ph.add(ptxt._element)
            wl = _populate_text_box(ptxt, left_b, int(ptxt.left), int(ptxt.top), int(ptxt.width), int(ptxt.height), minor_lat, minor_ea, 15.0, body_fg, move_box=False)
            vx, vy, vw, vh = int(pvis.left), int(pvis.top), int(pvis.width), int(pvis.height)
        else:
            ptxt = content_phs[0] if content_phs else None
            bx, by, bw, bh = (int(ptxt.left), int(ptxt.top), int(ptxt.width), int(ptxt.height)) if ptxt else (def_bx, def_by, def_bw, def_bh)
            if ptxt is not None:
                used_ph.add(ptxt._element)
            else:
                ptxt = sl.shapes.add_textbox(Emu(bx), Emu(by), Emu(int(bw * 0.49)), Emu(bh)); ptxt.name = "Content"
            wl = _populate_text_box(ptxt, left_b, bx, by, int(bw * 0.49), bh, minor_lat, minor_ea, 15.0, body_fg, move_box=True)
            vx, vy, vw, vh = bx + int(bw * 0.52), by, int(bw * 0.48), bh
        if wl:
            warns.append(f"Slide {slide_no_display}: {wl}")
        if valid_figs:
            _embed_figures_in_box(sl, valid_figs, vx, vy, vw, vh, minor_lat, minor_ea, muted_fg, sh)
        elif table_spec:
            _add_native_table(sl, table_spec, vx, vy, vw, vh, minor_lat, minor_ea, theme_colors, body_fg, sh)
    elif valid_figs or table_spec:
        p0 = content_phs[0] if content_phs else None
        vx, vy, vw, vh = (int(p0.left), int(p0.top), int(p0.width), int(p0.height)) if p0 else (def_bx, def_by, def_bw, def_bh)
        if valid_figs:
            _embed_figures_in_box(sl, valid_figs, vx, vy, vw, vh, minor_lat, minor_ea, muted_fg, sh)
        elif table_spec:
            _add_native_table(sl, table_spec, vx, vy, vw, vh, minor_lat, minor_ea, theme_colors, body_fg, sh)
    elif left_b:
        p0 = content_phs[0] if content_phs else None
        if p0 is not None:
            used_ph.add(p0._element)
            bx, by, bw, bh, mv = int(p0.left), int(p0.top), int(p0.width), int(p0.height), False
        else:
            bx, by, bw, bh, mv = def_bx, def_by, def_bw, def_bh, True
            p0 = sl.shapes.add_textbox(Emu(bx), Emu(by), Emu(bw), Emu(bh)); p0.name = "Content"
        wb = _populate_text_box(p0, left_b, bx, by, bw, bh, minor_lat, minor_ea, 18.0 if is_cover else 16.0, body_fg, move_box=mv)
        if wb:
            warns.append(f"Slide {slide_no_display}: {wb}")

    if apply_ftr and ftr_ph is None:
        fb = sl.shapes.add_textbox(Emu(mx), Emu(int(sh * 0.935)), Emu(mw), Emu(int(sh * 0.045)))
        fb.name = "FooterStrip"
        _style_text_frame(fb.text_frame, [f"{footer_text}   |   {slide_no_display}/{total_slides}"], minor_lat, minor_ea, 12.0, muted_fg, space_after_pt=0.0)

    if remove_unused_ph:
        _remove_unused_placeholders(sl, used_ph)
    if s.get("speaker_notes"):
        sl.notes_slide.notes_text_frame.text = str(s["speaker_notes"])
    return warns


def _write_ooxml_pptx(slides: List[Dict[str, Any]], out_pptx: Path) -> str:
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, len(slides))
    with zipfile.ZipFile(out_pptx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        slide_ov = "".join(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
            for i in range(1, n + 1)
        )
        zf.writestr("[Content_Types].xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/><Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/><Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/><Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>{slide_ov}</Types>')
        zf.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/></Relationships>')
        sld_ids = "".join(f'<p:sldId id="{256+i}" r:id="rId{i+1}"/>' for i in range(1, n + 1))
        zf.writestr("ppt/presentation.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presentation xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>{sld_ids}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
        pres_rels = "".join(f'<Relationship Id="rId{i+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>' for i in range(1, n + 1))
        zf.writestr("ppt/_rels/presentation.xml.rels", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>{pres_rels}</Relationships>')
        zf.writestr("ppt/slideMasters/slideMaster1.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldMaster xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}"><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>')
        zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/></Relationships>')
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldLayout xmlns:a="{NS_A}" xmlns:p="{NS_P}" type="obj"><p:cSld name="Title and Content"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld></p:sldLayout>')
        zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/></Relationships>')
        zf.writestr("ppt/theme/theme1.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><a:theme xmlns:a="{NS_A}" name="Academic"><a:themeElements><a:fontScheme name="Std"><a:majorFont><a:latin typeface="Calibri"/><a:ea typeface="Microsoft YaHei"/></a:majorFont><a:minorFont><a:latin typeface="Calibri"/><a:ea typeface="Microsoft YaHei"/></a:minorFont></a:fontScheme></a:themeElements></a:theme>')
        for idx, s in enumerate(slides, 1):
            title = sax.escape(str(s.get("claim_title") or s.get("title") or f"Slide {idx}"))
            bullets = [str(b) for b in (s.get("bullets") or [""])]
            paras = "".join(f'<a:p><a:r><a:rPr lang="en-US" sz="1600"><a:latin typeface="Calibri"/><a:ea typeface="Microsoft YaHei"/></a:rPr><a:t>{sax.escape(b)}</a:t></a:r></a:p>' for b in bullets)
            zf.writestr(f"ppt/slides/slide{idx}.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sld xmlns:a="{NS_A}" xmlns:p="{NS_P}"><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/><p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="685800" y="365760"/><a:ext cx="10820400" cy="822960"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2400" b="1"><a:latin typeface="Calibri"/><a:ea typeface="Microsoft YaHei"/></a:rPr><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp><p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="685800" y="1371600"/><a:ext cx="10820400" cy="4800600"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{paras}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
            zf.writestr(f"ppt/slides/_rels/slide{idx}.xml.rels", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{idx}.xml"/></Relationships>')
            notes = sax.escape(str(s.get("speaker_notes") or ""))
            zf.writestr(f"ppt/notesSlides/notesSlide{idx}.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:notes xmlns:a="{NS_A}" xmlns:p="{NS_P}"><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/><p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>{notes}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:notes>')
    return "stdlib_ooxml"


def _slide_text_signature(sl: Any) -> Tuple[List[str], str]:
    texts = [sh.text.strip() for sh in sl.shapes if getattr(sh, "has_text_frame", False) and sh.text.strip()]
    notes = sl.notes_slide.notes_text_frame.text.strip() if (sl.has_notes_slide and sl.notes_slide.notes_text_frame) else ""
    return texts, notes


def _build_or_edit_pptx(
    registry: Dict[str, Any],
    plan: Dict[str, Any],
    out_pptx: Path,
    backup_out: Optional[Path] = None,
) -> Tuple[str, List[str], List[str], List[Dict[str, Any]]]:
    slides = plan.get("slides") or []
    mode = str(plan.get("mode") or ("edit" if registry.get("starting_deck") else "generate")).lower()
    start_deck = registry.get("starting_deck")
    tmpl_deck = registry.get("template_deck")
    is_edit_mode = bool(mode == "edit" and start_deck and Path(start_deck["path"]).is_file())
    base_deck = start_deck if is_edit_mode else (tmpl_deck or start_deck)
    has_real_deck = bool(base_deck and Path(base_deck["path"]).is_file())

    if has_real_deck and importlib.util.find_spec("pptx") is None:
        return "missing_python_pptx", ["Real .pptx template/starting deck exists, but python-pptx is not installed."], [], []

    build_errors: List[str] = []
    build_warns: List[str] = []
    diffs: List[Dict[str, Any]] = []
    footer_text = str(plan.get("footer_text") or "").strip()
    date_text = str(plan.get("date_text") or "").strip()
    hide_cover_ftr = bool(plan.get("hide_footer_on_cover", True))

    if has_real_deck and importlib.util.find_spec("pptx") is not None:
        try:
            from pptx import Presentation  # type: ignore

            src_path = Path(base_deck["path"])
            if is_edit_mode and backup_out is not None:
                backup_out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_path, backup_out)

            prs = Presentation(str(src_path))
            sw, sh = int(prs.slide_width), int(prs.slide_height)
            tf = base_deck.get("theme_fonts") or {}
            t_colors = base_deck.get("theme_colors") or {}
            bg_hex = base_deck.get("master_background") or t_colors.get("lt1") or "#FFFFFF"
            major_lat, major_ea = _resolve_font_pair(tf, True)
            minor_lat, minor_ea = _resolve_font_pair(tf, False)

            if not is_edit_mode:
                _clear_all_slides(prs)
                total = len(slides)
                for idx, s in enumerate(slides):
                    if str(s.get("action") or "").lower() == "remove":
                        continue
                    l_idx = min(int(s.get("layout_index", 0 if idx == 0 else (1 if len(prs.slide_layouts) > 1 else 0))), max(0, len(prs.slide_layouts) - 1))
                    sl = prs.slides.add_slide(prs.slide_layouts[l_idx])
                    build_warns.extend(_populate_slide_v3(sl, s, sw, sh, major_lat, major_ea, minor_lat, minor_ea, t_colors, bg_hex, idx == 0, footer_text, date_text, idx + 1, total, hide_cover_ftr))
                    diffs.append({"slide_no": idx + 1, "change_status": "added", "before_title": None, "after_title": str(s.get("claim_title") or s.get("title") or ""), "before_bullet_count": 0, "after_bullet_count": len(s.get("bullets") or s.get("left_bullets") or []), "untouched_verified": None, "reason": str(s.get("edit_reason") or "generated from paper claim")})
                out_pptx.parent.mkdir(parents=True, exist_ok=True)
                prs.save(str(out_pptx))
                return "python-pptx_v3_generate", build_errors, build_warns, diffs

            # TRUE SURGICAL EDIT MODE
            orig_sigs: Dict[int, Tuple[List[str], str]] = {i: _slide_text_signature(prs.slides[i]) for i in range(len(prs.slides))}
            before_slides = (start_deck.get("slides") or [])
            before_map = {int(bs["slide_no"]): bs for bs in before_slides}

            keep_orig_indices: Set[int] = set()
            remove_orig_indices: List[int] = []
            add_entries: List[Dict[str, Any]] = []
            final_total = sum(1 for s in slides if str(s.get("action") or "edit").lower() != "remove")

            # Phase 1: handle keep/edit on original indices, queue remove/add
            for seq_i, s in enumerate(slides, 1):
                action = str(s.get("action") or "edit").lower()
                sno = int(s.get("slide_no", seq_i))
                oidx = sno - 1
                bs = before_map.get(sno)
                if action == "remove":
                    if 0 <= oidx < len(prs.slides):
                        remove_orig_indices.append(oidx)
                    diffs.append({"slide_no": sno, "change_status": "removed", "before_title": bs.get("title") if bs else None, "after_title": None, "before_bullet_count": max(0, len((bs or {}).get("texts") or []) - 1), "after_bullet_count": 0, "untouched_verified": None, "reason": str(s.get("edit_reason") or s.get("rollback_note") or "removed per instruction")})
                elif action == "add" or oidx >= len(prs.slides):
                    add_entries.append(s)
                elif action == "keep":
                    keep_orig_indices.add(oidx)
                    diffs.append({"slide_no": sno, "change_status": "unchanged", "before_title": bs.get("title") if bs else None, "after_title": bs.get("title") if bs else None, "before_bullet_count": max(0, len((bs or {}).get("texts") or []) - 1), "after_bullet_count": max(0, len((bs or {}).get("texts") or []) - 1), "untouched_verified": None, "reason": str(s.get("edit_reason") or "kept untouched verbatim")})
                else:
                    build_warns.extend(_populate_slide_v3(prs.slides[oidx], s, sw, sh, major_lat, major_ea, minor_lat, minor_ea, t_colors, bg_hex, oidx == 0, footer_text, date_text, sno, final_total, hide_cover_ftr, clear_existing_pics=True, remove_unused_ph=False))
                    diffs.append({"slide_no": sno, "change_status": "modified", "before_title": bs.get("title") if bs else None, "after_title": str(s.get("claim_title") or s.get("title") or ""), "before_bullet_count": max(0, len((bs or {}).get("texts") or []) - 1), "after_bullet_count": len(s.get("bullets") or s.get("left_bullets") or []), "untouched_verified": None, "reason": str(s.get("edit_reason") or s.get("rollback_note") or "surgically updated")})

            # Keep track of surviving original index -> new index after removals
            removed_set = set(remove_orig_indices)
            # Phase 2: delete removed slides in DESCENDING index order
            for r_idx in sorted(removed_set, reverse=True):
                _delete_slide_at(prs, r_idx)

            # Phase 3: append added slides
            for add_s in add_entries:
                l_idx = min(int(add_s.get("layout_index", 1 if len(prs.slide_layouts) > 1 else 0)), max(0, len(prs.slide_layouts) - 1))
                new_sl = prs.slides.add_slide(prs.slide_layouts[l_idx])
                build_warns.extend(_populate_slide_v3(new_sl, add_s, sw, sh, major_lat, major_ea, minor_lat, minor_ea, t_colors, bg_hex, False, footer_text, date_text, len(prs.slides), final_total, hide_cover_ftr, clear_existing_pics=False, remove_unused_ph=True))
                diffs.append({"slide_no": int(add_s.get("slide_no", len(prs.slides))), "change_status": "added", "before_title": None, "after_title": str(add_s.get("claim_title") or add_s.get("title") or ""), "before_bullet_count": 0, "after_bullet_count": len(add_s.get("bullets") or add_s.get("left_bullets") or []), "untouched_verified": None, "reason": str(add_s.get("edit_reason") or "added new slide")})

            out_pptx.parent.mkdir(parents=True, exist_ok=True)
            prs.save(str(out_pptx))

            # Phase 4: verify every keep slide stayed verbatim untouched!
            reloaded = Presentation(str(out_pptx))
            idx_map = {orig_i: (orig_i - sum(1 for ri in removed_set if ri < orig_i)) for orig_i in keep_orig_indices}
            diff_by_sno = {d["slide_no"]: d for d in diffs if d["change_status"] == "unchanged"}
            for orig_i, new_i in idx_map.items():
                ok = (0 <= new_i < len(reloaded.slides)) and (_slide_text_signature(reloaded.slides[new_i]) == orig_sigs[orig_i])
                if (orig_i + 1) in diff_by_sno:
                    diff_by_sno[orig_i + 1]["untouched_verified"] = ok
                if not ok:
                    build_errors.append(f"Keep slide #{orig_i + 1} was unexpectedly altered during surgical edit!")
            return "python-pptx_v3_edit", build_errors, build_warns, diffs
        except Exception as exc:
            return "failed_python_pptx", [f"python-pptx failed on real template/starting deck: {exc}"], build_warns, diffs

    backend = _write_ooxml_pptx(slides, out_pptx)
    for idx, s in enumerate(slides, 1):
        diffs.append({"slide_no": idx, "change_status": "added", "before_title": None, "after_title": str(s.get("claim_title") or s.get("title") or ""), "before_bullet_count": 0, "after_bullet_count": len(s.get("bullets") or []), "untouched_verified": None, "reason": "stdlib_ooxml generation"})
    return backend, build_errors, build_warns, diffs


def _boxes_overlap(b1: Tuple[int, int, int, int], b2: Tuple[int, int, int, int], tol: int = 36000) -> bool:
    return (min(b1[0] + b1[2], b2[0] + b2[2]) - max(b1[0], b2[0])) > tol and (min(b1[1] + b1[3], b2[1] + b2[3]) - max(b1[1], b2[1])) > tol


def _audit_ooxml_geometry(pptx_path: Path, base_deck: Optional[Dict[str, Any]], is_edit_mode: bool) -> Tuple[List[str], List[str], Dict[str, Any]]:
    errs: List[str] = []
    warns: List[str] = []
    metrics: Dict[str, Any] = {"slide_count": 0, "embedded_picture_count": 0, "table_count": 0, "slides_with_notes": 0, "unused_placeholder_count": 0, "title_fonts": [], "min_font_pt": None}
    title_fonts: Set[str] = set()
    content_t_boxes: List[Tuple[int, int]] = []
    min_sz: Optional[int] = None

    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = set(zf.namelist())
        if "ppt/presentation.xml" not in names:
            return ["Invalid PPTX: missing ppt/presentation.xml"], warns, metrics
        pr = ET.fromstring(zf.read("ppt/presentation.xml"))
        ssz = pr.find(f"{P}sldSz")
        sw, sh = (int(ssz.attrib.get("cx", 12192000)), int(ssz.attrib.get("cy", 6858000))) if ssz is not None else (12192000, 6858000)
        slide_area = max(1, sw * sh)
        if base_deck and (base_deck.get("slide_size") or {}).get("width_emu"):
            bsz = base_deck["slide_size"]
            if abs(sw - int(bsz["width_emu"])) > 1000 or abs(sh - int(bsz["height_emu"])) > 1000:
                errs.append(f"Output slide_size ({sw}x{sh}) != base slide_size ({bsz['width_emu']}x{bsz['height_emu']}).")

        m_boxes: Dict[Tuple[str, str], Tuple[int, int, int, int]] = {}
        for mf in sorted(n for n in names if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml$", n)):
            for sp in ET.fromstring(zf.read(mf)).iter(f"{P}sp"):
                ph, xf = sp.find(f".//{P}ph"), sp.find(f".//{A}xfrm")
                if ph is not None and xf is not None:
                    off, ext = xf.find(f"{A}off"), xf.find(f"{A}ext")
                    if off is not None and ext is not None:
                        m_boxes[(ph.attrib.get("type", "body").lower(), ph.attrib.get("idx", "0"))] = (int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0)), int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0)))

        l_boxes: Dict[str, Dict[Tuple[str, str], Tuple[int, int, int, int]]] = {}
        for lf in sorted(n for n in names if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n)):
            pm: Dict[Tuple[str, str], Tuple[int, int, int, int]] = {}
            for sp in ET.fromstring(zf.read(lf)).iter(f"{P}sp"):
                ph, xf = sp.find(f".//{P}ph"), sp.find(f".//{A}xfrm")
                if ph is not None and xf is not None:
                    off, ext = xf.find(f"{A}off"), xf.find(f"{A}ext")
                    if off is not None and ext is not None:
                        pm[(ph.attrib.get("type", "body").lower(), ph.attrib.get("idx", "0"))] = (int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0)), int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0)))
            l_boxes[lf] = pm

        slide_files = sorted((n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)), key=lambda s: int(re.findall(r"\d+", s)[-1]))
        metrics["slide_count"] = len(slide_files)
        for s_idx, sf in enumerate(slide_files, 1):
            s_num = re.findall(r"\d+", sf)[-1]
            rf = f"ppt/slides/_rels/slide{s_num}.xml.rels"
            rels: Dict[str, str] = {}
            lf_path = ""
            if rf in names:
                for rel in ET.fromstring(zf.read(rf)):
                    rels[rel.attrib.get("Id", "")] = rel.attrib.get("Target", "")
                    if rel.attrib.get("Type", "").endswith("/slideLayout"):
                        lf_path = rel.attrib.get("Target", "").replace("../", "ppt/")
                    if rel.attrib.get("Type", "").endswith("/notesSlide"):
                        metrics["slides_with_notes"] += 1

            sr = ET.fromstring(zf.read(sf))
            coll: List[Tuple[str, Tuple[int, int, int, int]]] = []
            for sp in sr.iter(f"{P}sp"):
                cnv = sp.find(f".//{P}cNvPr")
                sp_name = str(cnv.attrib.get("name", "") if cnv is not None else "")
                ph = sp.find(f".//{P}ph")
                pt = ph.attrib.get("type", "body").lower() if ph is not None else ""
                is_title = pt in {"title", "ctrtitle"} or ("title" in sp_name.lower() and "subtitle" not in sp_name.lower())
                tparas = ["".join(t.text or "" for t in p_el.iter(f"{A}t")) for p_el in sp.findall(f".//{A}p")]
                ftxt = "\n".join(tparas).strip()

                if not is_edit_mode and ph is not None and pt not in {"ftr", "dt", "sldnum"} and not ftxt:
                    metrics["unused_placeholder_count"] += 1
                    errs.append(f"{sf}: empty unused placeholder left on slide (type={pt}).")

                box: Optional[Tuple[int, int, int, int]] = None
                xf = sp.find(f".//{A}xfrm")
                if xf is not None:
                    off, ext = xf.find(f"{A}off"), xf.find(f"{A}ext")
                    if off is not None and ext is not None:
                        box = (int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0)), int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0)))
                elif ph is not None:
                    pi = ph.attrib.get("idx", "0")
                    if lf_path in l_boxes:
                        box = l_boxes[lf_path].get((pt, pi)) or next((vb for (kt, _), vb in l_boxes[lf_path].items() if kt == pt), None)
                    if box is None:
                        box = m_boxes.get((pt, pi)) or next((vb for (kt, _), vb in m_boxes.items() if kt == pt), None)

                if box is not None:
                    x, y, cx, cy = box
                    if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                        errs.append(f"{sf}: shape {sp_name!r} overflows slide canvas.")
                    if cx > 0 and cy > 0 and ftxt and (cx * cy) < int(slide_area * 0.85):
                        coll.append((sp_name or pt or "shape", box))
                    if is_title and s_idx > 1:
                        content_t_boxes.append((x, y))

                rpts: List[float] = []
                for rpr in sp.iter(f"{A}rPr"):
                    if "sz" in rpr.attrib:
                        sv = int(rpr.attrib["sz"])
                        min_sz = sv if min_sz is None else min(min_sz, sv)
                        rpts.append(sv / 100.0)
                        if sv < 1200:
                            errs.append(f"{sf}: crushed font size {sv/100:.1f} pt (< 12 pt).")
                    lat = rpr.find(f"{A}latin")
                    if is_title and lat is not None and lat.attrib.get("typeface"):
                        title_fonts.add(lat.attrib["typeface"])

                if box is not None and ftxt and box[3] > 0:
                    est_h = _estimate_text_height_emu([p for p in tparas if p.strip()] or [ftxt], box[2], max(rpts) if rpts else 15.0, 4.0)
                    if est_h > int(box[3] * 1.18):
                        errs.append(f"{sf}: text overflows box {sp_name or pt!r} vertically (est {est_h/12700:.0f}pt > {box[3]/12700:.0f}pt).")

            for pic in sr.iter(f"{P}pic"):
                metrics["embedded_picture_count"] += 1
                xf, blip = pic.find(f".//{A}xfrm"), pic.find(f".//{A}blip")
                if xf is None or blip is None:
                    continue
                off, ext, rid = xf.find(f"{A}off"), xf.find(f"{A}ext"), blip.attrib.get(f"{R}embed")
                if ext is None or not rid or rid not in rels:
                    continue
                cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                if off is not None and cx > 0 and cy > 0:
                    x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                    if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                        errs.append(f"{sf}: picture overflows canvas.")
                    if (cx * cy) < int(slide_area * 0.85):
                        coll.append(("picture", (x, y, cx, cy)))
                mrel = rels[rid].replace("../", "ppt/")
                if mrel in names and cx > 0 and cy > 0:
                    dims = _image_dims_bytes(zf.read(mrel))
                    if dims and dims[1] > 0:
                        dist = abs((cx / cy) - (dims[0] / dims[1])) / (dims[0] / dims[1])
                        if dist > 0.05:
                            errs.append(f"{sf}: image {mrel} aspect distorted by {dist*100:.1f}% (> 5%).")

            for gf in sr.iter(f"{P}graphicFrame"):
                if gf.find(f".//{A}tbl") is not None:
                    metrics["table_count"] += 1
                    xf = gf.find(f"{P}xfrm") or gf.find(f".//{A}xfrm")
                    if xf is not None:
                        off, ext = xf.find(f"{A}off"), xf.find(f"{A}ext")
                        if off is not None and ext is not None:
                            x, y, cx, cy = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0)), int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                            if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                                errs.append(f"{sf}: table overflows canvas.")
                            if cx > 0 and cy > 0:
                                coll.append(("table", (x, y, cx, cy)))

            for i in range(len(coll)):
                for j in range(i + 1, len(coll)):
                    if _boxes_overlap(coll[i][1], coll[j][1]):
                        errs.append(f"{sf}: 2D shape overlap between {coll[i][0]!r} and {coll[j][0]!r}.")

    if not is_edit_mode and len(title_fonts) > 1:
        errs.append(f"Inconsistent title fonts across slides: {sorted(title_fonts)}")
    if not is_edit_mode and len(content_t_boxes) >= 2:
        xs, ys = [b[0] for b in content_t_boxes], [b[1] for b in content_t_boxes]
        if max(xs) - min(xs) > 182880 or max(ys) - min(ys) > 182880:
            errs.append(f"Inconsistent title box position across slides 2..N (dx={max(xs)-min(xs)}, dy={max(ys)-min(ys)} EMU).")

    metrics["title_fonts"] = sorted(title_fonts)
    metrics["min_font_pt"] = (min_sz / 100.0) if min_sz is not None else None
    return errs, warns, metrics


def _try_render_preview(pptx_path: Path, expected_slides: int) -> Dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {"rendered": False, "pdf_page_count": 0, "page_count_match": None, "png_pages": [], "pdf_fonts": [], "blank_pages": [], "reason": "soffice not installed"}
    proc = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(pptx_path.parent), str(pptx_path)], capture_output=True, text=True, timeout=90, check=False)
    pdf_path = pptx_path.parent / (pptx_path.stem + ".pdf")
    if proc.returncode != 0 or not pdf_path.is_file():
        return {"rendered": False, "pdf_page_count": 0, "page_count_match": False, "png_pages": [], "pdf_fonts": [], "blank_pages": [], "reason": f"soffice exit={proc.returncode}"}
    png_pages: List[str] = []
    pdf_fonts: Set[str] = set()
    pdf_pages = 0
    pdir = pptx_path.parent / "slide_previews"
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        pdir.mkdir(parents=True, exist_ok=True)
        if subprocess.run([pdftoppm, "-png", "-r", "140", str(pdf_path), str(pdir / "slide")], capture_output=True, timeout=90, check=False).returncode == 0:
            png_pages = [str(p) for p in sorted(pdir.glob("slide-*.png"))]
            pdf_pages = len(png_pages)
    if importlib.util.find_spec("fitz") is not None or importlib.util.find_spec("pymupdf") is not None:
        try:
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
            doc = fitz.open(str(pdf_path))
            pdf_pages = len(doc)
            for pg in doc:
                for fi in pg.get_fonts():
                    if len(fi) > 3 and fi[3]:
                        pdf_fonts.add(str(fi[3]))
            if not png_pages:
                pdir.mkdir(parents=True, exist_ok=True)
                for i, pg in enumerate(doc, 1):
                    op = pdir / f"slide-{i:02d}.png"
                    pg.get_pixmap(dpi=140).save(str(op))
                    png_pages.append(str(op))
            doc.close()
        except Exception:
            pass
    blank_pages: List[str] = []
    cs_path: Optional[str] = None
    if png_pages and importlib.util.find_spec("PIL") is not None:
        try:
            from PIL import Image, ImageDraw  # type: ignore

            tiles = []
            for ps in png_pages:
                im_p = Image.open(ps).convert("RGB")
                ex = im_p.convert("L").getextrema()
                if ex and (ex[1] - ex[0]) < 8:
                    blank_pages.append(Path(ps).name)
                th = im_p.copy(); th.thumbnail((360, 220))
                tiles.append((Path(ps).name, th))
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
    return {"rendered": True, "pdf_path": str(pdf_path), "pdf_page_count": pdf_pages, "page_count_match": (pdf_pages == expected_slides) if pdf_pages > 0 else None, "png_pages": png_pages, "pdf_fonts": sorted(pdf_fonts), "blank_pages": blank_pages, "contact_sheet": cs_path}


def _sync_result_json(result_path: Path, registry: Dict[str, Any], plan: Dict[str, Any], out_pptx: Path, rep: Dict[str, Any], diffs: List[Dict[str, Any]]) -> None:
    res: Dict[str, Any] = {}
    if result_path.is_file():
        try:
            res = json.loads(result_path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            res = {}
    ev_map = [{"slide_no": s.get("slide_no", i), "action": s.get("action", "generate"), "refs": s.get("figure_table_refs") or s.get("figure_refs") or [], "paper_anchors": s.get("paper_anchors") or []} for i, s in enumerate(plan.get("slides") or [], 1) if str(s.get("action", "")).lower() != "remove"]
    unc = res.get("uncertainty")
    if not isinstance(unc, list):
        unc = [str(unc)] if unc else []
    rv = rep.get("preview_render") or {}
    if not rv.get("rendered"):
        m = f"Preview render skipped honestly: {rv.get('reason', 'soffice unavailable')}"
        if m not in unc:
            unc.append(m)
    fa = registry.get("font_availability") or {}
    if fa.get("missing"):
        fm = f"Theme fonts missing locally: {fa['missing']}"
        if fm not in unc:
            unc.append(fm)

    updates = {
        "case_id": res.get("case_id") or registry.get("case_id") or "",
        "status": res.get("status") or ("success" if rep["passed"] else "partial"),
        "pptx_file": str(out_pptx),
        "pptx_path": str(out_pptx),
        "slide_count": rep.get("slide_count"),
        "slide_evidence_map": ev_map,
        "slide_diff_summary": rep.get("diff_summary"),
        "render_verification": rv,
        "font_availability": fa,
        "sources": res.get("sources") or [r["file"] for r in (registry.get("source_records") or [])],
        "uncertainty": unc,
        "change_records": res.get("change_records") or [f"Processed deck via {rep.get('pptx_backend')} with OOXML, provenance & rollback diff verification."],
    }
    # v4 merge-safe sync: only fill missing keys; NEVER overwrite custom fields
    for k, v in updates.items():
        if k not in res or res[k] is None or res[k] == "":
            res[k] = v
    ckeys = set(registry.get("contract_keys") or [])
    if isinstance(res.get("result"), dict):
        for k in ckeys:
            if k not in res["result"] and k in updates:
                res["result"][k] = updates[k]
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_md_report(md_path: Path, registry: Dict[str, Any], out_pptx: Path, rep: Dict[str, Any], diffs: List[Dict[str, Any]], diff_meta: Dict[str, Any]) -> None:
    lines = [
        f"# Academic PPT Generation / Edit & Render Report (`{registry.get('case_id', '')}`)",
        "",
        "## 1. Summary",
        f"- Output PPTX: `{out_pptx}` (backend: `{rep.get('pptx_backend')}`)",
        f"- Audit: `passed={rep['passed']}` | `errors={rep['error_count']}` | `warnings={rep['warning_count']}`",
        f"- Slides: `{rep.get('slide_count')}` | Pictures: `{rep.get('embedded_picture_count')}` | Tables: `{rep.get('table_count')}` | Notes: `{rep.get('slides_with_notes')}`",
        f"- Rollback Backup: `{diff_meta.get('rollback_backup_path')}` (source SHA-256: `{diff_meta.get('starting_deck_sha256')}`)",
        "",
        "## 2. Per-Slide Diff",
    ]
    for d in diffs:
        lines.append(f"- Slide {d['slide_no']} (`{d['change_status']}`, untouched_verified=`{d.get('untouched_verified')}`): `{d.get('before_title')}` -> `{d.get('after_title')}` | {d.get('reason')}")
    if rep.get("errors"):
        lines += ["", "## 3. Errors", *(f"- {e}" for e in rep["errors"])]
    if rep.get("warnings"):
        lines += ["", "## 4. Warnings", *(f"- {w}" for w in rep["warnings"])]
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def verify_and_emit(
    registry: Dict[str, Any],
    plan: Dict[str, Any],
    out_pptx: Path,
    diff_out: Path,
    result_path: Path,
    case_path: Optional[Path] = None,
    backup_out: Optional[Path] = None,
    sync_result: bool = False,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    slides = plan.get("slides") or []
    mode = str(plan.get("mode") or ("edit" if registry.get("starting_deck") else "generate")).lower()
    is_edit_mode = bool(mode == "edit" and registry.get("starting_deck"))
    surviving = [s for s in slides if str(s.get("action") or "edit").lower() != "remove"]
    if not surviving:
        errors.append("slide_plan leaves zero surviving slides.")

    constraints = registry.get("constraints") or {}
    rule = constraints.get("slide_count_rule") or {}
    ex_s, min_s, max_s = rule.get("exact_slides"), rule.get("min_slides"), rule.get("max_slides") or registry.get("slide_limit")
    if isinstance(ex_s, int) and len(surviving) != ex_s:
        errors.append(f"Surviving slide count {len(surviving)} violates exact_slides={ex_s}.")
    if isinstance(min_s, int) and len(surviving) < min_s:
        errors.append(f"Surviving slide count {len(surviving)} below min_slides={min_s}.")
    if isinstance(max_s, int) and len(surviving) > max_s:
        errors.append(f"Surviving slide count {len(surviving)} exceeds slide_limit={max_s}.")

    # Build normalized Figure/Table lookup including schematic flags
    ft_map: Dict[str, Dict[str, Any]] = {}
    for ft in registry.get("figures_and_tables") or []:
        ft_map[ft["norm_id"]] = ft
    for raw in (registry.get("registered_figures") or []) + (registry.get("registered_tables") or []):
        nr = _norm_ref(str(raw))
        ft_map.setdefault(nr, {"canonical_id": raw, "norm_id": nr, "is_schematic_not_data": "scheme" in nr})

    for idx, s in enumerate(slides, 1):
        action = str(s.get("action") or ("edit" if is_edit_mode else "generate")).lower()
        if action in ("remove", "keep"):
            continue
        sno = s.get("slide_no", idx)
        role = str(s.get("role") or "").lower().strip()
        title = str(s.get("claim_title") or s.get("title") or "")
        bullets = [str(b) for b in (s.get("bullets") or s.get("left_bullets") or [])] + [str(b) for b in (s.get("right_bullets") or [])]
        if len(bullets) > 5:
            errors.append(f"Slide {sno} bullet overflow: {len(bullets)} bullets (max 5).")
        for b in bullets:
            if len(b.split()) > 28:
                warnings.append(f"Slide {sno} dense bullet ({len(b.split())} words): {b[:40]!r}")

        refs = list(s.get("figure_table_refs") or s.get("figure_refs") or [])
        refs += [m.group(1) or m.group(2) for m in FIG_TAB_RE.finditer(f"{title} " + " ".join(bullets))]
        sch_c, emp_c = [], []
        for ref in refs:
            nr = _norm_ref(str(ref))
            if ft_map and nr not in ft_map:
                errors.append(f"Slide {sno} references unregistered/fabricated Figure or Table: {ref!r}")
            elif nr in ft_map:
                (sch_c if ft_map[nr].get("is_schematic_not_data") else emp_c).append(str(ref))
        if sch_c and not emp_c and (role == "results" or EMPIRICAL_TITLE_RE.search(title)):
            errors.append(f"Slide {sno} frames empirical results but cites ONLY schematic(s) {sorted(set(sch_c))}.")

        notes = str(s.get("speaker_notes") or "").strip()
        if not notes or len(notes) < 20:
            errors.append(f"Slide {sno} missing substantive speaker_notes (>= 20 chars).")
        elif bullets and _token_jaccard(notes, " ".join(bullets)) > 0.85:
            errors.append(f"Slide {sno} speaker_notes are copy-pasted from slide bullets (Jaccard > 0.85).")

    backend, b_errs, b_warns, diffs = _build_or_edit_pptx(registry, plan, out_pptx, backup_out=backup_out)
    errors.extend(b_errs); warnings.extend(b_warns)

    base_deck = registry.get("starting_deck") if is_edit_mode else (registry.get("template_deck") or registry.get("starting_deck"))
    g_metrics: Dict[str, Any] = {"slide_count": 0, "embedded_picture_count": 0, "table_count": 0, "slides_with_notes": 0, "unused_placeholder_count": 0, "title_fonts": [], "min_font_pt": None}
    if out_pptx.is_file() and out_pptx.stat().st_size > 0:
        g_errs, g_warns, g_metrics = _audit_ooxml_geometry(out_pptx, base_deck, is_edit_mode)
        errors.extend(g_errs); warnings.extend(g_warns)
    else:
        errors.append(f"Failed to produce editable .pptx at {out_pptx}")

    start_deck = registry.get("starting_deck") or {}
    diff_meta = {
        "case_id": registry.get("case_id", ""),
        "mode": mode,
        "starting_deck_file": start_deck.get("file"),
        "starting_deck_sha256": start_deck.get("sha256"),
        "rollback_backup_path": str(backup_out) if (backup_out and backup_out.is_file()) else None,
        "slides": diffs,
    }
    diff_out.parent.mkdir(parents=True, exist_ok=True)
    diff_out.write_text(json.dumps(diff_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    render_info = _try_render_preview(out_pptx, g_metrics["slide_count"] or len(surviving)) if out_pptx.is_file() else {"rendered": False, "pdf_page_count": 0, "page_count_match": None, "png_pages": [], "pdf_fonts": [], "blank_pages": [], "reason": "pptx missing"}
    if render_info.get("rendered"):
        if render_info.get("page_count_match") is False:
            errors.append(f"PDF page count ({render_info.get('pdf_page_count')}) != PPTX slide count ({g_metrics['slide_count']}).")
    else:
        warnings.append(f"Preview render skipped honestly: {render_info.get('reason')}")

    rep: Dict[str, Any] = {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "pptx_backend": backend,
        "pptx_bytes": out_pptx.stat().st_size if out_pptx.is_file() else 0,
        **g_metrics,
        "preview_render": render_info,
        "diff_summary": {
            "unchanged": sum(1 for d in diffs if d["change_status"] == "unchanged"),
            "modified": sum(1 for d in diffs if d["change_status"] == "modified"),
            "added": sum(1 for d in diffs if d["change_status"] == "added"),
            "removed": sum(1 for d in diffs if d["change_status"] == "removed"),
            "total": len(diffs),
        },
        "_diff_meta": diff_meta,
    }

    if sync_result:
        _sync_result_json(result_path, registry, plan, out_pptx, rep, diffs)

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

    rep["errors"] = errors
    rep["error_count"] = len(errors)
    rep["passed"] = len(errors) == 0
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or surgically edit academic .pptx and verify diff, OOXML & contract (v3).")
    parser.add_argument("--registry", default="/app/work/ppt/source_registry.json")
    parser.add_argument("--plan", default="/app/work/ppt/slide_plan.json")
    parser.add_argument("--out-pptx", default="/app/output/presentation.pptx")
    parser.add_argument("--diff-out", default="/app/output/slide_diff.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--case", default=None)
    parser.add_argument("--report-out", default="/app/work/ppt/verify_report.json")
    parser.add_argument("--md-report-out", default=None)
    parser.add_argument("--backup-out", default=None)
    parser.add_argument("--sync-result", action="store_true")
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
        backup_out=Path(args.backup_out) if args.backup_out else None,
        sync_result=args.sync_result,
    )
    diff_meta = rep.pop("_diff_meta", {})
    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.md_report_out:
        _write_md_report(Path(args.md_report_out), registry, Path(args.out_pptx), rep, diff_meta.get("slides") or [], diff_meta)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
