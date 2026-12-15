#!/usr/bin/env python3
"""
inspect_presentation_case.py — Pure stdlib (+ optional pymupdf, pypdf, python-pptx)
harbor input inspector for ppt-academic-gen-edit (ppt-6ad93034, v2).

Extracts:
  - /input/case.json (case_id, audience, slide_limit, output_contract)
  - task.md & environment/resources.yaml (non-secret tools/models)
  - Paper / text / PDF blocks (pymupdf -> pypdf -> pdftotext) + verbatim Figure/Table IDs
  - Template .pptx theme fonts/masters/layouts & starting deck per-slide before-snapshot + extracted media
  - Standalone input images (.png/.jpg) with natural pixel dimensions
Outputs /app/work/ppt/source_registry.json and /app/work/ppt/case_digest.md.
"""

from __future__ import annotations

import argparse
import hashlib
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


SECRET_KEY_RE = re.compile(r"(api[_-]?key|token|secret|password|credential|auth)", re.I)
FIG_RE = re.compile(r"\b((?:Fig(?:ure)?\.?|Scheme|Chart)\s*[A-Za-z]?\d+[A-Za-z]?)\b", re.I)
TAB_RE = re.compile(r"\b(Table\s*[A-Za-z]?\d+[A-Za-z]?)\b", re.I)
FIG_ZH_RE = re.compile(r"(图\s*\d+[A-Za-z]?)")
TAB_ZH_RE = re.compile(r"(表\s*\d+[A-Za-z]?)")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for ch in iter(lambda: fh.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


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


def _sanitize_resources(raw: str) -> Dict[str, Any]:
    tools: List[str] = []
    models: List[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or ":" not in s:
            continue
        k, v = s.split(":", 1)
        if SECRET_KEY_RE.search(k):
            continue
        val = v.strip().strip("\"'")
        if not val:
            continue
        if "model" in k.lower():
            models.append(val)
        elif any(t in k.lower() for t in ("tool", "cmd", "bin", "package", "libreoffice", "python")):
            tools.append(f"{k.strip()}: {val}")
    return {"models": list(dict.fromkeys(models)), "tools": list(dict.fromkeys(tools))}


def _find_resources_yaml(input_dir: Path) -> Optional[Path]:
    for p in (
        input_dir.parent / "environment" / "resources.yaml",
        input_dir / "environment" / "resources.yaml",
        input_dir / "resources.yaml",
        Path("/environment/resources.yaml"),
    ):
        if p.is_file():
            return p
    return None


def _inspect_pptx_file(pptx_path: Path, media_out_dir: Optional[Path] = None) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "file": pptx_path.name,
        "path": str(pptx_path),
        "sha256": _sha256(pptx_path),
        "layouts": [],
        "slides": [],
        "slide_size": None,
        "theme_fonts": {},
        "extracted_media": [],
    }
    ns_a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    ns_p = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = zf.namelist()
            theme_files = sorted(n for n in names if re.match(r"^ppt/theme/theme\d+\.xml$", n))
            if theme_files:
                tr = ET.fromstring(zf.read(theme_files[0]))
                for tag, key in (("majorFont", "major_latin"), ("minorFont", "minor_latin")):
                    node = tr.find(f".//{ns_a}{tag}/{ns_a}latin")
                    if node is not None and node.attrib.get("typeface"):
                        info["theme_fonts"][key] = node.attrib["typeface"]
            if media_out_dir is not None:
                for mf in sorted(n for n in names if n.startswith("ppt/media/")):
                    if Path(mf).suffix.lower() in {".png", ".jpg", ".jpeg"}:
                        raw = zf.read(mf)
                        media_out_dir.mkdir(parents=True, exist_ok=True)
                        dst = media_out_dir / f"{pptx_path.stem}_{Path(mf).name}"
                        dst.write_bytes(raw)
                        info["extracted_media"].append({"file": str(dst), "name": dst.name, "dimensions": _img_dims(raw)})
    except Exception:
        pass

    if importlib.util.find_spec("pptx") is not None:
        try:
            from pptx import Presentation  # type: ignore

            prs = Presentation(str(pptx_path))
            info["slide_size"] = {"width_emu": int(prs.slide_width), "height_emu": int(prs.slide_height)}
            for idx, lay in enumerate(prs.slide_layouts):
                info["layouts"].append({"index": idx, "name": lay.name, "placeholder_count": len(lay.placeholders)})
            for s_idx, slide in enumerate(prs.slides, 1):
                texts = [sh.text.strip() for sh in slide.shapes if getattr(sh, "has_text_frame", False) and sh.text.strip()]
                notes = ""
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                    notes = slide.notes_slide.notes_text_frame.text.strip()
                info["slides"].append(
                    {
                        "slide_no": s_idx,
                        "layout": slide.slide_layout.name if slide.slide_layout else "",
                        "title": texts[0] if texts else "",
                        "texts": texts,
                        "notes": notes,
                    }
                )
            info["backend"] = "python-pptx"
            return info
        except Exception:
            pass

    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = zf.namelist()
            if "ppt/presentation.xml" in names:
                pr = ET.fromstring(zf.read("ppt/presentation.xml"))
                ssz = pr.find(f"{ns_p}sldSz")
                if ssz is not None:
                    info["slide_size"] = {
                        "width_emu": int(ssz.attrib.get("cx", 0)),
                        "height_emu": int(ssz.attrib.get("cy", 0)),
                    }
            layout_files = sorted(n for n in names if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n))
            for idx, lf in enumerate(layout_files):
                try:
                    lr = ET.fromstring(zf.read(lf))
                    csld = lr.find(f"{ns_p}cSld")
                    lname = csld.attrib.get("name", f"Layout_{idx}") if csld is not None else f"Layout_{idx}"
                except Exception:
                    lname = f"Layout_{idx}"
                info["layouts"].append({"index": idx, "name": lname})

            slide_files = sorted(
                (n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)),
                key=lambda s: int(re.findall(r"\d+", s)[-1]),
            )
            for s_idx, sf in enumerate(slide_files, 1):
                sr = ET.fromstring(zf.read(sf))
                texts = ["".join(p.itertext()).strip() for p in sr.iter(f"{ns_a}p") if "".join(p.itertext()).strip()]
                notes_file = f"ppt/notesSlides/notesSlide{s_idx}.xml"
                notes_txt = ""
                if notes_file in names:
                    nr = ET.fromstring(zf.read(notes_file))
                    notes_txt = "\n".join("".join(p.itertext()).strip() for p in nr.iter(f"{ns_a}p") if "".join(p.itertext()).strip())
                info["slides"].append(
                    {"slide_no": s_idx, "layout": "", "title": texts[0] if texts else "", "texts": texts, "notes": notes_txt}
                )
            info["backend"] = "stdlib_ooxml"
    except Exception as exc:
        info["error"] = str(exc)
    return info


