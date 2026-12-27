#!/usr/bin/env python3
"""
inspect_template.py — Comprehensive v3 analyzer for ppt-template-layout-adapt (ppt-710fbc72).
Extracts:
  - Reliable template vs. starting-deck disambiguation (CLI flags, case.json, task.md, OOXML heuristics)
  - Template .pptx slide_size, theme Latin/EA/CS fonts, full theme_colors, slideMaster background & safe_zone
  - Every slideLayout index/type/name/placeholders (with master box fallback) & inferred semantic role
  - Local font availability via `fc-list` (when installed)
  - Starting deck slides, native tables (<a:tbl>), speaker notes, per-slide media mapping & baseline_issues
  - Full manuscript/material text extraction (.pdf, .docx, .md, .txt, .tex, .csv, .tsv) to extracted_sources/
  - Embedded PDF images (when pymupdf/fitz is available) + standalone figures with natural dimensions
  - Task constraints (slide_count_rule, duration_minutes, target_audience, required_output_files, contract_keys)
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
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


FIG_RE = re.compile(r"\b((?:Fig(?:ure)?\.?|Scheme|Chart)\s*[A-Za-z]?\d+[A-Za-z]?)\b|(图\s*\d+[A-Za-z]?)", re.I)
TAB_RE = re.compile(r"\b(Table\s*[A-Za-z]?\d+[A-Za-z]?)\b|(表\s*\d+[A-Za-z]?)", re.I)
SECRET_RE = re.compile(r"(api[_-]?key|token|secret|password|credential|auth)", re.I)

NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
NS_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
NS_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _img_dims(data: bytes) -> Optional[Tuple[int, int]]:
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


def _extract_contract_keys(case_data: Dict[str, Any]) -> List[str]:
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
        for x in oc:
            keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))
    return sorted(keys)


def _autocrop_vector_figure_region(page_png: Path, out_crop: Path) -> Optional[Dict[str, Any]]:
    """Detect non-prose vector figure region on a rendered PDF page (aspect-ratio filtered)."""
    try:
        from PIL import Image  # type: ignore

        im = Image.open(page_png).convert("RGB")
        gray = im.convert("L")
        w, h = im.size
        if w < 120 or h < 120:
            return None
        pix = gray.load()
        sx = max(1, w // 240)
        row_ink = [sum(1 for x in range(0, w, sx) if pix[x, y] < 242) / max(1, len(range(0, w, sx))) for y in range(h)]
        bands, in_b, st_y = [], False, 0
        for y, r in enumerate(row_ink):
            if r > 0.015 and not in_b:
                in_b, st_y = True, y
            elif r <= 0.015 and in_b:
                if (y - st_y) >= int(h * 0.14):
                    bands.append((st_y, y))
                in_b = False
        if in_b and (h - st_y) >= int(h * 0.14):
            bands.append((st_y, h))
        if not bands:
            return None
        y0, y1 = max(bands, key=lambda b: b[1] - b[0])
        pad = 10
        y0, y1 = max(0, y0 - pad), min(h, y1 + pad)
        xs = [x for x in range(0, w, max(1, w // 320)) if any(pix[x, yy] < 242 for yy in range(y0, y1, max(1, (y1 - y0) // 120)))]
        x0, x1 = max(0, (min(xs) - pad) if xs else 0), min(w, (max(xs) + pad) if xs else w)
        cw, ch = x1 - x0, y1 - y0
        if cw < 120 or ch < 100:
            return None
        aspect = cw / max(1.0, float(ch))
        if aspect < 0.45 or aspect > 3.2:
            return None
        cropped = im.crop((x0, y0, x1, y1))
        out_crop.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(out_crop)
        return {"file": str(out_crop.resolve()), "name": out_crop.name, "dimensions": [cropped.width, cropped.height], "extraction_mode": "vector_page_crop"}
    except Exception:
        return None


def _read_pdf_text(pdf_path: Path, media_out_dir: Optional[Path] = None) -> Tuple[str, str, List[Dict[str, Any]]]:
    extracted_imgs: List[Dict[str, Any]] = []
    if importlib.util.find_spec("fitz") is not None:
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(pdf_path))
            txt = "\n\n".join(page.get_text("text") for page in doc)
            if media_out_dir is not None:
                seen_xrefs: Set[int] = set()
                for pno, page in enumerate(doc, 1):
                    ptxt_pg = page.get_text("text")
                    before_n = len(extracted_imgs)
                    for img_info in page.get_images(full=True):
                        xref = img_info[0]
                        if xref in seen_xrefs:
                            continue
                        seen_xrefs.add(xref)
                        try:
                            base = doc.extract_image(xref)
                            w, h = int(base.get("width", 0)), int(base.get("height", 0))
                            ext = str(base.get("ext", "")).lower()
                            raw = base.get("image")
                            if raw and w >= 120 and h >= 120 and ext in {"png", "jpg", "jpeg"}:
                                media_out_dir.mkdir(parents=True, exist_ok=True)
                                dst = media_out_dir / f"{pdf_path.stem}_p{pno}_x{xref}.{ext}"
                                dst.write_bytes(raw)
                                extracted_imgs.append(
                                    {"file": str(dst), "name": dst.name, "source": f"{pdf_path.name}#page{pno}", "dimensions": [w, h]}
                                )
                        except Exception:
                            continue
                    # Filtered vector-plot fallback: only when 0 bitmaps, caption match, and >= 8 vector drawings
                    if len(extracted_imgs) == before_n and re.search(r"\b(?:Fig(?:ure)?\.?|Scheme)\s*\d+|图\s*\d+", ptxt_pg, re.I):
                        try:
                            if len(page.get_drawings()) >= 8:
                                rdir = media_out_dir.parent / "pdf_page_renders"
                                rdir.mkdir(parents=True, exist_ok=True)
                                fpng = rdir / f"{pdf_path.stem}_p{pno}.png"
                                page.get_pixmap(dpi=180).save(str(fpng))
                                cm = _autocrop_vector_figure_region(fpng, media_out_dir / f"{pdf_path.stem}_p{pno}_vecfig.png")
                                if cm:
                                    cm["source"] = f"{pdf_path.name}#page{pno}"
                                    extracted_imgs.append(cm)
                        except Exception:
                            continue
            return txt, "pymupdf", extracted_imgs
        except Exception:
            pass
    for mod in ("pypdf", "PyPDF2"):
        if importlib.util.find_spec(mod) is not None:
            try:
                m = __import__(mod)
                reader = m.PdfReader(str(pdf_path))
                txt = "\n\n".join((p.extract_text() or "") for p in reader.pages)
                return txt, mod, extracted_imgs
            except Exception:
                pass
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=60)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout, "pdftotext", extracted_imgs
        except Exception:
            pass
    return "", "unavailable", extracted_imgs


def _read_docx_text(docx_path: Path) -> str:
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            root = ET.fromstring(zf.read("word/document.xml"))
        blocks: List[str] = []
        body = root.find(f"{NS_W}body")
        if body is None:
            return ""
        for child in body:
            tag = child.tag.split("}")[-1]
            if tag == "p":
                txt = "".join(t.text or "" for t in child.iter(f"{NS_W}t")).strip()
                if txt:
                    blocks.append(txt)
            elif tag == "tbl":
                for row in child.findall(f"{NS_W}tr"):
                    cells = []
                    for tc in row.findall(f"{NS_W}tc"):
                        ct = " ".join("".join(t.text or "" for t in p.iter(f"{NS_W}t")).strip() for p in tc.findall(f".//{NS_W}p"))
                        cells.append(ct.strip())
                    if any(cells):
                        blocks.append(" | ".join(cells))
        return "\n".join(blocks)
    except Exception:
        return ""


def _resolve_color_node(node: Optional[ET.Element], theme_colors: Dict[str, str]) -> Optional[str]:
    if node is None:
        return None
    srgb = node.find(f".//{NS_A}srgbClr")
    if srgb is not None and srgb.attrib.get("val"):
        return "#" + srgb.attrib["val"].upper()
    sysc = node.find(f".//{NS_A}sysClr")
    if sysc is not None and sysc.attrib.get("lastClr"):
        return "#" + sysc.attrib["lastClr"].upper()
    schm = node.find(f".//{NS_A}schemeClr")
    if schm is not None and schm.attrib.get("val"):
        key = schm.attrib["val"]
        alias = {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}.get(key, key)
        if alias in theme_colors:
            return theme_colors[alias]
    return None


def _infer_layout_role(layout_name: str, layout_type: str, phs: List[Dict[str, Any]]) -> str:
    low_name = layout_name.lower()
    low_type = layout_type.lower()
    types = [str(p.get("type", "")).lower() for p in phs]
    body_count = sum(1 for t in types if t in {"body", "obj", "pic", "tbl", "chart"})

    if low_type in {"title", "cttitle"} or "title slide" in low_name or "cover" in low_name or "封面" in layout_name:
        return "cover"
    if "ctrtitle" in types or ("title" in types and "subtitle" in types and body_count == 0):
        return "cover"
    if low_type == "sechdr" or "section" in low_name or "过渡" in layout_name or "章节" in layout_name:
        return "section"
    if "pic" in types or "picture" in low_name or "caption" in low_name or "图" in layout_name:
        return "picture_caption"
    if low_type == "twoobj" or "two" in low_name or "comparison" in low_name or "双栏" in layout_name or body_count >= 2:
        return "two_column"
    if low_type == "blank" or "blank" in low_name or "空白" in layout_name or not phs:
        return "blank"
    return "content"


def _check_font_availability(theme_fonts: Dict[str, str]) -> Dict[str, Any]:
    fc_list = shutil.which("fc-list")
    if not fc_list:
        return {"checked": False, "reason": "fc-list not installed", "installed": {}, "missing": []}
    try:
        proc = subprocess.run([fc_list, ":", "family"], capture_output=True, text=True, timeout=15)
        if proc.returncode != 0:
            return {"checked": False, "reason": f"fc-list exit={proc.returncode}", "installed": {}, "missing": []}
        avail_set: Set[str] = set()
        for line in proc.stdout.splitlines():
            for fam in line.split(","):
                f = fam.strip().lower()
                if f:
                    avail_set.add(f)
        installed: Dict[str, bool] = {}
        missing: List[str] = []
        for k, v in theme_fonts.items():
            if not v or v.startswith("+"):
                continue
            ok = v.lower() in avail_set
            installed[f"{k}:{v}"] = ok
            if not ok and v not in missing:
                missing.append(v)
        return {"checked": True, "installed": installed, "missing": missing}
    except Exception as exc:
        return {"checked": False, "reason": str(exc), "installed": {}, "missing": []}


def _parse_placeholder_list(root: ET.Element) -> List[Dict[str, Any]]:
    phs: List[Dict[str, Any]] = []
    for sp in root.iter(f"{NS_P}sp"):
        ph = sp.find(f".//{NS_P}ph")
        if ph is None:
            continue
        cnv = sp.find(f".//{NS_P}cNvPr")
        ph_name = cnv.attrib.get("name", "") if cnv is not None else ""
        xfrm = sp.find(f".//{NS_A}xfrm")
        box = None
        if xfrm is not None:
            off, ext = xfrm.find(f"{NS_A}off"), xfrm.find(f"{NS_A}ext")
            if off is not None and ext is not None:
                box = {
                    "x": int(off.attrib.get("x", 0)),
                    "y": int(off.attrib.get("y", 0)),
                    "cx": int(ext.attrib.get("cx", 0)),
                    "cy": int(ext.attrib.get("cy", 0)),
                }
        idx_raw = ph.attrib.get("idx")
        try:
            idx_val: Optional[int] = int(idx_raw) if idx_raw is not None else None
        except ValueError:
            idx_val = None
        phs.append(
            {
                "type": ph.attrib.get("type", "body"),
                "idx": idx_val if idx_val is not None else 0,
                "name": ph_name,
                "box": box,
            }
        )
    return phs


def _inspect_pptx_ooxml(pptx_path: Path, media_out_dir: Optional[Path] = None) -> Dict[str, Any]:
    prof: Dict[str, Any] = {
        "file": pptx_path.name,
        "path": str(pptx_path),
        "slide_size": {"width_emu": 12192000, "height_emu": 6858000, "aspect_ratio": "16:9"},
        "safe_zone": {},
        "theme_fonts": {},
        "theme_colors": {},
        "master_background": "#FFFFFF",
        "layouts": [],
        "slides": [],
        "extracted_media": [],
        "baseline_issues": [],
    }
    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = set(zf.namelist())
        if "ppt/presentation.xml" in names:
            pr = ET.fromstring(zf.read("ppt/presentation.xml"))
            ssz = pr.find(f"{NS_P}sldSz")
            if ssz is not None:
                sw = int(ssz.attrib.get("cx", 12192000))
                sh = int(ssz.attrib.get("cy", 6858000))
                ratio_str = f"{sw / max(1, sh):.2f}:1"
                if abs(sw / max(1, sh) - 16 / 9) < 0.03:
                    ratio_str = "16:9"
                elif abs(sw / max(1, sh) - 4 / 3) < 0.03:
                    ratio_str = "4:3"
                prof["slide_size"] = {"width_emu": sw, "height_emu": sh, "aspect_ratio": ratio_str}

        sw = prof["slide_size"]["width_emu"]
        sh = prof["slide_size"]["height_emu"]
        prof["safe_zone"] = {
            "left_emu": int(sw * 0.05),
            "top_emu": int(sh * 0.05),
            "width_emu": int(sw * 0.90),
            "height_emu": int(sh * 0.87),
        }

        theme_files = sorted(n for n in names if re.match(r"^ppt/theme/theme\d+\.xml$", n))
        if theme_files:
            tr = ET.fromstring(zf.read(theme_files[0]))
            for tag, prefix in (("majorFont", "major"), ("minorFont", "minor")):
                for script, s_key in (("latin", "latin"), ("ea", "ea"), ("cs", "cs")):
                    node = tr.find(f".//{NS_A}{tag}/{NS_A}{script}")
                    if node is not None and node.attrib.get("typeface"):
                        prof["theme_fonts"][f"{prefix}_{s_key}"] = node.attrib["typeface"]
            clr_scheme = tr.find(f".//{NS_A}clrScheme")
            if clr_scheme is not None:
                for child in clr_scheme:
                    cname = child.tag.split("}")[-1]
                    srgb = child.find(f"{NS_A}srgbClr")
                    sysc = child.find(f"{NS_A}sysClr")
                    if srgb is not None and srgb.attrib.get("val"):
                        prof["theme_colors"][cname] = "#" + srgb.attrib["val"].upper()
                    elif sysc is not None and sysc.attrib.get("lastClr"):
                        prof["theme_colors"][cname] = "#" + sysc.attrib["lastClr"].upper()

        master_phs: List[Dict[str, Any]] = []
        master_files = sorted(n for n in names if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml$", n))
        if master_files:
            mr = ET.fromstring(zf.read(master_files[0]))
            master_phs = _parse_placeholder_list(mr)
            bg = mr.find(f".//{NS_P}cSld/{NS_P}bg")
            resolved_bg = _resolve_color_node(bg, prof["theme_colors"])
            if resolved_bg:
                prof["master_background"] = resolved_bg

        layout_files = sorted(
            (n for n in names if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        layout_name_by_file: Dict[str, str] = {}
        for idx, lf in enumerate(layout_files):
            lr = ET.fromstring(zf.read(lf))
            csld = lr.find(f"{NS_p_csld}" if False else f"{NS_P}cSld")
            lname = csld.attrib.get("name", f"Layout_{idx}") if csld is not None else f"Layout_{idx}"
            ltype = lr.attrib.get("type", "")
            phs = _parse_placeholder_list(lr)
            for p in phs:
                if p["box"] is None:
                    fallback = next(
                        (mp for mp in master_phs if mp["type"] == p["type"] and mp["box"] is not None),
                        next((mp for mp in master_phs if mp["idx"] == p["idx"] and mp["box"] is not None), None),
                    )
                    if fallback:
                        p["box"] = fallback["box"]
            role = _infer_layout_role(lname, ltype, phs)
            layout_name_by_file[lf] = lname
            prof["layouts"].append(
                {
                    "index": idx,
                    "file": lf,
                    "name": lname,
                    "layout_type": ltype,
                    "role": role,
                    "placeholders": phs,
                }
            )

        media_by_target: Dict[str, Dict[str, Any]] = {}
        if media_out_dir is not None:
            for mf in sorted(n for n in names if n.startswith("ppt/media/")):
                ext = Path(mf).suffix.lower()
                if ext in {".png", ".jpg", ".jpeg"}:
                    raw = zf.read(mf)
                    media_out_dir.mkdir(parents=True, exist_ok=True)
                    dst = media_out_dir / f"{pptx_path.stem}_{Path(mf).name}"
                    dst.write_bytes(raw)
                    dims = _img_dims(raw)
                    entry = {"file": str(dst), "name": dst.name, "archive_path": mf, "dimensions": dims}
                    prof["extracted_media"].append(entry)
                    media_by_target[mf] = entry

        slide_files = sorted(
            (n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        seen_title_fonts: Set[str] = set()
        for sf in slide_files:
            sno = int(re.findall(r"\d+", sf)[-1])
            sr = ET.fromstring(zf.read(sf))
            rel_file = f"ppt/slides/_rels/slide{sno}.xml.rels"
            rels_map: Dict[str, str] = {}
            slide_layout_name = ""
            notes_target = ""
            if rel_file in names:
                rr = ET.fromstring(zf.read(rel_file))
                for rel in rr:
                    rid = rel.attrib.get("Id", "")
                    rtype = rel.attrib.get("Type", "")
                    tgt = rel.attrib.get("Target", "")
                    rels_map[rid] = tgt
                    if rtype.endswith("/slideLayout"):
                        lf_norm = tgt.replace("../", "ppt/")
                        slide_layout_name = layout_name_by_file.get(lf_norm, Path(tgt).name)
                    elif rtype.endswith("/notesSlide"):
                        notes_target = tgt.replace("../", "ppt/")

            texts: List[str] = []
            for sp in sr.iter(f"{NS_P}sp"):
                txt = "".join(t.text or "" for t in sp.iter(f"{NS_A}t")).strip()
                if txt:
                    texts.append(txt)
                xfrm = sp.find(f".//{NS_A}xfrm")
                if xfrm is not None:
                    off, ext = xfrm.find(f"{NS_A}off"), xfrm.find(f"{NS_A}ext")
                    if off is not None and ext is not None:
                        x, y = int(off.attrib.get("x", 0)), int(off.attrib.get("y", 0))
                        cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                        if x < -5000 or y < -5000 or x + cx > sw + 5000 or y + cy > sh + 5000:
                            prof["baseline_issues"].append(f"Slide {sno}: shape overflows canvas")
                cnv = sp.find(f".//{NS_P}cNvPr")
                is_title = "title" in (cnv.attrib.get("name", "") if cnv is not None else "").lower()
                for rpr in sp.iter(f"{NS_A}rPr"):
                    if "sz" in rpr.attrib and int(rpr.attrib["sz"]) < 1200:
                        prof["baseline_issues"].append(f"Slide {sno}: crushed font {int(rpr.attrib['sz'])/100:.1f} pt (<12 pt)")
                    lat = rpr.find(f"{NS_A}latin")
                    if is_title and lat is not None and lat.attrib.get("typeface"):
                        seen_title_fonts.add(lat.attrib["typeface"])

            tables: List[Dict[str, Any]] = []
            for tbl in sr.iter(f"{NS_A}tbl"):
                rows_data: List[List[str]] = []
                for tr_el in tbl.findall(f"{NS_A}tr"):
                    row_cells: List[str] = []
                    for tc in tr_el.findall(f"{NS_A}tc"):
                        ct = " ".join("".join(t.text or "" for t in p.iter(f"{NS_A}t")).strip() for p in tc.findall(f".//{NS_A}p"))
                        row_cells.append(ct.strip())
                    rows_data.append(row_cells)
                if rows_data:
                    tables.append({"headers": rows_data[0], "rows": rows_data[1:]})

            slide_media: List[Dict[str, Any]] = []
            for pic in sr.iter(f"{NS_P}pic"):
                blip = pic.find(f".//{NS_A}blip")
                xfrm = pic.find(f".//{NS_A}xfrm")
                rid = blip.attrib.get(f"{NS_R}embed") if blip is not None else None
                if rid and rid in rels_map:
                    m_arch = rels_map[rid].replace("../", "ppt/")
                    m_info = media_by_target.get(m_arch)
                    if m_info:
                        slide_media.append({"file": m_info["file"], "name": m_info["name"], "dimensions": m_info["dimensions"]})
                    if xfrm is not None and m_info and m_info.get("dimensions"):
                        ext = xfrm.find(f"{NS_A}ext")
                        dw, dh = m_info["dimensions"]
                        if ext is not None and dh > 0:
                            cx, cy = int(ext.attrib.get("cx", 0)), int(ext.attrib.get("cy", 0))
                            if cy > 0:
                                nat_r = dw / dh
                                ren_r = cx / cy
                                if abs(ren_r - nat_r) / nat_r > 0.05:
                                    prof["baseline_issues"].append(f"Slide {sno}: stretched image {m_info['name']}")

            notes_txt = ""
            nf = notes_target or f"ppt/notesSlides/notesSlide{sno}.xml"
            if nf in names:
                nr = ET.fromstring(zf.read(nf))
                notes_txt = " ".join((t.text or "").strip() for t in nr.iter(f"{NS_A}t") if (t.text or "").strip())
            if not notes_txt:
                prof["baseline_issues"].append(f"Slide {sno}: missing speaker notes")

            prof["slides"].append(
                {
                    "slide_no": sno,
                    "layout_name": slide_layout_name,
                    "title": texts[0] if texts else "",
                    "texts": texts,
                    "tables": tables,
                    "media_files": slide_media,
                    "notes": notes_txt,
                }
            )
        if len(seen_title_fonts) > 1:
            prof["baseline_issues"].append(f"Mixed title fonts across starting deck: {sorted(seen_title_fonts)}")
        prof["baseline_issues"] = sorted(set(prof["baseline_issues"]))
    return prof


def _disambiguate_decks(
    parsed_decks: List[Dict[str, Any]],
    case_data: Dict[str, Any],
    task_md: str,
    tmpl_arg: Optional[str],
    start_arg: Optional[str],
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    if not parsed_decks:
        return None, None

    by_name = {d["file"].lower(): d for d in parsed_decks}
    by_path = {str(Path(d["path"]).resolve()).lower(): d for d in parsed_decks}

    def _match_hint(hint: Any) -> Optional[Dict[str, Any]]:
        if not hint:
            return None
        hs = str(hint).strip()
        if not hs:
            return None
        hl = hs.lower()
        if hl in by_path:
            return by_path[hl]
        bn = Path(hs).name.lower()
        if bn in by_name:
            return by_name[bn]
        for d in parsed_decks:
            if bn and bn in d["file"].lower():
                return d
        return None

    chosen_tmpl = _match_hint(tmpl_arg)
    starting_deck = _match_hint(start_arg)

    if chosen_tmpl is None:
        for k in ("template", "template_file", "template_path", "master_template"):
            chosen_tmpl = _match_hint(case_data.get(k))
            if chosen_tmpl is not None:
                break
    if starting_deck is None:
        for k in ("starting_deck", "source_deck", "draft_deck", "input_deck", "slides_file"):
            starting_deck = _match_hint(case_data.get(k))
            if starting_deck is not None and starting_deck is not chosen_tmpl:
                break

    if chosen_tmpl is None:
        chosen_tmpl = next(
            (t for t in parsed_decks if any(k in t["file"].lower() for k in ("template", "master", "theme", "模板", "母版"))),
            None,
        )
    if starting_deck is None:
        starting_deck = next(
            (
                t
                for t in parsed_decks
                if t is not chosen_tmpl
                and any(k in t["file"].lower() for k in ("start", "draft", "source", "old", "deck", "raw", "原稿", "初稿", "草稿"))
            ),
            None,
        )

    # Fallback heuristic: template has more layouts and fewer populated content slides
    if chosen_tmpl is None:
        if len(parsed_decks) == 1:
            d0 = parsed_decks[0]
            # Check if task.md mentions adapting a starting deck without separate template or if it's a template
            if len(d0["layouts"]) >= 2 and len(d0["slides"]) <= 2:
                chosen_tmpl = d0
            elif any(k in task_md.lower() for k in ("starting deck", "原稿", "初稿")) and "template" not in task_md.lower():
                starting_deck = d0
            else:
                chosen_tmpl = d0
        else:
            chosen_tmpl = max(
                parsed_decks,
                key=lambda d: (len(d["layouts"]) * 10 - sum(len(s["texts"]) for s in d["slides"])),
            )
    if starting_deck is None and len(parsed_decks) >= 2:
        others = [d for d in parsed_decks if d is not chosen_tmpl]
        starting_deck = max(others, key=lambda d: (len(d["slides"]), sum(len(s["texts"]) for s in d["slides"])))

    return chosen_tmpl, starting_deck


def _extract_task_constraints(case_data: Dict[str, Any], task_md: str) -> Dict[str, Any]:
    blob = f"{task_md}\n{json.dumps(case_data, ensure_ascii=False)}"

    exact_slides = case_data.get("exact_slides")
    min_slides = case_data.get("min_slides")
    max_slides = case_data.get("slide_limit") or case_data.get("max_slides")

    if exact_slides is None:
        m_ex = re.search(r"(?:exactly|strictly|共|严格)\s*(\d{1,2})\s*(?:slides?|页)", blob, re.I)
        if m_ex:
            exact_slides = int(m_ex.group(1))
    if max_slides is None:
        m_max = re.search(r"(?:max(?:imum)?|up to|at most|最多|不超过)\s*(\d{1,2})\s*(?:slides?|页)", blob, re.I)
        if m_max:
            max_slides = int(m_max.group(1))
    if min_slides is None:
        m_min = re.search(r"(?:min(?:imum)?|at least|不少于|至少)\s*(\d{1,2})\s*(?:slides?|页)", blob, re.I)
        if m_min:
            min_slides = int(m_min.group(1))
    if exact_slides is None and min_slides is None and max_slides is None:
        m_rng = re.search(r"(\d{1,2})\s*[-–~至]\s*(\d{1,2})\s*(?:slides?|页)", blob, re.I)
        if m_rng:
            min_slides, max_slides = int(m_rng.group(1)), int(m_rng.group(2))

    duration_minutes = case_data.get("duration_minutes") or case_data.get("talk_duration_minutes")
    if duration_minutes is None:
        m_dur = re.search(r"(\d{1,3})\s*(?:minutes?|mins?|分钟)", blob, re.I)
        if m_dur:
            duration_minutes = int(m_dur.group(1))

    target_audience = case_data.get("target_audience") or case_data.get("audience") or ""
    if not target_audience:
        m_aud = re.search(r"(?:audience|受众|面向)[：:\s]+([^\n.;。；]{2,60})", task_md, re.I)
        if m_aud:
            target_audience = m_aud.group(1).strip()

    req_files: List[str] = []
    for m_f in re.finditer(r"(/app/output/[A-Za-z0-9_.\-/]+\.(?:pptx|pdf|json|md))", blob):
        if m_f.group(1) not in req_files:
            req_files.append(m_f.group(1))

    return {
        "slide_count_rule": {
            "exact_slides": int(exact_slides) if exact_slides is not None else None,
            "min_slides": int(min_slides) if min_slides is not None else None,
            "max_slides": int(max_slides) if max_slides is not None else None,
        },
        "duration_minutes": int(duration_minutes) if duration_minutes is not None else None,
        "target_audience": target_audience,
        "required_output_files": req_files,
    }


def _sanitize_resources(input_dir: Path) -> Dict[str, Any]:
    for cand in (
        input_dir.parent / "environment" / "resources.yaml",
        input_dir / "environment" / "resources.yaml",
        Path("/environment/resources.yaml"),
    ):
        if cand.is_file():
            tools: List[str] = []
            for line in cand.read_text(encoding="utf-8", errors="replace").splitlines():
                s = line.strip()
                if not s or s.startswith("#") or SECRET_RE.search(s):
                    continue
                if ":" in s:
                    tools.append(s)
            return {"file": str(cand), "entries": tools[:30]}
    return {}


def inspect_case(
    input_dir: Path,
    out_dir: Path,
    tmpl_arg: Optional[str] = None,
    start_arg: Optional[str] = None,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    media_dir = out_dir / "extracted_media"
    sources_dir = out_dir / "extracted_sources"
    sources_dir.mkdir(parents=True, exist_ok=True)

    pptx_files = sorted(input_dir.rglob("*.pptx"))
    parsed_decks = [_inspect_pptx_ooxml(p, media_out_dir=media_dir) for p in pptx_files]
    chosen_tmpl, starting_deck = _disambiguate_decks(parsed_decks, case_data, task_md, tmpl_arg, start_arg)

    all_text_chunks: List[str] = [task_md]
    sources: List[Dict[str, Any]] = []
    pdf_extracted_images: List[Dict[str, Any]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        rel = str(p.relative_to(input_dir))
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", rel)

        if suf in {".md", ".txt", ".tex", ".csv", ".tsv", ".json"} and p.name not in {"case.json", "input.json", "task.md"}:
            txt = p.read_text(encoding="utf-8", errors="replace")
            all_text_chunks.append(txt)
            ext_path = sources_dir / f"{safe_stem}.txt"
            ext_path.write_text(txt, encoding="utf-8")
            sources.append(
                {"file": rel, "kind": suf, "char_count": len(txt), "extracted_text_file": str(ext_path), "text_preview": txt[:4000]}
            )
        elif suf == ".docx":
            txt = _read_docx_text(p)
            all_text_chunks.append(txt)
            ext_path = sources_dir / f"{safe_stem}.txt"
            ext_path.write_text(txt, encoding="utf-8")
            sources.append(
                {"file": rel, "kind": ".docx", "char_count": len(txt), "extracted_text_file": str(ext_path), "text_preview": txt[:4000]}
            )
        elif suf == ".pdf":
            txt, engine, imgs = _read_pdf_text(p, media_out_dir=media_dir)
            all_text_chunks.append(txt)
            pdf_extracted_images.extend(imgs)
            ext_path = sources_dir / f"{safe_stem}.txt"
            ext_path.write_text(txt, encoding="utf-8")
            sources.append(
                {
                    "file": rel,
                    "kind": ".pdf",
                    "pdf_engine": engine,
                    "char_count": len(txt),
                    "extracted_text_file": str(ext_path),
                    "text_preview": txt[:6000],
                }
            )

    if starting_deck:
        for sl in starting_deck["slides"]:
            all_text_chunks.extend(sl["texts"])
            for tbl in sl.get("tables") or []:
                all_text_chunks.append(" ".join(tbl.get("headers") or []))
                for r in tbl.get("rows") or []:
                    all_text_chunks.append(" ".join(r))
            if sl["notes"]:
                all_text_chunks.append(sl["notes"])

    corpus = "\n".join(all_text_chunks)
    reg_figs = sorted({(m.group(1) or m.group(2)).strip() for m in FIG_RE.finditer(corpus)})
    reg_tabs = sorted({(m.group(1) or m.group(2)).strip() for m in TAB_RE.finditer(corpus)})

    input_images: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            input_images.append(
                {"file": str(p), "name": p.name, "rel_path": str(p.relative_to(input_dir)), "dimensions": _img_dims(p.read_bytes())}
            )
    if starting_deck:
        input_images.extend(starting_deck.get("extracted_media") or [])
    input_images.extend(pdf_extracted_images)

    constraints = _extract_task_constraints(case_data, task_md)
    slide_limit = constraints["slide_count_rule"]["max_slides"] or constraints["slide_count_rule"]["exact_slides"]
    font_avail = _check_font_availability((chosen_tmpl or {}).get("theme_fonts") or {})

    profile = {
        "case_id": case_data.get("case_id") or "",
        "slide_limit": slide_limit,
        "constraints": constraints,
        "template": chosen_tmpl,
        "starting_deck": starting_deck,
        "font_availability": font_avail,
        "all_pptx_files": [t["file"] for t in parsed_decks],
        "registered_figures": reg_figs,
        "registered_tables": reg_tabs,
        "available_images": input_images,
        "output_contract": case_data.get("output_contract") or {},
        "contract_keys": _extract_contract_keys(case_data),
        "text_sources": sources,
        "resources": _sanitize_resources(input_dir),
        "task_md_excerpt": task_md[:3000],
    }
    (out_dir / "template_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    layout_lines = []
    for l in (chosen_tmpl or {}).get("layouts") or []:
        ph_desc = ", ".join(f"{p['type']}(idx={p['idx']})" for p in l["placeholders"])
        layout_lines.append(f"  - `index={l['index']}` | name=`{l['name']}` | role=`{l['role']}` | placeholders=[{ph_desc}]")

    img_lines = [
        f"  - `{im.get('name') or Path(im['file']).name}` -> `{im['file']}` (dims={im.get('dimensions')})"
        for im in input_images[:15]
    ]
    src_lines = [
        f"  - `{s['file']}` ({s['kind']}, {s.get('char_count', 0)} chars) -> `{s.get('extracted_text_file', '')}`"
        for s in sources
    ]

    digest = [
        f"# Template Adaptation Digest (`{profile['case_id']}`)",
        f"- **Template**: `{chosen_tmpl['file'] if chosen_tmpl else 'None'}` | Size: `{chosen_tmpl['slide_size'] if chosen_tmpl else '16:9 default'}` | Master BG: `{chosen_tmpl.get('master_background') if chosen_tmpl else '#FFFFFF'}`",
        f"- **Theme Fonts**: `{chosen_tmpl['theme_fonts'] if chosen_tmpl else {}}` | Missing local fonts: `{font_avail.get('missing', [])}`",
        f"- **Theme Colors**: `{chosen_tmpl['theme_colors'] if chosen_tmpl else {}}`",
        f"- **Starting Deck**: `{starting_deck['file'] if starting_deck else 'None'}` ({len(starting_deck['slides']) if starting_deck else 0} slides)",
        f"- **Baseline Issues in Starting Deck**: `{starting_deck.get('baseline_issues', []) if starting_deck else []}`",
        f"- **Constraints**: slide_rule=`{constraints['slide_count_rule']}` | duration=`{constraints['duration_minutes']}` min | audience=`{constraints['target_audience']}` | required_outputs=`{constraints['required_output_files']}`",
        f"- **Contract Keys**: `{profile['contract_keys']}`",
        f"- **Registered Figures**: `{reg_figs[:25]}` | **Tables**: `{reg_tabs[:25]}`",
        "",
        "## Template Slide Layouts",
        *(layout_lines or ["  - (None)"]),
        "",
        "## Full Extracted Text Sources (Read these files before authoring `adapt_plan.json`)",
        *(src_lines or ["  - (None)"]),
        "",
        "## Available Real Images",
        *(img_lines or ["  - (None)"]),
        "",
        "## Next Step Command",
        "```bash",
        "python3 /skills/weekly-skill/scripts/adapt_and_audit_deck.py \\",
        "  --profile /app/work/ppt/template_profile.json \\",
        "  --plan /app/work/ppt/adapt_plan.json \\",
        "  --out-pptx /app/output/adapted_presentation.pptx \\",
        "  --result /app/output/result.json \\",
        "  --report-out /app/work/ppt/layout_audit.json \\",
        "  --md-report-out /app/output/adaptation_report.md \\",
        "  --sync-result",
        "```",
    ]
    (out_dir / "template_digest.md").write_text("\n".join(digest) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect PPT template masters, starting deck, PDFs/DOCX & media.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/ppt")
    parser.add_argument("--template-file", default=None, help="Optional explicit template .pptx filename/path")
    parser.add_argument("--starting-deck-file", default=None, help="Optional explicit starting deck .pptx filename/path")
    args = parser.parse_args()
    prof = inspect_case(
        Path(args.input_dir),
        Path(args.out_dir),
        tmpl_arg=args.template_file,
        start_arg=args.starting_deck_file,
    )
    print(
        f"Profiled template case_id={prof['case_id']!r} layouts={len((prof.get('template') or {}).get('layouts', []))} "
        f"figs={len(prof['registered_figures'])} images={len(prof['available_images'])} sources={len(prof['text_sources'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
