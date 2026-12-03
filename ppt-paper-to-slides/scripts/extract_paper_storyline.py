#!/usr/bin/env python3
"""
extract_paper_storyline.py — Extracts paper sections, verbatim Figure/Table/Metric
registry, and .pptx template/starting-deck structure for Paper-to-PPT (ppt-c7b80f0d).

Pure Python 3.8+ stdlib (+ optional pymupdf, python-pptx).
Outputs:
  - paper_registry.json: sections, registered Fig/Table IDs, numeric claims, template spec
  - storyline_digest.md: compact <= 3 KB summary
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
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
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return sorted(keys)


def _inspect_pptx_template(pptx_path: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {"file": pptx_path.name, "path": str(pptx_path), "layouts": [], "slide_count": 0, "slide_size": None}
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
    # Pure stdlib OOXML inspection fallback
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


def _read_text_sources(input_dir: Path, case_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    blocks: List[Dict[str, Any]] = []
    source_files: List[str] = []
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
        if low in ("case.json", "task.md") or p.suffix.lower() in (".pptx", ".png", ".jpg", ".jpeg"):
            continue
        rel = str(p.relative_to(input_dir))
        sfx = p.suffix.lower()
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
            if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
                try:
                    import pymupdf as fitz  # type: ignore
                except ImportError:
                    import fitz  # type: ignore
                doc = fitz.open(str(p))
                if doc.needs_pass:
                    warnings.append(f"Encrypted PDF cannot be extracted: {rel}")
                    doc.close()
                    continue
                for pno in range(len(doc)):
                    txt = doc[pno].get_text("text").strip()
                    if len(txt) < 25:
                        warnings.append(f"PDF p.{pno + 1} ({rel}) has low text density; likely scanned.")
                    for blk in re.split(r"\n\s*\n", txt):
                        add_blk(f"Page {pno + 1}", re.sub(r"\s+", " ", blk), rel, page=pno + 1)
                doc.close()
            else:
                warnings.append(f"No PDF backend installed for {rel}; provide parsed text or install pymupdf.")
    return blocks, source_files, warnings


def _norm_ref_id(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw.strip()).lower()
    s = s.replace("figure ", "fig ").replace("fig.", "fig").replace("scheme ", "scheme ")
    return re.sub(r"\s+", "", s)


def extract_storyline(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = next((p for p in input_dir.rglob("*") if p.is_file() and p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    blocks, source_files, warnings = _read_text_sources(input_dir, case_data)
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
        "templates": templates,
        "warnings": warnings,
        "figures_and_tables": list(fig_registry.values()),
        "sections_seen": list(dict.fromkeys(b["section"] for b in blocks)),
        "blocks": blocks,
    }
    (out_dir / "paper_registry.json").write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact <= 3 KB digest
    lines = [
        f"# Paper-to-PPT Storyline & Template Digest (`case_id={registry['case_id']}`)",
        f"- **Audience**: `{registry['target_audience']}` | **Slide budget**: `{registry['target_slide_count']}` | **Duration**: `{registry['duration_minutes']}`",
        f"- **Required `output_contract` fields**: `{registry['output_contract_keys']}`",
        f"- **Templates found**: {[(t['file'], len(t['layouts']), t.get('slide_count')) for t in templates]}",
        "\n## Registered Figures & Tables (ONLY Cite These Verified IDs!)",
    ]
    for ft in registry["figures_and_tables"][:16]:
        sch = " [SCHEMATIC - NOT DATA]" if ft["is_schematic_not_data"] else ""
        lines.append(f"- `{ft['canonical_id']}` ({ft['kind']}{sch}) @ `{ft['anchor']}`: {ft['caption_preview'][:100]}")
    if not registry["figures_and_tables"]:
        lines.append("- None explicitly captioned in extracted text; cite section anchors instead.")
    lines.append("\n## Sections & Content Preview")
    for b in blocks[:14]:
        lines.append(f"- `{b['anchor']}` [{b['section']}]: {b['text'][:105]}...")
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
        "templates_found": len(templates),
        "digest_path": str(out_dir / "storyline_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract storyline, Fig/Table registry & template spec.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(extract_storyline(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