def _read_sources(input_dir: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    blocks: List[Dict[str, Any]] = []
    warnings: List[str] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        rel = str(p.relative_to(input_dir))
        if ext in {".md", ".txt", ".tex", ".csv", ".tsv"}:
            txt = p.read_text(encoding="utf-8", errors="replace").strip()
            if txt:
                blocks.append({"anchor": f"S{len(blocks)+1:03d}", "file": rel, "text": txt[:25000]})
        elif ext == ".pdf":
            extracted = False
            if importlib.util.find_spec("fitz") is not None:
                try:
                    import fitz  # type: ignore

                    doc = fitz.open(str(p))
                    for pg_i, pg in enumerate(doc, 1):
                        ptxt = pg.get_text("text").strip()
                        if ptxt:
                            blocks.append({"anchor": f"S{len(blocks)+1:03d}", "file": rel, "page": pg_i, "text": ptxt[:12000]})
                    extracted = True
                except Exception as exc:
                    warnings.append(f"PyMuPDF failed on {rel}: {exc}")
            if not extracted:
                for mod in ("pypdf", "PyPDF2"):
                    if importlib.util.find_spec(mod) is not None:
                        try:
                            m = __import__(mod)
                            reader = m.PdfReader(str(p))
                            for pg_i, pg in enumerate(reader.pages, 1):
                                ptxt = (pg.extract_text() or "").strip()
                                if ptxt:
                                    blocks.append({"anchor": f"S{len(blocks)+1:03d}", "file": rel, "page": pg_i, "text": ptxt[:12000]})
                            extracted = True
                            break
                        except Exception:
                            pass
            if not extracted:
                pdftotext = shutil.which("pdftotext")
                if pdftotext:
                    proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, timeout=60)
                    if proc.returncode == 0 and proc.stdout.strip():
                        blocks.append({"anchor": f"S{len(blocks)+1:03d}", "file": rel, "text": proc.stdout[:30000]})
                        extracted = True
            if not extracted:
                warnings.append(f"PDF {rel} could not be parsed (no fitz/pypdf/pdftotext available).")
    return blocks, warnings


