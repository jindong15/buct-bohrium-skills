#!/usr/bin/env python3
"""
inspect_template.py — Comprehensive analyzer for ppt-template-layout-adapt
(ppt-710fbc72, v2). Extracts:
  - Template .pptx slide size, theme major/minor fonts, theme colors, slideLayouts & placeholder boxes
  - Starting/draft .pptx slides (titles, bullets, speaker notes) & embedded media to extracted_media/
  - Actual PDF paper text (via pymupdf / pypdf / pdftotext) & registered Figure/Table IDs
  - Standalone input figures (.png/.jpg) with natural pixel dimensions
  - Safe environment/resources.yaml tools & output_contract keys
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


def _read_pdf_text(pdf_path: Path) -> Tuple[str, str]:
    if importlib.util.find_spec("fitz") is not None:
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(pdf_path))
            txt = "\n\n".join(page.get_text("text") for page in doc)
            return txt, "pymupdf"
        except Exception:
            pass
    for mod in ("pypdf", "PyPDF2"):
        if importlib.util.find_spec(mod) is not None:
            try:
                m = __import__(mod)
                reader = m.PdfReader(str(pdf_path))
                txt = "\n\n".join((p.extract_text() or "") for p in reader.pages)
                return txt, mod
            except Exception:
                pass
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=60)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout, "pdftotext"
        except Exception:
            pass
    return "", "unavailable"


def _inspect_pptx_ooxml(pptx_path: Path, media_out_dir: Optional[Path] = None) -> Dict[str, Any]:
    ns_a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    ns_p = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    prof: Dict[str, Any] = {
        "file": pptx_path.name,
        "path": str(pptx_path),
        "slide_size": {"width_emu": 12192000, "height_emu": 6858000},
        "theme_fonts": {},
        "theme_colors": {},
        "layouts": [],
        "slides": [],
        "extracted_media": [],
    }
    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = zf.namelist()
        if "ppt/presentation.xml" in names:
            pr = ET.fromstring(zf.read("ppt/presentation.xml"))
            ssz = pr.find(f"{ns_p}sldSz")
            if ssz is not None:
                prof["slide_size"] = {
                    "width_emu": int(ssz.attrib.get("cx", 12192000)),
                    "height_emu": int(ssz.attrib.get("cy", 6858000)),
                }

        theme_files = sorted(n for n in names if re.match(r"^ppt/theme/theme\d+\.xml$", n))
        if theme_files:
            tr = ET.fromstring(zf.read(theme_files[0]))
            for tag, key_lat, key_ea in (
                ("majorFont", "major_latin", "major_ea"),
                ("minorFont", "minor_latin", "minor_ea"),
            ):
                node = tr.find(f".//{ns_a}{tag}/{ns_a}latin")
                if node is not None and node.attrib.get("typeface"):
                    prof["theme_fonts"][key_lat] = node.attrib["typeface"]
                ea = tr.find(f".//{ns_a}{tag}/{ns_a}ea")
                if ea is not None and ea.attrib.get("typeface"):
                    prof["theme_fonts"][key_ea] = ea.attrib["typeface"]
            clr_scheme = tr.find(f".//{ns_a}clrScheme")
            if clr_scheme is not None:
                for child in clr_scheme:
                    cname = child.tag.split("}")[-1]
                    srgb = child.find(f"{ns_a}srgbClr")
                    if srgb is not None and srgb.attrib.get("val"):
                        prof["theme_colors"][cname] = "#" + srgb.attrib["val"]

        layout_files = sorted(
            (n for n in names if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        for idx, lf in enumerate(layout_files):
            lr = ET.fromstring(zf.read(lf))
            csld = lr.find(f"{ns_p}cSld")
            lname = csld.attrib.get("name", f"Layout_{idx}") if csld is not None else f"Layout_{idx}"
            phs: List[Dict[str, Any]] = []
            for sp in lr.iter(f"{ns_p}sp"):
                ph = sp.find(f".//{ns_p}ph")
                if ph is None:
                    continue
                xfrm = sp.find(f".//{ns_a}xfrm")
                box = None
                if xfrm is not None:
                    off, ext = xfrm.find(f"{ns_a}off"), xfrm.find(f"{ns_a}ext")
                    if off is not None and ext is not None:
                        box = {
                            "x": int(off.attrib.get("x", 0)),
                            "y": int(off.attrib.get("y", 0)),
                            "cx": int(ext.attrib.get("cx", 0)),
                            "cy": int(ext.attrib.get("cy", 0)),
                        }
                phs.append({"type": ph.attrib.get("type", "body"), "idx": ph.attrib.get("idx", "0"), "box": box})
            prof["layouts"].append({"index": idx, "file": lf, "name": lname, "placeholders": phs})

        # Extract slide contents & notes
        slide_files = sorted(
            (n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        for sf in slide_files:
            sno = int(re.findall(r"\d+", sf)[-1])
            sr = ET.fromstring(zf.read(sf))
            texts = ["".join(t.text or "" for t in sp.iter(f"{ns_a}t")).strip() for sp in sr.iter(f"{ns_p}sp")]
            texts = [t for t in texts if t]
            notes_txt = ""
            nf = f"ppt/notesSlides/notesSlide{sno}.xml"
            if nf in names:
                nr = ET.fromstring(zf.read(nf))
                notes_txt = " ".join((t.text or "").strip() for t in nr.iter(f"{ns_a}t") if (t.text or "").strip())
            prof["slides"].append(
                {"slide_no": sno, "title": texts[0] if texts else "", "texts": texts, "notes": notes_txt}
            )

        # Optionally extract embedded images for reuse when migrating a starting deck
        if media_out_dir is not None:
            for mf in sorted(n for n in names if n.startswith("ppt/media/")):
                ext = Path(mf).suffix.lower()
                if ext in {".png", ".jpg", ".jpeg"}:
                    raw = zf.read(mf)
                    media_out_dir.mkdir(parents=True, exist_ok=True)
                    dst = media_out_dir / f"{pptx_path.stem}_{Path(mf).name}"
                    dst.write_bytes(raw)
                    prof["extracted_media"].append(
                        {"file": str(dst), "name": dst.name, "dimensions": _img_dims(raw)}
                    )
    return prof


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


def inspect_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    media_dir = out_dir / "extracted_media"
    pptx_files = sorted(input_dir.rglob("*.pptx"))
    parsed_decks = [_inspect_pptx_ooxml(p, media_out_dir=media_dir) for p in pptx_files]

    chosen_tmpl = next(
        (t for t in parsed_decks if any(k in t["file"].lower() for k in ("template", "master", "theme", "模板"))),
        None,
    )
    starting_deck = next(
        (
            t
            for t in parsed_decks
            if t is not chosen_tmpl and any(k in t["file"].lower() for k in ("start", "draft", "source", "old", "deck", "原稿"))
        ),
        None,
    )
    if chosen_tmpl is None and parsed_decks:
        # Pick deck with fewest slides as template if multiple decks exist
        chosen_tmpl = min(parsed_decks, key=lambda d: len(d["slides"]))
    if starting_deck is None and len(parsed_decks) >= 2:
        others = [d for d in parsed_decks if d is not chosen_tmpl]
        starting_deck = max(others, key=lambda d: len(d["slides"]))

    all_text_chunks: List[str] = [task_md]
    sources: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf in {".md", ".txt", ".csv", ".tsv", ".json"} and p.name not in {"case.json", "task.md"}:
            txt = p.read_text(encoding="utf-8", errors="replace")
            all_text_chunks.append(txt)
            sources.append({"file": str(p.relative_to(input_dir)), "kind": suf, "text_preview": txt[:6000]})
        elif suf == ".pdf":
            txt, engine = _read_pdf_text(p)
            all_text_chunks.append(txt)
            sources.append(
                {
                    "file": str(p.relative_to(input_dir)),
                    "kind": ".pdf",
                    "pdf_engine": engine,
                    "char_count": len(txt),
                    "text_preview": txt[:12000],
                }
            )

    if starting_deck:
        for sl in starting_deck["slides"]:
            all_text_chunks.extend(sl["texts"])
            if sl["notes"]:
                all_text_chunks.append(sl["notes"])

    corpus = "\n".join(all_text_chunks)
    reg_figs = sorted({(m.group(1) or m.group(2)).strip() for m in FIG_RE.finditer(corpus)})
    reg_tabs = sorted({(m.group(1) or m.group(2)).strip() for m in TAB_RE.finditer(corpus)})

    input_images: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            input_images.append(
                {"file": str(p), "rel_path": str(p.relative_to(input_dir)), "dimensions": _img_dims(p.read_bytes())}
            )
    if starting_deck:
        input_images.extend(starting_deck.get("extracted_media") or [])

    slide_limit = case_data.get("slide_limit") or case_data.get("max_slides")
    if slide_limit is None:
        m_lim = re.search(r"(?:max(?:imum)?|up to|最多|不超过|共)\s*(\d{1,2})\s*(?:slides?|页)", task_md, re.I)
        if m_lim:
            slide_limit = int(m_lim.group(1))

    profile = {
        "case_id": case_data.get("case_id") or "",
        "slide_limit": slide_limit,
        "template": chosen_tmpl,
        "starting_deck": starting_deck,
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

    digest = [
        f"# Template Adaptation Digest (`{profile['case_id']}`)",
        f"- Template: `{chosen_tmpl['file'] if chosen_tmpl else 'None'}` | Slide size: `{chosen_tmpl['slide_size'] if chosen_tmpl else '16:9 default'}`",
        f"- Starting deck: `{starting_deck['file'] if starting_deck else 'None'}` ({len(starting_deck['slides']) if starting_deck else 0} slides)",
        f"- Theme fonts: `{chosen_tmpl['theme_fonts'] if chosen_tmpl else {}}`",
        f"- Theme colors: `{chosen_tmpl['theme_colors'] if chosen_tmpl else {}}`",
        f"- Layouts: `{[(l['index'], l['name']) for l in (chosen_tmpl['layouts'] if chosen_tmpl else [])]}`",
        f"- Slide limit: `{slide_limit}` | Contract keys: `{profile['contract_keys']}`",
        f"- Registered Figures: `{reg_figs[:20]}` | Tables: `{reg_tabs[:20]}`",
        f"- Available Images ({len(input_images)}): `{[Path(im['file']).name for im in input_images[:12]]}`",
    ]
    (out_dir / "template_digest.md").write_text("\n".join(digest) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect PPT template masters, starting deck, PDFs & media.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/ppt")
    args = parser.parse_args()
    prof = inspect_case(Path(args.input_dir), Path(args.out_dir))
    print(
        f"Profiled template case_id={prof['case_id']!r} layouts={len((prof.get('template') or {}).get('layouts', []))} "
        f"figs={len(prof['registered_figures'])} images={len(prof['available_images'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
