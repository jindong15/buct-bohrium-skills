#!/usr/bin/env python3
"""
pdf_layout_parser.py — Layout-aware scientific PDF parser with multi-column
reading-order reconstruction, header/footer separation, academic structure
classification, math/symbol fidelity auditing, and provenance anchoring.

Backend cascade (highest fidelity first):
  1. PyMuPDF (fitz) — exact spans, font sizes, bold/italic, sub/sup geometry, bboxes
  2. pdfplumber     — word-level bboxes and font metadata
  3. pdftotext      — Poppler `-bbox-layout` XHTML fallback (zero Python PDF deps)
  4. pypdf          — pure-Python text fallback (bbox marked unavailable)
  5. minimal_pdf    — stdlib parser for simple uncompressed PDF text streams (self-test)
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib.util
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
}

MATH_SYMBOL_RE = re.compile(
    r"[α-ωΑ-Ω±×÷≤≥≈≠∞∫∑∏√∂∇∆∈∉⊂⊃∪∩→←↔⇒⇔∀∃°µμλσπθβγδεηκρτφψωΩ]"
)
CID_GARBLE_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")

FIGURE_CAPTION_RE = re.compile(
    r"^(?:Fig(?:ure)?\.?|FIG(?:URE)?\.?|图|附图)\s*[A-Za-z]?\d+(?:[.\-]\d+)?\b"
)
TABLE_CAPTION_RE = re.compile(
    r"^(?:Tab(?:le)?\.?|TABLE|表|附表)\s*[A-Za-z]?\d+(?:[.\-]\d+)?\b"
)
EQUATION_NUM_RE = re.compile(r"\(\s*[A-Za-z]?\d+(?:\.\d+)?[a-z]?\s*\)\s*$")
PAGE_NUM_RE = re.compile(
    r"^(?:page\s*)?[-–—]?\s*(?:\d+|[ivxlcdm]+)\s*(?:/\s*\d+)?\s*[-–—]?$",
    re.IGNORECASE,
)
SECTION_HEADING_RE = re.compile(
    r"^[■▪●◆•]?\s*(?:"
    r"(?P<num>\d+(?:\.\d+){0,3})\.?\s+(?P<title>\S.+)"
    r"|(?P<roman>[IVX]+)\.\s+(?P<rtitle>\S.+)"
    r"|(?P<appendix>Appendix\s+[A-Z](?:\.\d+)?)[:.\s]+(?P<atitle>\S.+)"
    r"|(?P<named>Abstract|Conspectus|Summary|摘要|Introduction|引言|Related\s+Work|相关工作|Background|背景"
    r"|Methods?|Methodology|Materials?\s+and\s+Methods?|方法|实验|Experiments?"
    r"|Results?|Results?\s+and\s+Discussion|结果|Discussion|讨论|Limitations?|局限性"
    r"|Conclusion(?:s)?(?:\s+and\s+Outlook|\s+and\s+Perspectives?)?|Outlook|结论|结语"
    r"|Author\s+Information|Acknowledg(?:e)?ments?|致谢|References|Bibliography|参考文献"
    r"|Supporting\s+Information|Supplementary\s+Material|Appendix|附录)\s*:?$"
    r")",
    re.IGNORECASE,
)
WATERMARK_RE = re.compile(
    r"^(?:Downloaded\s+from\s+|See\s+https?://pubs\.acs\.org/sharingguidelines|Published\s+online|©\s*\d{4}\s+American\s+Chemical\s+Society)",
    re.IGNORECASE,
)
REF_SPLIT_RE = re.compile(r"(?=(?:^|\s)(?:\(\d{1,3}\)|\[\d{1,3}\])\s+[A-Z\u4e00-\u9fff])")
FOOTNOTE_START_RE = re.compile(r"^(?:[\*†‡§¶]|\d{1,2}\s+[A-Za-z\u4e00-\u9fff]|Corresponding\s+author|E-?mail:|通讯作者)", re.IGNORECASE)
TERMINAL_PUNCT_RE = re.compile(r"[.?!。！？:：;；\"'”’\)\]]\s*$")


@dataclasses.dataclass
class RawBlock:
    page: int
    bbox: Optional[List[float]]  # [x0, y0, x1, y1]
    text_verbatim: str
    lines: List[str]
    font_size: Optional[float] = None
    is_bold: bool = False
    is_italic: bool = False
    is_accent_color: bool = False
    has_sub_or_sup: bool = False
    extraction_method: str = "unknown"


@dataclasses.dataclass
class RawPage:
    page: int
    width: float
    height: float
    blocks: List[RawBlock]
    image_count: int = 0
    drawing_count: int = 0
    rotation: int = 0


def normalize_text(text: str) -> str:
    """Apply conservative normalization: ligatures and soft line-break de-hyphenation."""
    out = text
    for k, v in LIGATURE_MAP.items():
        out = out.replace(k, v)
    # Remove soft hyphens
    out = out.replace("\u00ad", "")
    # De-hyphenate word split across lines: "algo-\nrithm" -> "algorithm"
    # Preserve genuine hyphenated compounds when next line starts uppercase or digit
    out = re.sub(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})", r"\1\2", out)
    # Join wrapped lines within a paragraph cleanly
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if not lines:
        return ""
    joined = lines[0]
    for nxt in lines[1:]:
        # Avoid inserting spaces between CJK characters
        if joined and nxt and _is_cjk(joined[-1]) and _is_cjk(nxt[0]):
            joined += nxt
        else:
            joined += " " + nxt
    return re.sub(r"[ \t]{2,}", " ", joined).strip()


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or 0x3000 <= code <= 0x303F
        or 0xFF00 <= code <= 0xFFEF
    )


def _check_pdf_header_and_encryption(pdf_path: Path) -> Tuple[bool, Optional[str], Optional[str]]:
    """Return (ok, error_code, message)."""
    if not pdf_path.is_file():
        return False, "file_not_found", f"PDF file does not exist: {pdf_path}"
    size = pdf_path.stat().st_size
    if size == 0:
        return False, "empty_file", f"PDF file is empty (0 bytes): {pdf_path}"
    with pdf_path.open("rb") as fh:
        head = fh.read(4096)
    if b"%PDF-" not in head[:1024]:
        return False, "invalid_pdf_header", "File does not start with a valid %PDF- signature."
    return True, None, None


# ---------------------------------------------------------------------------
# Extraction Backends
# ---------------------------------------------------------------------------

def _extract_with_fitz(pdf_path: Path) -> Tuple[List[RawPage], Dict[str, Any]]:
    try:
        import pymupdf as fitz  # type: ignore
    except ImportError:
        import fitz  # type: ignore

    doc = fitz.open(str(pdf_path))
    if doc.needs_pass:
        doc.close()
        raise PermissionError("PDF is password-protected / encrypted and requires a password.")

    meta = {
        "backend": "fitz",
        "backend_version": getattr(fitz, "__version__", "unknown"),
        "num_pages": len(doc),
        "pdf_metadata": {k: str(v) for k, v in (doc.metadata or {}).items() if v},
        "toc": doc.get_toc(simple=True) or [],
        "bbox_available": True,
    }

    pages: List[RawPage] = []
    for idx in range(len(doc)):
        page = doc[idx]
        rect = page.rect
        page_w = float(rect.width)
        raw_dict = page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)
        blocks: List[RawBlock] = []

        for b in raw_dict.get("blocks", []):
            if b.get("type", 0) != 0:
                continue

            # Parse line-level geometry and typography first so we can cleanly split
            # publisher blocks where PyMuPDF merged a heading/caption/cross-column line
            # into an adjacent paragraph.
            parsed_lines: List[Dict[str, Any]] = []
            for ln in b.get("lines", []):
                spans = ln.get("spans", [])
                if not spans:
                    continue
                ln_text_parts: List[str] = []
                ln_sizes: List[float] = []
                ln_origins: List[float] = []
                ln_fonts: Counter = Counter()
                ln_colors: Counter = Counter()
                bold_ch = 0
                italic_ch = 0
                tot_ch = 0
                ln_sub_sup = False

                non_empty_spans = [s for s in spans if s.get("text", "").strip()]
                med_size = statistics.median([float(s.get("size", 0.0)) for s in non_empty_spans]) if non_empty_spans else 0.0
                med_y = statistics.median([float(s.get("origin", [0, 0])[1]) for s in non_empty_spans]) if non_empty_spans else 0.0

                for s in spans:
                    txt = s.get("text", "")
                    if not txt:
                        continue
                    ln_text_parts.append(txt)
                    stripped = txt.strip()
                    if stripped:
                        sz = float(s.get("size", 0.0))
                        ln_sizes.append(sz)
                        ln_origins.append(float(s.get("origin", [0, 0])[1]))
                        n_ch = len(stripped)
                        tot_ch += n_ch
                        flags = int(s.get("flags", 0))
                        font_name = str(s.get("font", ""))
                        font_low = font_name.lower()
                        ln_fonts[font_name] += n_ch
                        ln_colors[int(s.get("color", 0))] += n_ch
                        if (flags & 16) or "bold" in font_low or "black" in font_low or "heavy" in font_low or "demi" in font_low:
                            bold_ch += n_ch
                        if (flags & 2) or "italic" in font_low or "oblique" in font_low:
                            italic_ch += n_ch
                        if flags & 1:
                            ln_sub_sup = True
                        oy = float(s.get("origin", [0, 0])[1])
                        if med_size > 0 and sz <= 0.82 * med_size and abs(oy - med_y) >= 1.2:
                            ln_sub_sup = True

                line_str = "".join(ln_text_parts).rstrip()
                if not line_str.strip():
                    continue
                dom_color = ln_colors.most_common(1)[0][0] if ln_colors else 0
                r_c, g_c, b_c = (dom_color >> 16) & 255, (dom_color >> 8) & 255, dom_color & 255
                is_accent = (max(r_c, g_c, b_c) - min(r_c, g_c, b_c)) >= 28
                dom_font = ln_fonts.most_common(1)[0][0] if ln_fonts else ""
                lb = [float(x) for x in ln.get("bbox", b.get("bbox", [0, 0, 0, 0]))]
                parsed_lines.append({
                    "text": line_str,
                    "bbox": lb,
                    "font_size": round(statistics.median(ln_sizes), 2) if ln_sizes else None,
                    "font_name": dom_font,
                    "color": dom_color,
                    "is_accent": is_accent,
                    "is_bold": (tot_ch > 0 and bold_ch / tot_ch >= 0.6),
                    "is_italic": (tot_ch > 0 and italic_ch / tot_ch >= 0.6),
                    "has_sub_or_sup": ln_sub_sup,
                })

            if not parsed_lines:
                continue

            # Partition parsed_lines into clean sub-blocks whenever:
            # 1. A line jumps horizontally across the page midpoint (cross-column glue!)
            # 2. A line begins a Figure/Table caption or explicit publisher marker (■REFERENCES)
            # 3. Typography/accent-color flips between a heading block and regular body text
            sub_groups: List[List[Dict[str, Any]]] = [[parsed_lines[0]]]
            mid_x = page_w * 0.50
            for ln in parsed_lines[1:]:
                prev = sub_groups[-1][-1]
                cur_txt = ln["text"].strip()
                prev_txt = prev["text"].strip()
                prev_side = -1 if prev["bbox"][2] < mid_x + 15 else (1 if prev["bbox"][0] > mid_x - 15 else 0)
                cur_side = -1 if ln["bbox"][2] < mid_x + 15 else (1 if ln["bbox"][0] > mid_x - 15 else 0)
                col_jump = (prev_side != 0 and cur_side != 0 and prev_side != cur_side)
                prev_w = prev["bbox"][2] - prev["bbox"][0]
                cur_w = ln["bbox"][2] - ln["bbox"][0]
                span_jump = (abs(ln["bbox"][0] - prev["bbox"][0]) > page_w * 0.25 and max(prev_w, cur_w) > page_w * 0.55)
                starts_caption_or_marker = bool(
                    FIGURE_CAPTION_RE.match(cur_txt)
                    or TABLE_CAPTION_RE.match(cur_txt)
                    or re.match(r"^[■▪●]\s*[A-Z]", cur_txt)
                )
                grp_first_txt = sub_groups[-1][0]["text"].strip()
                prev_styled_heading = prev["is_bold"] or prev["is_accent"]
                cur_styled_heading = ln["is_bold"] or ln["is_accent"]
                prev_is_heading_line = bool(
                    len(grp_first_txt) <= 110
                    and SECTION_HEADING_RE.match(grp_first_txt)
                    and (prev_styled_heading or (prev["font_size"] or 0) > (ln["font_size"] or 0) + 0.6)
                )
                cur_is_heading_line = bool(
                    len(cur_txt) <= 110
                    and SECTION_HEADING_RE.match(cur_txt)
                    and (cur_styled_heading or (ln["font_size"] or 0) > (prev["font_size"] or 0) + 0.6)
                )
                # Keep wrapped multi-line heading together if font+color match; split when switching to body!
                same_heading_style = (prev["font_name"] == ln["font_name"] and prev["color"] == ln["color"] and prev["font_size"] == ln["font_size"])
                heading_flip = (
                    (prev_is_heading_line and not same_heading_style and not cur_styled_heading)
                    or (cur_is_heading_line and not same_heading_style)
                )

                if col_jump or span_jump or starts_caption_or_marker or heading_flip:
                    sub_groups.append([ln])
                else:
                    sub_groups[-1].append(ln)

            for grp in sub_groups:
                g_lines = [g["text"] for g in grp]
                verbatim = "\n".join(g_lines).strip()
                if not verbatim:
                    continue
                g_bbox = [
                    round(min(g["bbox"][0] for g in grp), 2),
                    round(min(g["bbox"][1] for g in grp), 2),
                    round(max(g["bbox"][2] for g in grp), 2),
                    round(max(g["bbox"][3] for g in grp), 2),
                ]
                sizes = [g["font_size"] for g in grp if g["font_size"] is not None]
                blocks.append(
                    RawBlock(
                        page=idx + 1,
                        bbox=g_bbox,
                        text_verbatim=verbatim,
                        lines=g_lines,
                        font_size=round(statistics.median(sizes), 2) if sizes else None,
                        is_bold=(sum(1 for g in grp if g["is_bold"]) / len(grp) >= 0.6),
                        is_italic=(sum(1 for g in grp if g["is_italic"]) / len(grp) >= 0.6),
                        is_accent_color=(sum(1 for g in grp if g["is_accent"]) / len(grp) >= 0.6),
                        has_sub_or_sup=any(g["has_sub_or_sup"] for g in grp),
                        extraction_method="fitz",
                    )
                )

        try:
            img_count = len(page.get_images(full=False))
        except Exception:
            img_count = 0
        try:
            draw_count = len(page.get_drawings())
        except Exception:
            draw_count = 0

        pages.append(
            RawPage(
                page=idx + 1,
                width=round(float(rect.width), 2),
                height=round(float(rect.height), 2),
                blocks=blocks,
                image_count=img_count,
                drawing_count=draw_count,
                rotation=int(page.rotation or 0),
            )
        )

    doc.close()
    return pages, meta


def _extract_with_pdfplumber(pdf_path: Path) -> Tuple[List[RawPage], Dict[str, Any]]:
    import pdfplumber  # type: ignore

    pages: List[RawPage] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        meta = {
            "backend": "pdfplumber",
            "backend_version": getattr(pdfplumber, "__version__", "unknown"),
            "num_pages": len(pdf.pages),
            "pdf_metadata": {k: str(v) for k, v in (pdf.metadata or {}).items() if v},
            "toc": [],
            "bbox_available": True,
        }
        for idx, page in enumerate(pdf.pages):
            words = page.extract_words(extra_attrs=["size", "fontname"]) or []
            # Group words into horizontal lines, then vertical blocks
            lines = _group_words_to_lines(words)
            blocks = _group_lines_to_blocks(lines, page_num=idx + 1, method="pdfplumber")
            pages.append(
                RawPage(
                    page=idx + 1,
                    width=round(float(page.width), 2),
                    height=round(float(page.height), 2),
                    blocks=blocks,
                    image_count=len(getattr(page, "images", []) or []),
                    drawing_count=len(getattr(page, "lines", []) or []) + len(getattr(page, "rects", []) or []),
                    rotation=int(getattr(page, "rotation", 0) or 0),
                )
            )
    return pages, meta


def _group_words_to_lines(words: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not words:
        return []
    sorted_w = sorted(words, key=lambda w: (round(float(w["top"]), 1), float(w["x0"])))
    lines: List[List[Dict[str, Any]]] = []
    for w in sorted_w:
        placed = False
        wy_mid = (float(w["top"]) + float(w["bottom"])) / 2.0
        for ln in reversed(lines[-8:]):
            ly_top = min(float(x["top"]) for x in ln)
            ly_bot = max(float(x["bottom"]) for x in ln)
            if ly_top - 2.0 <= wy_mid <= ly_bot + 2.0:
                # Avoid merging across huge horizontal column gaps into one line
                ln_x1 = max(float(x["x1"]) for x in ln)
                if float(w["x0"]) - ln_x1 <= 45.0:
                    ln.append(w)
                    placed = True
                    break
        if not placed:
            lines.append([w])

    out = []
    for ln in lines:
        ln.sort(key=lambda w: float(w["x0"]))
        sizes = [float(w.get("size", 10.0)) for w in ln if w.get("size")]
        fonts = [str(w.get("fontname", "")).lower() for w in ln]
        out.append({
            "x0": min(float(w["x0"]) for w in ln),
            "y0": min(float(w["top"]) for w in ln),
            "x1": max(float(w["x1"]) for w in ln),
            "y1": max(float(w["bottom"]) for w in ln),
            "text": " ".join(str(w["text"]) for w in ln),
            "font_size": round(statistics.median(sizes), 2) if sizes else None,
            "is_bold": any("bold" in f for f in fonts),
            "is_italic": any("italic" in f or "oblique" in f for f in fonts),
        })
    return out


def _group_lines_to_blocks(lines: List[Dict[str, Any]], page_num: int, method: str) -> List[RawBlock]:
    if not lines:
        return []
    lines.sort(key=lambda ln: (round(ln["x0"] / 30.0), ln["y0"]))
    clusters: List[List[Dict[str, Any]]] = []
    for ln in lines:
        attached = False
        for cl in reversed(clusters[-12:]):
            prev = cl[-1]
            # Check horizontal overlap & vertical proximity
            overlap_x = min(prev["x1"], ln["x1"]) - max(prev["x0"], ln["x0"])
            min_w = max(1.0, min(prev["x1"] - prev["x0"], ln["x1"] - ln["x0"]))
            v_gap = ln["y0"] - prev["y1"]
            line_h = max(8.0, prev["y1"] - prev["y0"])
            same_size = (
                prev["font_size"] is None
                or ln["font_size"] is None
                or abs(prev["font_size"] - ln["font_size"]) <= 1.2
            )
            if overlap_x / min_w >= 0.25 and -3.0 <= v_gap <= line_h * 0.85 and same_size:
                cl.append(ln)
                attached = True
                break
        if not attached:
            clusters.append([ln])

    blocks: List[RawBlock] = []
    for cl in clusters:
        cl.sort(key=lambda ln: (ln["y0"], ln["x0"]))
        txt_lines = [ln["text"] for ln in cl if ln["text"].strip()]
        if not txt_lines:
            continue
        sizes = [ln["font_size"] for ln in cl if ln["font_size"] is not None]
        blocks.append(
            RawBlock(
                page=page_num,
                bbox=[
                    round(min(ln["x0"] for ln in cl), 2),
                    round(min(ln["y0"] for ln in cl), 2),
                    round(max(ln["x1"] for ln in cl), 2),
                    round(max(ln["y1"] for ln in cl), 2),
                ],
                text_verbatim="\n".join(txt_lines),
                lines=txt_lines,
                font_size=round(statistics.median(sizes), 2) if sizes else None,
                is_bold=all(ln["is_bold"] for ln in cl),
                is_italic=all(ln["is_italic"] for ln in cl),
                extraction_method=method,
            )
        )
    return blocks


def _extract_with_pdftotext_bbox(pdf_path: Path) -> Tuple[List[RawPage], Dict[str, Any]]:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        raise RuntimeError("pdftotext is not installed")
    proc = subprocess.run(
        [pdftotext, "-bbox-layout", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or "").strip()
        if "password" in err.lower() or "encrypt" in err.lower():
            raise PermissionError(f"PDF appears encrypted: {err}")
        raise RuntimeError(f"pdftotext failed (code {proc.returncode}): {err}")

    root = ET.fromstring(proc.stdout)
    ns = ""
    if root.tag.startswith("{"):
        ns = root.tag.split("}")[0] + "}"

    pages: List[RawPage] = []
    for p_idx, p_el in enumerate(root.findall(f".//{ns}page"), start=1):
        w = float(p_el.attrib.get("width", 612.0))
        h = float(p_el.attrib.get("height", 792.0))
        blocks: List[RawBlock] = []
        for b_el in p_el.findall(f".//{ns}block"):
            b_lines: List[str] = []
            for ln_el in b_el.findall(f".//{ns}line"):
                words = [(w_el.text or "") for w_el in ln_el.findall(f".//{ns}word") if (w_el.text or "").strip()]
                if words:
                    b_lines.append(" ".join(words))
            verbatim = "\n".join(b_lines).strip()
            if not verbatim:
                continue
            bbox = [
                round(float(b_el.attrib.get("xMin", 0.0)), 2),
                round(float(b_el.attrib.get("yMin", 0.0)), 2),
                round(float(b_el.attrib.get("xMax", 0.0)), 2),
                round(float(b_el.attrib.get("yMax", 0.0)), 2),
            ]
            # Estimate font size from average line height
            line_els = b_el.findall(f".//{ns}line")
            heights = [
                float(le.attrib.get("yMax", 0.0)) - float(le.attrib.get("yMin", 0.0))
                for le in line_els
                if float(le.attrib.get("yMax", 0.0)) > float(le.attrib.get("yMin", 0.0))
            ]
            est_fs = round(statistics.median(heights) * 0.85, 2) if heights else None
            blocks.append(
                RawBlock(
                    page=p_idx,
                    bbox=bbox,
                    text_verbatim=verbatim,
                    lines=b_lines,
                    font_size=est_fs,
                    extraction_method="pdftotext_bbox",
                )
            )
        pages.append(RawPage(page=p_idx, width=round(w, 2), height=round(h, 2), blocks=blocks))

    meta = {
        "backend": "pdftotext_bbox",
        "backend_version": "poppler-pdftotext",
        "num_pages": len(pages),
        "pdf_metadata": {},
        "toc": [],
        "bbox_available": True,
    }
    return pages, meta


def _extract_with_pypdf(pdf_path: Path) -> Tuple[List[RawPage], Dict[str, Any]]:
    import pypdf  # type: ignore

    reader = pypdf.PdfReader(str(pdf_path))
    if reader.is_encrypted:
        try:
            res = reader.decrypt("")
            if res == 0:
                raise PermissionError("PDF is password-protected / encrypted.")
        except Exception as exc:
            raise PermissionError(f"PDF is encrypted and could not be decrypted: {exc}") from exc

    pages: List[RawPage] = []
    for idx, page in enumerate(reader.pages, start=1):
        box = page.mediabox
        w = float(box.width)
        h = float(box.height)
        text = page.extract_text() or ""
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        blocks = [
            RawBlock(
                page=idx,
                bbox=None,
                text_verbatim=p,
                lines=p.splitlines(),
                extraction_method="pypdf",
            )
            for p in paras
        ]
        pages.append(RawPage(page=idx, width=round(w, 2), height=round(h, 2), blocks=blocks))

    meta = {
        "backend": "pypdf",
        "backend_version": getattr(pypdf, "__version__", "unknown"),
        "num_pages": len(pages),
        "pdf_metadata": {k.lstrip("/"): str(v) for k, v in (reader.metadata or {}).items() if v},
        "toc": [],
        "bbox_available": False,
    }
    return pages, meta


def _extract_with_minimal_pdf(pdf_path: Path) -> Tuple[List[RawPage], Dict[str, Any]]:
    """
    Pure-stdlib fallback for uncompressed PDF content streams (BT ... ET).
    Allows self-tests and emergency environments without fitz/pdfplumber/pdftotext
    to exercise layout reconstruction and contract validation end-to-end.
    """
    raw_bytes = pdf_path.read_bytes()
    if b"/Encrypt" in raw_bytes:
        raise PermissionError("PDF contains /Encrypt dictionary and requires decryption.")
    text_blob = raw_bytes.decode("latin-1", errors="ignore")

    # Find page MediaBox dimensions if declared
    mb_match = re.search(r"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", text_blob)
    page_w = float(mb_match.group(3)) if mb_match else 612.0
    page_h = float(mb_match.group(4)) if mb_match else 792.0

    # Extract each stream that contains BT ... ET
    streams = re.findall(r"stream\r?\n(.*?)\r?\nendstream", text_blob, flags=re.DOTALL)
    pages: List[RawPage] = []
    page_idx = 0
    for st in streams:
        if "BT" not in st or "ET" not in st:
            continue
        page_idx += 1
        blocks: List[RawBlock] = []
        for bt in re.findall(r"BT(.*?)ET", st, flags=re.DOTALL):
            fs_match = re.search(r"/F\d+\s+([\d.]+)\s+Tf", bt)
            font_sz = float(fs_match.group(1)) if fs_match else 10.0
            is_bold = bool(re.search(r"/F2\b|/FB", bt))
            # Extract position via Tm or Td
            pos_match = re.search(r"1\s+0\s+0\s+1\s+([\d.]+)\s+([\d.]+)\s+Tm", bt)
            if not pos_match:
                pos_match = re.search(r"([\d.]+)\s+([\d.]+)\s+Td", bt)
            x0 = float(pos_match.group(1)) if pos_match else 50.0
            y_pdf = float(pos_match.group(2)) if pos_match else 700.0
            # Convert PDF bottom-left y to top-down y
            y0 = max(0.0, page_h - y_pdf - font_sz)

            # Collect parenthesized strings inside Tj or TJ
            strs = re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)", bt)
            decoded_lines = []
            for s in strs:
                s = s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
                if s.strip():
                    decoded_lines.append(s)
            if not decoded_lines:
                continue
            verbatim = "\n".join(decoded_lines)
            est_w = min(page_w - x0 - 30.0, max(len(ln) for ln in decoded_lines) * font_sz * 0.52)
            est_h = max(font_sz * 1.25, len(decoded_lines) * font_sz * 1.3)
            blocks.append(
                RawBlock(
                    page=page_idx,
                    bbox=[round(x0, 2), round(y0, 2), round(x0 + est_w, 2), round(y0 + est_h, 2)],
                    text_verbatim=verbatim,
                    lines=decoded_lines,
                    font_size=round(font_sz, 2),
                    is_bold=is_bold,
                    extraction_method="minimal_pdf_stdlib",
                )
            )
        pages.append(RawPage(page=page_idx, width=page_w, height=page_h, blocks=blocks))

    meta = {
        "backend": "minimal_pdf_stdlib",
        "backend_version": "stdlib",
        "num_pages": len(pages),
        "pdf_metadata": {},
        "toc": [],
        "bbox_available": True,
        "warning": "Using minimal pure-stdlib PDF parser; compressed/FlateDecode streams require fitz/pdfplumber/pdftotext/pypdf.",
    }
    return pages, meta


def extract_raw_pages(pdf_path: Path, forced_backend: Optional[str] = None) -> Tuple[List[RawPage], Dict[str, Any]]:
    backends = []
    if forced_backend:
        backends = [forced_backend]
    else:
        if importlib.util.find_spec("fitz") is not None:
            backends.append("fitz")
        if importlib.util.find_spec("pdfplumber") is not None:
            backends.append("pdfplumber")
        if shutil.which("pdftotext"):
            backends.append("pdftotext_bbox")
        if importlib.util.find_spec("pypdf") is not None:
            backends.append("pypdf")
        backends.append("minimal_pdf_stdlib")

    dispatch = {
        "fitz": _extract_with_fitz,
        "pdfplumber": _extract_with_pdfplumber,
        "pdftotext_bbox": _extract_with_pdftotext_bbox,
        "pypdf": _extract_with_pypdf,
        "minimal_pdf_stdlib": _extract_with_minimal_pdf,
    }

    last_exc: Optional[Exception] = None
    for b in backends:
        fn = dispatch.get(b)
        if fn is None:
            continue
        try:
            return fn(pdf_path)
        except PermissionError:
            raise
        except Exception as exc:
            last_exc = exc
            continue
    raise RuntimeError(f"All PDF extraction backends failed. Last error: {last_exc}")


# ---------------------------------------------------------------------------
# Header/Footer Detection & Multi-Column Reading-Order Reconstruction
# ---------------------------------------------------------------------------

def _normalize_hf_signature(text: str) -> str:
    s = re.sub(r"\d+", "#", text.strip().lower())
    s = re.sub(r"\s+", " ", s)
    return s[:120]


def detect_headers_and_footers(pages: List[RawPage]) -> Dict[int, set]:
    """Identify block indices per page belonging to running headers, footers, side-margin watermarks, or line numbers."""
    n_pages = len(pages)
    top_sigs: Counter = Counter()
    bot_sigs: Counter = Counter()
    side_sigs: Counter = Counter()

    for p in pages:
        for b in p.blocks:
            if not b.bbox:
                continue
            x0, y0, x1, y1 = b.bbox
            sig = _normalize_hf_signature(b.text_verbatim)
            if y1 <= p.height * 0.10:
                top_sigs[sig] += 1
            elif y0 >= p.height * 0.90:
                bot_sigs[sig] += 1
            if x1 <= p.width * 0.095 or x0 >= p.width * 0.905:
                side_sigs[sig] += 1

    repeat_threshold = max(2, math.ceil(n_pages * 0.35)) if n_pages >= 3 else 999999
    hf_indices: Dict[int, set] = {p.page: set() for p in pages}

    for p in pages:
        for i, b in enumerate(p.blocks):
            if not b.bbox:
                continue
            x0, y0, x1, y1 = b.bbox
            txt = b.text_verbatim.strip()
            sig = _normalize_hf_signature(txt)
            in_top = y1 <= p.height * 0.10
            in_bot = y0 >= p.height * 0.90
            in_side = (x1 <= p.width * 0.095 or x0 >= p.width * 0.905)

            # Repeating running header/footer/sidebar watermark
            if in_top and top_sigs[sig] >= repeat_threshold and len(txt) <= 180:
                hf_indices[p.page].add(i)
            elif in_bot and bot_sigs[sig] >= repeat_threshold and len(txt) <= 180:
                hf_indices[p.page].add(i)
            elif in_side and side_sigs[sig] >= repeat_threshold and len(txt) <= 260:
                hf_indices[p.page].add(i)
            # Explicit publisher download/copyright watermarks in margins
            elif (in_top or in_bot or in_side) and WATERMARK_RE.match(txt):
                hf_indices[p.page].add(i)
            # Standalone page numbers in top/bottom bands
            elif (in_top or in_bot) and PAGE_NUM_RE.match(txt):
                hf_indices[p.page].add(i)
            # Vertical margin line numbers (e.g. manuscript review PDFs)
            elif in_side and re.fullmatch(r"[\d\s]+", txt):
                hf_indices[p.page].add(i)

    return hf_indices


def _detect_column_gutters(blocks: List[RawBlock], page_width: float) -> List[float]:
    """
    Find vertical x-gutters separating columns in a horizontal zone using a 1D
    horizontal occupancy profile. Returns sorted gutter x-coordinates (empty => 1 column).
    """
    if len(blocks) < 2:
        return []
    xs0 = [b.bbox[0] for b in blocks if b.bbox]
    xs1 = [b.bbox[2] for b in blocks if b.bbox]
    if not xs0:
        return []
    left_edge = min(xs0)
    right_edge = max(xs1)
    span = right_edge - left_edge
    if span < page_width * 0.45:
        return []

    bins = 120
    occ = [0] * bins
    for b in blocks:
        if not b.bbox:
            continue
        bx0, _, bx1, _ = b.bbox
        # Ignore spanning blocks when computing gutter profile
        if (bx1 - bx0) > span * 0.60:
            continue
        i0 = max(0, min(bins - 1, int((bx0 - left_edge) / span * bins)))
        i1 = max(0, min(bins - 1, int((bx1 - left_edge) / span * bins)))
        for k in range(i0, i1 + 1):
            occ[k] += 1

    # Search interior region [20%, 80%] for empty valleys at least 2 bins wide
    lo = int(bins * 0.20)
    hi = int(bins * 0.80)
    valleys: List[Tuple[int, int]] = []
    cur_start: Optional[int] = None
    for k in range(lo, hi):
        if occ[k] == 0:
            if cur_start is None:
                cur_start = k
        else:
            if cur_start is not None:
                if k - cur_start >= 2:
                    valleys.append((cur_start, k - 1))
                cur_start = None
    if cur_start is not None and hi - cur_start >= 2:
        valleys.append((cur_start, hi - 1))

    gutters: List[float] = []
    for v0, v1 in valleys:
        # Ensure substantial content exists on BOTH sides of the valley
        left_mass = sum(occ[:v0])
        right_mass = sum(occ[v1 + 1:])
        if left_mass >= 3 and right_mass >= 3:
            mid_bin = (v0 + v1 + 1) / 2.0
            gutters.append(left_edge + (mid_bin / bins) * span)

    # Keep at most 2 gutters (up to 3 columns)
    return sorted(gutters)[:2]


def order_page_blocks(page: RawPage, hf_set: set) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int]:
    """
    Order body blocks on a single page via spanning-band vertical slicing +
    projection-profile column ordering. Returns (ordered_body, headers_footers, max_columns).
    """
    hf_records: List[Dict[str, Any]] = []
    body_blocks: List[RawBlock] = []

    for i, b in enumerate(page.blocks):
        if i in hf_set:
            pos_tag = "header" if (b.bbox and b.bbox[3] <= page.height * 0.15) else (
                "footer" if (b.bbox and b.bbox[1] >= page.height * 0.85) else "margin"
            )
            hf_records.append({
                "block_id": f"p{page.page:03d}_hf_{len(hf_records)+1:02d}",
                "page": page.page,
                "role": pos_tag,
                "bbox": b.bbox,
                "text_verbatim": b.text_verbatim,
            })
        else:
            body_blocks.append(b)

    if not body_blocks:
        return [], hf_records, 0

    # If no bboxes available (pypdf fallback), preserve original order
    if not all(b.bbox is not None for b in body_blocks):
        ordered = []
        for idx, b in enumerate(body_blocks, start=1):
            ordered.append({
                "block_id": f"p{page.page:03d}_z01_c01_b{idx:03d}",
                "page": page.page,
                "zone": 1,
                "column": 1,
                "bbox": b.bbox,
                "font_size": b.font_size,
                "is_bold": b.is_bold,
                "is_italic": b.is_italic,
                "has_sub_or_sup": b.has_sub_or_sup,
                "text_verbatim": b.text_verbatim,
                "text_normalized": normalize_text(b.text_verbatim),
                "extraction_method": b.extraction_method,
            })
        return ordered, hf_records, 1

    # Compute page content span and test global gutters
    content_x0 = min(b.bbox[0] for b in body_blocks if b.bbox)
    content_x1 = max(b.bbox[2] for b in body_blocks if b.bbox)
    content_w = max(1.0, content_x1 - content_x0)
    page_gutters = _detect_column_gutters(body_blocks, page.width)

    def is_spanning(b: RawBlock) -> bool:
        assert b.bbox is not None
        bw = b.bbox[2] - b.bbox[0]
        if bw >= content_w * 0.62:
            return True
        if page_gutters:
            # Crosses a gutter cleanly on both sides
            for g in page_gutters:
                if b.bbox[0] < g - 12.0 and b.bbox[2] > g + 12.0:
                    return True
        return False

    # Sort all blocks vertically first to partition around spanning bands
    by_y = sorted(body_blocks, key=lambda b: (b.bbox[1], b.bbox[0]))  # type: ignore
    zones: List[Tuple[bool, List[RawBlock]]] = []  # (is_spanning_zone, blocks)
    cur_non_span: List[RawBlock] = []

    for b in by_y:
        if is_spanning(b):
            if cur_non_span:
                zones.append((False, cur_non_span))
                cur_non_span = []
            zones.append((True, [b]))
        else:
            cur_non_span.append(b)
    if cur_non_span:
        zones.append((False, cur_non_span))

    ordered_records: List[Dict[str, Any]] = []
    max_cols = 1

    for z_idx, (span_flag, z_blocks) in enumerate(zones, start=1):
        if span_flag:
            z_blocks.sort(key=lambda b: (b.bbox[1], b.bbox[0]))  # type: ignore
            for b_idx, b in enumerate(z_blocks, start=1):
                ordered_records.append({
                    "block_id": f"p{page.page:03d}_z{z_idx:02d}_c00_b{b_idx:03d}",
                    "page": page.page,
                    "zone": z_idx,
                    "column": 0,  # 0 denotes full-width spanning band
                    "bbox": b.bbox,
                    "font_size": b.font_size,
                    "is_bold": b.is_bold,
                    "is_italic": b.is_italic,
                    "is_accent_color": b.is_accent_color,
                    "has_sub_or_sup": b.has_sub_or_sup,
                    "text_verbatim": b.text_verbatim,
                    "text_normalized": normalize_text(b.text_verbatim),
                    "extraction_method": b.extraction_method,
                })
        else:
            gutters = _detect_column_gutters(z_blocks, page.width) or page_gutters
            n_cols = len(gutters) + 1
            max_cols = max(max_cols, n_cols)
            col_buckets: List[List[RawBlock]] = [[] for _ in range(n_cols)]
            for b in z_blocks:
                assert b.bbox is not None
                cx = (b.bbox[0] + b.bbox[2]) / 2.0
                col = 0
                for g in gutters:
                    if cx > g:
                        col += 1
                col_buckets[col].append(b)

            for c_idx, bucket in enumerate(col_buckets, start=1):
                bucket.sort(key=lambda b: (b.bbox[1], b.bbox[0]))  # type: ignore
                for b_idx, b in enumerate(bucket, start=1):
                    ordered_records.append({
                        "block_id": f"p{page.page:03d}_z{z_idx:02d}_c{c_idx:02d}_b{b_idx:03d}",
                        "page": page.page,
                        "zone": z_idx,
                        "column": c_idx,
                        "bbox": b.bbox,
                        "font_size": b.font_size,
                        "is_bold": b.is_bold,
                        "is_italic": b.is_italic,
                        "has_sub_or_sup": b.has_sub_or_sup,
                        "text_verbatim": b.text_verbatim,
                        "text_normalized": normalize_text(b.text_verbatim),
                        "extraction_method": b.extraction_method,
                    })

    return ordered_records, hf_records, max_cols


# ---------------------------------------------------------------------------
# Academic Structure Classification & Quality Auditing
# ---------------------------------------------------------------------------

def classify_and_audit(
    pages: List[RawPage],
    ordered_blocks: List[Dict[str, Any]],
    headers_footers: List[Dict[str, Any]],
    page_col_counts: Dict[int, int],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    # Compute body median font size
    all_sizes = [
        b["font_size"]
        for b in ordered_blocks
        if b["font_size"] is not None and len(b["text_normalized"]) >= 40
    ]
    if not all_sizes:
        all_sizes = [b["font_size"] for b in ordered_blocks if b["font_size"] is not None]
    body_fs = round(statistics.median(all_sizes), 2) if all_sizes else 10.0

    # Identify title on page 1
    p1_blocks = [b for b in ordered_blocks if b["page"] == 1]
    title_block: Optional[Dict[str, Any]] = None
    if p1_blocks:
        # Largest font block in top 45% of page 1 (or first large block)
        p1_height = pages[0].height if pages else 792.0
        top_p1 = [
            b for b in p1_blocks
            if (b["bbox"] is None or b["bbox"][1] <= p1_height * 0.45)
            and len(b["text_normalized"]) >= 8
            and not FIGURE_CAPTION_RE.match(b["text_normalized"])
            and not TABLE_CAPTION_RE.match(b["text_normalized"])
        ]
        if top_p1:
            title_block = max(top_p1, key=lambda b: (b["font_size"] or 0.0, 1 if b["is_bold"] else 0))

    sections: List[Dict[str, Any]] = []
    figures: List[Dict[str, Any]] = []
    table_captions: List[Dict[str, Any]] = []
    equations: List[Dict[str, Any]] = []
    footnotes: List[Dict[str, Any]] = []
    references: List[Dict[str, Any]] = []
    abstract_blocks: List[Dict[str, Any]] = []
    authors_blocks: List[Dict[str, Any]] = []
    continuation_links: List[Dict[str, Any]] = []

    current_section_id: Optional[str] = None
    in_references = False
    in_abstract = False
    seen_first_section = False
    passed_title = title_block is None

    quality_issues: List[Dict[str, Any]] = []
    regions_for_visual_check: List[Dict[str, Any]] = []

    page_height_map = {p.page: p.height for p in pages}

    for idx, b in enumerate(ordered_blocks):
        txt = b["text_normalized"]
        verb = b["text_verbatim"]
        fs = b["font_size"]
        p_h = page_height_map.get(b["page"], 792.0)

        # Fidelity audit per block
        garble_hits = CID_GARBLE_RE.findall(verb)
        math_hits = MATH_SYMBOL_RE.findall(verb)
        if garble_hits:
            quality_issues.append({
                "severity": "high",
                "issue_type": "garbled_glyphs_or_cid",
                "page": b["page"],
                "block_id": b["block_id"],
                "bbox": b["bbox"],
                "count": len(garble_hits),
                "sample": verb[:160],
                "recommended_action": "render_crop_and_ocr_or_visual_verify",
            })
            regions_for_visual_check.append({
                "reason": "garbled_glyphs_or_cid",
                "page": b["page"],
                "block_id": b["block_id"],
                "bbox": b["bbox"],
            })

        # Classification
        if title_block and b["block_id"] == title_block["block_id"]:
            b["role"] = "title"
            passed_title = True
            continue

        if FIGURE_CAPTION_RE.match(txt):
            b["role"] = "figure_caption"
            figures.append({
                "block_id": b["block_id"],
                "page": b["page"],
                "bbox": b["bbox"],
                "caption": txt,
                "caption_verbatim": verb,
            })
            continue

        if TABLE_CAPTION_RE.match(txt):
            b["role"] = "table_caption"
            table_captions.append({
                "block_id": b["block_id"],
                "page": b["page"],
                "bbox": b["bbox"],
                "caption": txt,
                "caption_verbatim": verb,
            })
            regions_for_visual_check.append({
                "reason": "table_region_near_caption",
                "page": b["page"],
                "block_id": b["block_id"],
                "bbox": b["bbox"],
            })
            continue

        # Footnote check
        if (
            b["bbox"] is not None
            and b["bbox"][1] >= p_h * 0.78
            and fs is not None
            and fs <= body_fs * 0.88
            and FOOTNOTE_START_RE.match(txt)
        ):
            b["role"] = "footnote"
            footnotes.append({
                "block_id": b["block_id"],
                "page": b["page"],
                "bbox": b["bbox"],
                "text": txt,
            })
            continue

        # Heading detection
        h_match = SECTION_HEADING_RE.match(txt)
        styled_heading = b["is_bold"] or b.get("is_accent_color", False)
        looks_like_heading = (
            len(txt) <= 140
            and not txt.endswith(".")
            and (
                (h_match is not None and (styled_heading or (fs is not None and fs >= body_fs * 1.05) or len(txt) <= 65))
                or (fs is not None and fs >= body_fs * 1.18 and styled_heading and len(txt) <= 100)
            )
        )

        if looks_like_heading:
            lower = re.sub(r"^[■▪●◆•]\s*", "", txt).lower()
            if re.match(r"^(?:abstract|conspectus|summary|摘要)\b", lower):
                in_abstract = True
                in_references = False
                b["role"] = "abstract_heading"
                rest = re.sub(r"^(?:abstract|conspectus|summary|摘要)\s*[:.：—–-]?\s*", "", txt, flags=re.IGNORECASE)
                if len(rest) > 25:
                    abstract_blocks.append(b)
                continue

            in_abstract = False
            seen_first_section = True
            if re.match(r"^(?:\d+\.?\s+)?(?:references|bibliography|参考文献)\b", lower):
                in_references = True
            else:
                in_references = False

            sec_num = None
            level = 1
            if h_match and h_match.group("num"):
                sec_num = h_match.group("num")
                level = sec_num.count(".") + 1
            elif h_match and h_match.group("roman"):
                sec_num = h_match.group("roman")
                level = 1
            elif fs is not None and fs < body_fs * 1.12:
                level = 2

            sec_id = f"sec_{len(sections)+1:02d}"
            current_section_id = sec_id
            b["role"] = "section_heading"
            b["section_id"] = sec_id
            sections.append({
                "section_id": sec_id,
                "level": level,
                "number": sec_num,
                "heading": txt,
                "page": b["page"],
                "block_id": b["block_id"],
                "bbox": b["bbox"],
                "block_ids": [],
            })
            continue

        # Inline Abstract / Conspectus paragraph (e.g. ACS "CONSPECTUS: ..." or "Abstract—...")
        if b["page"] == 1 and not seen_first_section and re.match(r"^(?:abstract|conspectus|summary|摘要)\s*[:.：—–-]", txt, re.IGNORECASE):
            in_abstract = True
            b["role"] = "abstract"
            abstract_blocks.append(b)
            continue

        # Authors / affiliations region between title and first section/abstract on page 1
        if b["page"] == 1 and passed_title and not seen_first_section and not in_abstract:
            if len(txt) <= 320 and not re.match(r"^(?:abstract|conspectus|summary|摘要)\b", txt, re.IGNORECASE):
                b["role"] = "authors_or_affiliation"
                authors_blocks.append(b)
                continue
            elif re.match(r"^(?:abstract|conspectus|summary|摘要)\b", txt, re.IGNORECASE):
                in_abstract = True
                b["role"] = "abstract"
                abstract_blocks.append(b)
                continue

        if in_abstract:
            b["role"] = "abstract"
            abstract_blocks.append(b)
            continue

        if in_references:
            b["role"] = "reference"
            # Split blocks containing multiple numbered references like "(4) ... (5) ..."
            chunks = [c.strip() for c in REF_SPLIT_RE.split(txt) if c.strip()]
            for ch in (chunks if len(chunks) > 1 else [txt]):
                references.append({
                    "ref_index": len(references) + 1,
                    "block_id": b["block_id"],
                    "page": b["page"],
                    "bbox": b["bbox"],
                    "text": ch,
                })
            continue

        # Display equation detection
        eq_num_m = EQUATION_NUM_RE.search(txt)
        is_equation = (
            (eq_num_m is not None and len(txt) <= 220 and ("=" in txt or len(math_hits) >= 1 or b["has_sub_or_sup"]))
            or (len(txt) <= 160 and "=" in txt and len(math_hits) >= 3 and len(txt.split()) <= 25)
        )
        if is_equation:
            b["role"] = "equation"
            eq_label = eq_num_m.group(0).strip() if eq_num_m else None
            equations.append({
                "equation_id": f"eq_{len(equations)+1:02d}",
                "label": eq_label,
                "page": b["page"],
                "block_id": b["block_id"],
                "bbox": b["bbox"],
                "text_verbatim": verb,
                "text_normalized": txt,
                "has_sub_or_sup": b["has_sub_or_sup"],
                "math_symbols_detected": sorted(set(math_hits)),
            })
            regions_for_visual_check.append({
                "reason": "display_equation_fidelity_check",
                "page": b["page"],
                "block_id": b["block_id"],
                "bbox": b["bbox"],
            })
            if current_section_id:
                sections[-1]["block_ids"].append(b["block_id"])
            continue

        # Regular body paragraph
        b["role"] = "body_paragraph"
        b["section_id"] = current_section_id
        if current_section_id:
            sections[-1]["block_ids"].append(b["block_id"])

        # Flag heavy inline math blocks for optional spot check
        if len(math_hits) >= 6 or (b["has_sub_or_sup"] and len(math_hits) >= 3):
            b["math_heavy"] = True

    # Detect cross-column / cross-page sentence continuations among body paragraphs
    body_only = [b for b in ordered_blocks if b.get("role") == "body_paragraph"]
    for prev_b, curr_b in zip(body_only, body_only[1:]):
        boundary_crossed = (prev_b["page"] != curr_b["page"]) or (prev_b["column"] != curr_b["column"])
        if not boundary_crossed:
            continue
        p_txt = prev_b["text_normalized"].strip()
        c_txt = curr_b["text_normalized"].strip()
        if not p_txt or not c_txt:
            continue
        if not TERMINAL_PUNCT_RE.search(p_txt) and (c_txt[0].islower() or _is_cjk(c_txt[0])):
            continuation_links.append({
                "from_block_id": prev_b["block_id"],
                "from_page": prev_b["page"],
                "to_block_id": curr_b["block_id"],
                "to_page": curr_b["page"],
                "boundary_type": "cross_page" if prev_b["page"] != curr_b["page"] else "cross_column",
                "from_tail": p_txt[-80:],
                "to_head": c_txt[:80],
            })

    # Per-page scan / empty-text-layer audit
    pages_needing_ocr: List[Dict[str, Any]] = []
    page_summaries: List[Dict[str, Any]] = []
    for p in pages:
        p_blocks = [b for b in ordered_blocks if b["page"] == p.page]
        char_count = sum(len(b["text_normalized"]) for b in p_blocks)
        garble_on_page = sum(1 for q in quality_issues if q["page"] == p.page)
        needs_ocr = (char_count < 40 and (p.image_count > 0 or char_count == 0))
        if needs_ocr:
            pages_needing_ocr.append({
                "page": p.page,
                "char_count": char_count,
                "image_count": p.image_count,
                "reason": "empty_or_low_text_layer_likely_scanned",
            })
            quality_issues.append({
                "severity": "high",
                "issue_type": "scanned_or_missing_text_layer",
                "page": p.page,
                "block_id": None,
                "bbox": [0, 0, p.width, p.height],
                "char_count": char_count,
                "image_count": p.image_count,
                "recommended_action": "run_ocr_and_render_full_page",
            })
        page_summaries.append({
            "page": p.page,
            "width": p.width,
            "height": p.height,
            "rotation": p.rotation,
            "detected_columns": page_col_counts.get(p.page, 1),
            "body_block_count": len(p_blocks),
            "char_count": char_count,
            "image_count": p.image_count,
            "drawing_count": p.drawing_count,
            "garble_issue_count": garble_on_page,
            "needs_ocr": needs_ocr,
        })

    structured = {
        "document_structure": {
            "body_median_font_size": body_fs,
            "title": {
                "text": title_block["text_normalized"],
                "page": title_block["page"],
                "block_id": title_block["block_id"],
                "bbox": title_block["bbox"],
            } if title_block else None,
            "authors_affiliations": [
                {
                    "text": b["text_normalized"],
                    "page": b["page"],
                    "block_id": b["block_id"],
                    "bbox": b["bbox"],
                }
                for b in authors_blocks
            ],
            "abstract": {
                "text": "\n\n".join(b["text_normalized"] for b in abstract_blocks),
                "block_ids": [b["block_id"] for b in abstract_blocks],
                "pages": sorted(set(b["page"] for b in abstract_blocks)),
            } if abstract_blocks else None,
            "sections": sections,
            "figures": figures,
            "table_captions": table_captions,
            "equations": equations,
            "footnotes": footnotes,
            "references": references,
            "headers_footers": headers_footers,
            "continuation_links": continuation_links,
        },
        "pages": page_summaries,
        "blocks": ordered_blocks,
    }

    audit = {
        "total_pages": len(pages),
        "total_body_blocks": len(ordered_blocks),
        "total_headers_footers_separated": len(headers_footers),
        "pages_needing_ocr": pages_needing_ocr,
        "regions_for_visual_check": regions_for_visual_check,
        "quality_issues": quality_issues,
        "overall_text_layer_health": (
            "needs_ocr" if pages_needing_ocr
            else ("needs_visual_spot_check" if quality_issues else "clean")
        ),
    }
    return structured, audit


def render_reading_order_markdown(doc_data: Dict[str, Any]) -> str:
    lines: List[str] = []
    meta = doc_data.get("extraction_metadata", {})
    lines.append(f"<!-- Parsed by pdf_layout_parser.py | backend={meta.get('backend')} | pages={meta.get('num_pages')} -->")
    lines.append("")

    for b in doc_data.get("blocks", []):
        role = b.get("role", "body_paragraph")
        anchor = f"<!-- [p.{b['page']} | {b['block_id']} | col={b['column']} | role={role}] -->"
        txt = b["text_normalized"]
        lines.append(anchor)
        if role == "title":
            lines.append(f"# {txt}")
        elif role == "section_heading":
            sec_id = b.get("section_id")
            lvl = 2
            for s in doc_data["document_structure"]["sections"]:
                if s["section_id"] == sec_id:
                    lvl = min(6, s["level"] + 1)
                    break
            lines.append(f"{'#' * lvl} {txt}")
        elif role == "equation":
            lines.append(f"$$\n{b['text_verbatim']}\n$$")
        elif role in ("figure_caption", "table_caption"):
            lines.append(f"> **{role.replace('_', ' ').title()}**: {txt}")
        else:
            lines.append(txt)
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def parse_pdf(pdf_path: Path, out_dir: Path, forced_backend: Optional[str] = None) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ok, err_code, err_msg = _check_pdf_header_and_encryption(pdf_path)
    if not ok:
        payload = {
            "status": "unparseable",
            "error_code": err_code,
            "error_message": err_msg,
            "source_pdf": str(pdf_path),
            "blocks": [],
            "pages": [],
        }
        (out_dir / "parsed_document.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return payload

    try:
        raw_pages, meta = extract_raw_pages(pdf_path, forced_backend=forced_backend)
    except PermissionError as exc:
        payload = {
            "status": "refused",
            "error_code": "encrypted_pdf",
            "error_message": str(exc),
            "source_pdf": str(pdf_path),
            "blocks": [],
            "pages": [],
        }
        (out_dir / "parsed_document.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return payload

    hf_map = detect_headers_and_footers(raw_pages)
    all_ordered: List[Dict[str, Any]] = []
    all_hf: List[Dict[str, Any]] = []
    page_col_counts: Dict[int, int] = {}

    for p in raw_pages:
        ordered, hfs, max_cols = order_page_blocks(p, hf_map.get(p.page, set()))
        all_ordered.extend(ordered)
        all_hf.extend(hfs)
        page_col_counts[p.page] = max_cols

    structured, audit = classify_and_audit(raw_pages, all_ordered, all_hf, page_col_counts)

    status = "success"
    if audit["pages_needing_ocr"] and len(audit["pages_needing_ocr"]) == len(raw_pages):
        status = "partial"  # Requires OCR stage before final completion
    elif audit["quality_issues"]:
        status = "partial"

    full_output = {
        "status": status,
        "source_pdf": str(pdf_path),
        "extraction_metadata": meta,
        **structured,
        "quality_audit": audit,
    }

    (out_dir / "parsed_document.json").write_text(
        json.dumps(full_output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "quality_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "reading_order.md").write_text(
        render_reading_order_markdown(full_output), encoding="utf-8"
    )
    return full_output


def main() -> int:
    parser = argparse.ArgumentParser(description="Layout-aware scientific PDF parser.")
    parser.add_argument("--pdf", required=True, help="Input PDF path")
    parser.add_argument("--out-dir", required=True, help="Output work directory")
    parser.add_argument(
        "--backend",
        default=None,
        choices=["fitz", "pdfplumber", "pdftotext_bbox", "pypdf", "minimal_pdf_stdlib"],
        help="Optional forced backend",
    )
    args = parser.parse_args()

    res = parse_pdf(Path(args.pdf), Path(args.out_dir), forced_backend=args.backend)
    summary = {
        "status": res["status"],
        "backend": res.get("extraction_metadata", {}).get("backend"),
        "num_pages": len(res.get("pages", [])),
        "body_blocks": len(res.get("blocks", [])),
        "headers_footers_separated": len(res.get("document_structure", {}).get("headers_footers", [])),
        "sections": len(res.get("document_structure", {}).get("sections", [])),
        "figures": len(res.get("document_structure", {}).get("figures", [])),
        "table_captions": len(res.get("document_structure", {}).get("table_captions", [])),
        "equations": len(res.get("document_structure", {}).get("equations", [])),
        "references": len(res.get("document_structure", {}).get("references", [])),
        "pages_needing_ocr": len(res.get("quality_audit", {}).get("pages_needing_ocr", [])),
        "quality_issues": len(res.get("quality_audit", {}).get("quality_issues", [])),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if res["status"] in ("success", "partial") else 2


if __name__ == "__main__":
    raise SystemExit(main())