def inspect_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"

    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""
    res_yaml = _find_resources_yaml(input_dir)
    resources = _sanitize_resources(res_yaml.read_text(encoding="utf-8", errors="replace")) if res_yaml else {}

    blocks, warnings = _read_sources(input_dir)
    media_dir = out_dir / "extracted_media"
    pptx_files = [_inspect_pptx_file(p, media_out_dir=media_dir) for p in sorted(input_dir.rglob("*.pptx"))]

    starting_deck = None
    template_deck = None
    for pd in pptx_files:
        fn = pd["file"].lower()
        if any(k in fn for k in ("start", "draft", "existing", "orig", "input", "deck")) and pd["slides"]:
            starting_deck = pd
        elif any(k in fn for k in ("template", "master", "theme")) or template_deck is None:
            template_deck = pd
    if starting_deck is None and len(pptx_files) >= 1 and pptx_files[0]["slides"] and "template" not in pptx_files[0]["file"].lower():
        starting_deck = pptx_files[0]

    deck_texts = []
    if starting_deck:
        for sl in starting_deck["slides"]:
            deck_texts.extend(sl["texts"])
    all_text = "\n".join(b["text"] for b in blocks) + "\n" + "\n".join(deck_texts) + "\n" + task_md
    registered_figs = sorted(set(FIG_RE.findall(all_text) + FIG_ZH_RE.findall(all_text)))
    registered_tabs = sorted(set(TAB_RE.findall(all_text) + TAB_ZH_RE.findall(all_text)))

    available_images: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            available_images.append(
                {"file": str(p), "rel_path": str(p.relative_to(input_dir)), "dimensions": _img_dims(p.read_bytes())}
            )
    for pd in pptx_files:
        available_images.extend(pd.get("extracted_media") or [])

    registry = {
        "case_id": case_data.get("case_id") or "",
        "audience": case_data.get("audience") or case_data.get("target_audience") or "academic peer/advisor",
        "slide_limit": case_data.get("slide_count") or case_data.get("max_slides") or case_data.get("slide_limit"),
        "output_contract": case_data.get("output_contract") or {},
        "contract_keys": _extract_contract_keys(case_data),
        "registered_figures": registered_figs,
        "registered_tables": registered_tabs,
        "available_images": available_images,
        "template_deck": template_deck,
        "starting_deck": starting_deck,
        "source_blocks": blocks,
        "resources": resources,
        "warnings": warnings,
        "task_md_excerpt": task_md[:2500],
    }

    (out_dir / "source_registry.json").write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    digest_lines = [
        f"# Presentation Case Digest (`{registry['case_id']}`)",
        f"- Audience: `{registry['audience']}` | Slide limit: `{registry['slide_limit']}`",
        f"- Registered Figures: `{registered_figs[:25]}`",
        f"- Registered Tables: `{registered_tabs[:25]}`",
        f"- Available Images ({len(available_images)}): `{[Path(im['file']).name for im in available_images[:12]]}`",
        f"- Template: `{template_deck['file'] if template_deck else 'None'}` (layouts={len(template_deck['layouts']) if template_deck else 0}, fonts={template_deck['theme_fonts'] if template_deck else {}})",
        f"- Starting Deck: `{starting_deck['file'] if starting_deck else 'None'}` (slides={len(starting_deck['slides']) if starting_deck else 0})",
        f"- Contract Keys: `{registry['contract_keys']}`",
        f"- Source Blocks: `{len(blocks)}` | Warnings: `{warnings}`",
    ]
    (out_dir / "case_digest.md").write_text("\n".join(digest_lines) + "\n", encoding="utf-8")
    return registry


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect presentation generation/editing Harbor case.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/ppt")
    args = parser.parse_args()
    reg = inspect_case(Path(args.input_dir), Path(args.out_dir))
    print(f"Inspected ppt case_id={reg['case_id']!r} figs={len(reg['registered_figures'])} tabs={len(reg['registered_tables'])} imgs={len(reg['available_images'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
