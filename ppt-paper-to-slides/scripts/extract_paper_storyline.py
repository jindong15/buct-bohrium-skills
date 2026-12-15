#!/usr/bin/env python3
"""
extract_paper_storyline.py (v2) — Extracts paper sections, verbatim Figure/Table/Metric
registry, embedded/attached figure assets, and .pptx template layouts/theme fonts for
Paper-to-PPT (ppt-c7b80f0d).

Pure Python 3.8+ stdlib (+ optional pymupdf/pypdf/pdftotext, python-pptx).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


FIG_CAPTION_RE = re.compile(r"\b((?:Fig(?:ure)?\.?|Scheme|Chart)\s*[A-Za-z]?\d+[A-Za-z]?)\b[:.\s]*([^\n]{0,180})", re.IGNORECASE)
TAB_CAPTION_RE = re.compile(r"\b(Table\s*[A-Za-z]?\d+[A-Za-z]?)\b[:.\s]*([^\n]{0,180})", re.IGNORECASE)
FIG_ZH_RE = re.compile(r"(图\s*\d+[A-Za-z]?)\s*[：:.\s]*([^\n]{0,120})")
TAB_ZH_RE = re.compile(r"(表\s*\d+[A-Za-z]?)\s*[：:.\s]*([^\n]{0,120})")
SCHEMATIC_RE = re.compile(r"\b(?:schematic|illustration|overview|pipeline|architecture|workflow)\b|(?:示意图|流程图|架构图)", re.IGNORECASE)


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
        for it in oc:
            keys.add(it["name"] if isinstance(it, dict) and "name" in it else str(it))
    return sorted(keys)


def _extract_theme_fonts(zf: zipfile.ZipFile) -> Dict[str, str]:
    fonts = {"major_latin": "Arial", "minor_latin": "Arial"}
    if "ppt/theme/theme1.xml" not in zf.namelist():
        return fonts
    try:
        ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        root = ET.fromstring(zf.read("ppt/theme/theme1.xml"))
        maj = root.find(f".//{ns}majorFont/{ns}latin")
        mn = root.find(f".//{ns}minorFont/{ns}latin")
        if maj is not None and maj.attrib.get("typeface"):
            fonts["major_latin"] = maj.attrib["typeface"]
        if mn is not None and mn.attrib.get("typeface"):
            fonts["minor_latin"] = mn.attrib["typeface"]
    except Exception:
        pass
    return fonts


def _inspect_pptx_template(pptx_path: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "file": pptx_path.name,
        "path": str(pptx_path.resolve()),
        "layouts": [],
        "slide_count": 0,
        "slide_size": None,
        "theme_fonts": {"major_latin": "Arial", "minor_latin": "Arial"},
    }
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            info["theme_fonts"] = _extract_theme_fonts(zf)
    except Exception:
        pass

    if importlib.util.find_spec("pptx") is not None:
        try:
            from pptx import Presentation  # type: ignore
            prs = Presentation(str(pptx_path))
            info["slide_size"] = {"width_emu": int(prs.slide_width), "height_emu": int(prs.slide_height)}
            info["slide_count"] = len(prs.slides)
            for idx, lay in enumerate(prs.slide_layouts):
                ph_types = [str(ph.placeholder_format.type) for ph in lay.placeholders]
                info["layouts"].append({"index": idx, "name": lay.name, "placeholders": ph_types})
            info["backend"] = "python-pptx"
            return info
        except Exception:
            pass
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = zf.namelist()
            slide_files = sorted(n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n))
            layout_files = sorted(n for n in names if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n))
            info["slide_count"] = len(slide_files)
            for idx, lf in enumerate(layout_files):
                try:
                    root = ET.fromstring(zf.read(lf))
                    csld = root.find("{http://schemas.openxmlformats.org/presentationml/2006/main}cSld")
                    lname = csld.attrib.get("name", f"Layout_{idx}") if csld is not None else f"Layout_{idx}"
                except Exception:
                    lname = f"Layout_{idx}"
                info["layouts"].append({"index": idx, "name": lname})
            if "ppt/presentation.xml" in names:
                proot = ET.fromstring(zf.read("ppt/presentation.xml"))
                ssz = proot.find("{http://schemas.openxmlformats.org/presentationml/2006/main}sldSz")
                if ssz is not None:
                    info["slide_size"] = {"width_emu": int(ssz.attrib.get("cx", 0)), "height_emu": int(ssz.attrib.get("cy", 0))}
            info["backend"] = "stdlib_ooxml"
    except Exception as exc:
        info["error"] = str(exc)
    return info


def _extract_pdf_pages(pdf_path: Path, rel: str, fig_out_dir: Path, warnings: List[str]) -> Tuple[List[Tuple[int, str]], List[Dict[str, Any]]]:
    pages: List[Tuple[int, str]] = []
    extracted_imgs: List[Dict[str, Any]] = []
    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
            doc = fitz.open(str(pdf_path))
            if doc.needs_pass:
                warnings.append(f"Encrypted PDF cannot be extracted: {rel}")
                doc.close()
                return [], []
            for pno in range(len(doc)):
                pg = doc[pno]
                txt = pg.get_text("text").strip()
                if len(txt) < 25:
                    warnings.append(f"PDF p.{pno + 1} ({rel}) has low text density; likely scanned.")
                pages.append((pno + 1, txt))
                for img_idx, im in enumerate(pg.get_images(full=True)[:4], 1):
                    try:
                        xref = im[0]
                        base = doc.extract_image(xref)
                        if base and base.get("width", 0) >= 180 and base.get("height", 0) >= 120:
                            fig_out_dir.mkdir(parents=True, exist_ok=True)
                            ext = base.get("ext", "png")
                            out_img = fig_out_dir / f"{pdf_path.stem}_p{pno+1}_img{img_idx}.{ext}"
                            out_img.write_bytes(base["image"])
                            extracted_imgs.append({"file": out_img.name, "path": str(out_img.resolve()), "source_pdf": rel, "page": pno + 1, "width": base["width"], "height": base["height"]})
                    except Exception:
                        pass
            doc.close()
            return pages, extracted_imgs
        except Exception as exc:
            warnings.append(f"pymupdf failed on {rel}: {exc}")

    for mod in ("pypdf", "PyPDF2"):
        if importlib.util.find_spec(mod) is not None:
            try:
                m = __import__(mod)
                reader = m.PdfReader(str(pdf_path))
                for pno, pg in enumerate(reader.pages, 1):
                    pages.append((pno, (pg.extract_text() or "").strip()))
                return pages, []
            except Exception as exc:
                warnings.append(f"{mod} failed on {rel}: {exc}")

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            for pno, chunk in enumerate(proc.stdout.split("\x0c"), 1):
                if chunk.strip():
                    pages.append((pno, chunk.strip()))
            return pages, []

    warnings.append(f"No PDF backend (pymupdf/pypdf/pdftotext) available for {rel}.")
    return [], []


def _read_text_sources(input_dir: Path, case_data: Dict[str, Any], out_dir: Path) -> Tuple[List[Dict[str, Any]], List[str], List[Dict[str, Any]], List[str]]:
    blocks: List[Dict[str, Any]] = []
    source_files: List[str] = []
    image_assets: List[Dict[str, Any]] = []
    warnings: List[str] = []
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())

    def add_blk(sec: str, txt: str, fname: str, page: Optional[int] = None) -> None:
        c = txt.strip()
        if c:
            blocks.append({"anchor": f"B{len(blocks) + 1:03d}", "section": sec, "file": fname, "page": page, "text": c})

    for k in ("paper_text", "manuscript", "content", "abstract"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            add_blk(k.title(), v, "case.json")

    for p in files:
        low = p.name.lower()
        sfx = p.suffix.lower()
        rel = str(p.relative_to(input_dir))
        if low in ("case.json", "task.md") or sfx == ".pptx":
            continue
        if sfx in (".png", ".jpg", ".jpeg"):
            image_assets.append({"file": rel, "path": str(p.resolve())})
            continue
        if sfx in (".md", ".txt"):
            sec = "Document"
            for blk in re.split(r"\r?\n\s*\r?\n", p.read_text(encoding="utf-8", errors="replace")):
                c = blk.strip()
                if not c:
                    continue
                if c.startswith("#"):
                    sec = c.splitlines()[0].lstrip("#").strip()[:80]
                    if "\n" not in c:
                        continue
                add_blk(sec, c, rel)
            source_files.append(rel)
        elif sfx == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            source_files.append(rel)
            if isinstance(obj, dict):
                if isinstance(obj.get("title"), str):
                    add_blk("Title", obj["title"], rel)
                if isinstance(obj.get("abstract"), str):
                    add_blk("Abstract", obj["abstract"], rel)
                for key in ("sections", "paragraphs", "blocks"):
                    val = obj.get(key)
                    if isinstance(val, list):
                        for it in val:
                            if isinstance(it, str):
                                add_blk("Body", it, rel)
                            elif isinstance(it, dict):
                                sec = str(it.get("section") or it.get("title") or it.get("heading") or "Body")
                                if isinstance(it.get("paragraphs"), list):
                                    for sub in it["paragraphs"]:
                                        add_blk(sec, sub if isinstance(sub, str) else str(sub.get("text", "")), rel)
                                else:
                                    add_blk(sec, str(it.get("text") or it.get("content") or ""), rel)
        elif sfx == ".pdf":
            source_files.append(rel)
            pages, pdf_imgs = _extract_pdf_pages(p, rel, out_dir / "pdf_figures", warnings)
            image_assets.extend(pdf_imgs)
            for pno, txt in pages:
                for blk in re.split(r"\n\s*\n", txt):
                    add_blk(f"Page {pno}", re.sub(r"\s+", " ", blk), rel, page=pno)
    return blocks, source_files, image_assets, warnings


def _norm_ref_id(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw.strip()).lower()
    s = s.replace("figure ", "fig ").replace("fig.", "fig").replace("scheme ", "scheme ")
    return re.sub(r"\s+", "", s)


def extract_storyline(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = next((p for p in input_dir.rglob("*") if p.is_file() and p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    blocks, source_files, image_assets, warnings = _read_text_sources(input_dir, case_data, out_dir)
    pptx_files = sorted(p for p in input_dir.rglob("*.pptx") if p.is_file())
    templates = [_inspect_pptx_template(pp) for pp in pptx_files]

    fig_registry: Dict[str, Dict[str, Any]] = {}
    for b in blocks:
        txt = b["text"]
        for rx, kind in ((FIG_CAPTION_RE, "figure"), (TAB_CAPTION_RE, "table"), (FIG_ZH_RE, "figure"), (TAB_ZH_RE, "table")):
            for m in rx.finditer(txt):
                raw_id = m.group(1).strip()
                norm_id = _norm_ref_id(raw_id)
                cap = m.group(2).strip()
                is_schematic = bool(SCHEMATIC_RE.search(cap) or "scheme" in raw_id.lower())
                if norm_id not in fig_registry:
                    fig_registry[norm_id] = {
                        "canonical_id": raw_id,
                        "norm_id": norm_id,
                        "kind": kind,
                        "is_schematic_not_data": is_schematic,
                        "anchor": b["anchor"],
                        "section": b["section"],
                        "page": b.get("page"),
                        "caption_preview": cap[:150],
                    }

    registry = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "output_contract_keys": _extract_contract_keys(case_data),
        "target_audience": case_data.get("audience") or case_data.get("target_audience") or "academic seminar",
        "target_slide_count": case_data.get("slide_count") or case_data.get("max_slides") or "unspecified (typical 8-12)",
        "duration_minutes": case_data.get("duration_minutes") or case_data.get("time_limit"),
        "source_files": source_files,
        "image_assets": image_assets,
        "templates": templates,
        "warnings": warnings,
        "figures_and_tables": list(fig_registry.values()),
        "sections_seen": list(dict.fromkeys(b["section"] for b in blocks)),
        "blocks": blocks,
    }
    (out_dir / "paper_registry.json").write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Paper-to-PPT Storyline & Template Digest (`case_id={registry['case_id']}`)",
        f"- **Audience**: `{registry['target_audience']}` | **Slide budget**: `{registry['target_slide_count']}` | **Duration**: `{registry['duration_minutes']}`",
        f"- **Required `output_contract` fields**: `{registry['output_contract_keys']}`",
        f"- **Templates found**: {[(t['file'], len(t['layouts']), t.get('slide_count')) for t in templates]}",
        f"- **Image assets available**: {[im['file'] for im in image_assets[:8]]}",
        "\n## Registered Figures & Tables (ONLY Cite These Verified IDs!)",
    ]
    for ft in registry["figures_and_tables"][:16]:
        sch = " [SCHEMATIC - NOT DATA]" if ft["is_schematic_not_data"] else ""
        lines.append(f"- `{ft['canonical_id']}` ({ft['kind']}{sch}) @ `{ft['anchor']}`: {ft['caption_preview'][:100]}")
    if not registry["figures_and_tables"]:
        lines.append("- None explicitly captioned in extracted text; cite section anchors instead.")
    lines.append("\n## Sections & Content Preview")
    for b in blocks[:12]:
        lines.append(f"- `{b['anchor']}` [{b['section']}]: {b['text'][:100]}...")
    if warnings:
        lines.append("\n## Warnings")
        for w in warnings[:6]:
            lines.append(f"- {w}")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `paper_registry.json`)\n"
    (out_dir / "storyline_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": registry["case_id"],
        "block_count": len(blocks),
        "registered_figures_tables": len(fig_registry),
        "image_assets": len(image_assets),
        "templates_found": len(templates),
        "digest_path": str(out_dir / "storyline_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract storyline, Fig/Table registry, image assets & template spec.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(extract_storyline(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
