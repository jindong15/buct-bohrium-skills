#!/usr/bin/env python3
"""
inspect_template.py — Pure stdlib (+ optional python-pptx/pymupdf) analyzer for
ppt-template-layout-adapt (ppt-710fbc72). Extracts template slide size, theme fonts,
theme colors, slideLayout placeholder boxes, source content, and output_contract.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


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


def _inspect_template_ooxml(pptx_path: Path) -> Dict[str, Any]:
    ns_a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    ns_p = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    prof: Dict[str, Any] = {
        "file": pptx_path.name,
        "path": str(pptx_path),
        "slide_size": {"width_emu": 12192000, "height_emu": 6858000},
        "theme_fonts": {},
        "theme_colors": {},
        "layouts": [],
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
            for tag, key in (("majorFont", "major_latin"), ("minorFont", "minor_latin")):
                node = tr.find(f".//{ns_a}{tag}/{ns_a}latin")
                if node is not None and node.attrib.get("typeface"):
                    prof["theme_fonts"][key] = node.attrib["typeface"]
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
                    off = xfrm.find(f"{ns_a}off")
                    ext = xfrm.find(f"{ns_a}ext")
                    if off is not None and ext is not None:
                        box = {
                            "x": int(off.attrib.get("x", 0)),
                            "y": int(off.attrib.get("y", 0)),
                            "cx": int(ext.attrib.get("cx", 0)),
                            "cy": int(ext.attrib.get("cy", 0)),
                        }
                phs.append({"type": ph.attrib.get("type", "body"), "idx": ph.attrib.get("idx", "0"), "box": box})
            prof["layouts"].append({"index": idx, "file": lf, "name": lname, "placeholders": phs})
    return prof


def inspect_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    pptx_files = sorted(input_dir.rglob("*.pptx"))
    templates = [_inspect_template_ooxml(p) for p in pptx_files]
    chosen = next((t for t in templates if any(k in t["file"].lower() for k in ("template", "master", "theme"))), templates[0] if templates else None)

    sources: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".md", ".txt", ".csv", ".tsv"}:
            sources.append({"file": str(p.relative_to(input_dir)), "text_preview": p.read_text(encoding="utf-8", errors="replace")[:4000]})

    profile = {
        "case_id": case_data.get("case_id") or "",
        "template": chosen,
        "all_pptx_files": [t["file"] for t in templates],
        "output_contract": case_data.get("output_contract") or {},
        "contract_keys": _extract_contract_keys(case_data),
        "text_sources": sources,
        "task_md_excerpt": task_md[:2500],
    }
    (out_dir / "template_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    digest = [
        f"# Template Adaptation Digest (`{profile['case_id']}`)",
        f"- Template: `{chosen['file'] if chosen else 'None'}`",
        f"- Slide size (EMU): `{chosen['slide_size'] if chosen else 'Default 16:9'}`",
        f"- Theme fonts: `{chosen['theme_fonts'] if chosen else {}}`",
        f"- Layouts: `{[(l['index'], l['name']) for l in (chosen['layouts'] if chosen else [])]}`",
        f"- Contract keys: `{profile['contract_keys']}`",
    ]
    (out_dir / "template_digest.md").write_text("\n".join(digest) + "\n", encoding="utf-8")
    return profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect PPT template masters, theme & placeholders.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/ppt")
    args = parser.parse_args()
    prof = inspect_case(Path(args.input_dir), Path(args.out_dir))
    print(f"Profiled template case_id={prof['case_id']!r} layouts={len((prof.get('template') or {}).get('layouts', []))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
