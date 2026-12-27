#!/usr/bin/env python3
"""
inspect_presentation_case.py (v3) — Comprehensive harbor input inspector for
ppt-academic-gen-edit (ppt-6ad93034).

Extracts:
  - case.json/input.json + task.md constraints (slide_count_rule, duration_minutes,
    target_audience, required_output_files, contract_keys) + safe resources.yaml
  - Full-text ingestion (.pdf via pymupdf -> pypdf -> pdftotext + deduplicated embedded
    images, .docx via stdlib XML, .md/.txt/.tex/.csv/.tsv/.json) saved to extracted_sources/
  - Full OOXML .pptx inspection (slide_size, safe_zone, major/minor latin/ea/cs fonts,
    theme_colors, master_background, layouts w/ role & slideMaster box fallback, slides w/
    texts/tables/notes/slide_xml_sha256, extracted_media, baseline_issues)
  - Reliable template_deck vs starting_deck disambiguation + fc-list font_availability
  - Caption-prioritized Figure/Table registry (with is_schematic_not_data OR-merge) plus
    backward-compatible registered_figures & registered_tables string lists
Outputs source_registry.json and compact case_digest.md.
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


NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
NS_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
NS_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

SECRET_KEY_RE = re.compile(r"(api[_-]?key|token|secret|password|credential|auth)", re.I)

FIG_ID_PAT = r"(?:Fig(?:ure)?\.?|Scheme|Chart)\s*S?\d+[A-Za-z]?"
TAB_ID_PAT = r"Table\s*S?\d+[A-Za-z]?"
FIG_ZH_PAT = r"图\s*S?\d+[A-Za-z]?"
TAB_ZH_PAT = r"表\s*S?\d+[A-Za-z]?"

FIG_CAP_RE = re.compile(rf"(?:^|[\n\r]|(?<=[.!?。；;]\s))\s*({FIG_ID_PAT})\s*([:：.\-—–])\s*([^\n\r]{{1,220}})", re.I)
TAB_CAP_RE = re.compile(rf"(?:^|[\n\r]|(?<=[.!?。；;]\s))\s*({TAB_ID_PAT})\s*([:：.\-—–])\s*([^\n\r]{{1,220}})", re.I)
FIG_ZH_CAP_RE = re.compile(rf"(?:^|[\n\r]|(?<=[.!?。；;]\s))\s*({FIG_ZH_PAT})\s*([:：.\-—–\s])\s*([^\n\r]{{1,160}})")
TAB_ZH_CAP_RE = re.compile(rf"(?:^|[\n\r]|(?<=[.!?。；;]\s))\s*({TAB_ZH_PAT})\s*([:：.\-—–\s])\s*([^\n\r]{{1,160}})")

FIG_INL_RE = re.compile(rf"\b({FIG_ID_PAT})\b[:.\s]*([^\n\r]{{0,160}})", re.I)
TAB_INL_RE = re.compile(rf"\b({TAB_ID_PAT})\b[:.\s]*([^\n\r]{{0,160}})", re.I)
FIG_ZH_INL_RE = re.compile(rf"({FIG_ZH_PAT})\s*[:：.\s]*([^\n\r]{{0,120}})")
TAB_ZH_INL_RE = re.compile(rf"({TAB_ZH_PAT})\s*[:：.\s]*([^\n\r]{{0,120}})")

SCHEMATIC_RE = re.compile(
    r"\b(?:schematic|illustration|overview|pipeline|architecture|workflow|concept(?:ual)?|framework|mechanism diagram)\b"
    r"|(?:示意图|流程图|架构图|机理图|框架图|路线图|概念图)",
    re.I,
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for ch in iter(lambda: fh.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _norm_ref(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw.strip()).lower()
    s = s.replace("figure ", "fig ").replace("fig.", "fig")
    return re.sub(r"\s+", "", s)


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


def _extract_task_constraints(case_data: Dict[str, Any], task_md: str) -> Dict[str, Any]:
    blob = f"{task_md}\n{json.dumps(case_data, ensure_ascii=False)}"
    exact_s = case_data.get("exact_slides")
    min_s = case_data.get("min_slides")
    max_s = case_data.get("slide_limit") or case_data.get("max_slides")
    if exact_s is None:
        m = re.search(r"(?:exactly|strictly|共|严格)\s*(\d{1,2})\s*(?:slides?|页)", blob, re.I)
        if m:
            exact_s = int(m.group(1))
    if max_s is None:
        m = re.search(r"(?:max(?:imum)?|up to|at most|最多|不超过)\s*(\d{1,2})\s*(?:slides?|页)", blob, re.I)
        if m:
            max_s = int(m.group(1))
    if min_s is None:
        m = re.search(r"(?:min(?:imum)?|at least|不少于|至少)\s*(\d{1,2})\s*(?:slides?|页)", blob, re.I)
        if m:
            min_s = int(m.group(1))
    if exact_s is None and min_s is None and max_s is None:
        m = re.search(r"(\d{1,2})\s*[-–~至]\s*(\d{1,2})\s*(?:slides?|页)", blob, re.I)
        if m:
            min_s, max_s = int(m.group(1)), int(m.group(2))

    dur = case_data.get("duration_minutes") or case_data.get("talk_duration_minutes") or case_data.get("time_limit")
    if isinstance(dur, str):
        m = re.search(r"(\d{1,3})", dur)
        dur = int(m.group(1)) if m else None
    if dur is None:
        m = re.search(r"(\d{1,3})\s*(?:minutes?|mins?|分钟)", blob, re.I)
        if m:
            dur = int(m.group(1))

    aud = case_data.get("target_audience") or case_data.get("audience") or ""
    if not aud:
        m = re.search(r"(?:audience|受众|面向)[：:\s]+([^\n.;。；]{2,60})", task_md, re.I)
        if m:
            aud = m.group(1).strip()

    req_files: List[str] = []
    for m in re.finditer(r"(/app/output/[A-Za-z0-9_.\-/]+\.(?:pptx|pdf|json|md))", blob):
        if m.group(1) not in req_files:
            req_files.append(m.group(1))

    return {
        "slide_count_rule": {
            "exact_slides": int(exact_s) if exact_s is not None else None,
            "min_slides": int(min_s) if min_s is not None else None,
            "max_slides": int(max_s) if max_s is not None else None,
        },
        "duration_minutes": int(dur) if dur is not None else None,
        "target_audience": str(aud),
        "required_output_files": req_files,
    }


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
        alias = {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}.get(schm.attrib["val"], schm.attrib["val"])
        if alias in theme_colors:
            return theme_colors[alias]
    return None


def _parse_placeholder_list(root: ET.Element) -> List[Dict[str, Any]]:
    phs: List[Dict[str, Any]] = []
    for sp in root.iter(f"{NS_P}sp"):
        ph = sp.find(f".//{NS_P}ph")
        if ph is None:
            continue
        cnv = sp.find(f".//{NS_P}cNvPr")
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
            idx_val = int(idx_raw) if idx_raw is not None else 0
        except ValueError:
            idx_val = 0
        phs.append({"type": ph.attrib.get("type", "body"), "idx": idx_val, "name": cnv.attrib.get("name", "") if cnv is not None else "", "box": box})
    return phs


def _infer_layout_role(layout_name: str, layout_type: str, phs: List[Dict[str, Any]]) -> str:
    ln, lt = layout_name.lower(), layout_type.lower()
    types = [str(p.get("type", "")).lower() for p in phs]
    body_count = sum(1 for t in types if t in {"body", "obj", "pic", "tbl", "chart"})
    if lt in {"title", "cttitle"} or "title slide" in ln or "cover" in ln or "封面" in layout_name:
        return "cover"
    if "ctrtitle" in types or ("title" in types and "subtitle" in types and body_count == 0):
        return "cover"
    if lt == "sechdr" or "section" in ln or "章节" in layout_name:
        return "section"
    if "pic" in types or "picture" in ln or "caption" in ln:
        return "picture_caption"
    if lt == "twoobj" or "two" in ln or "comparison" in ln or "双栏" in layout_name or body_count >= 2:
        return "two_column"
    if lt == "blank" or "blank" in ln or not phs:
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
        avail = {fam.strip().lower() for line in proc.stdout.splitlines() for fam in line.split(",") if fam.strip()}
        installed: Dict[str, bool] = {}
        missing: List[str] = []
        for k, v in theme_fonts.items():
            if not v or v.startswith("+"):
                continue
            ok = v.lower() in avail
            installed[f"{k}:{v}"] = ok
            if not ok and v not in missing:
                missing.append(v)
        return {"checked": True, "installed": installed, "missing": missing}
    except Exception as exc:
        return {"checked": False, "reason": str(exc), "installed": {}, "missing": []}


def _inspect_pptx_file(pptx_path: Path, media_out_dir: Optional[Path] = None) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "file": pptx_path.name,
        "path": str(pptx_path.resolve()),
        "sha256": _sha256(pptx_path),
        "slide_size": {"width_emu": 12192000, "height_emu": 6858000, "aspect_ratio": "16:9"},
        "safe_zone": {},
        "theme_fonts": {},
        "theme_colors": {},
        "master_background": "#FFFFFF",
        "layouts": [],
        "slides": [],
        "extracted_media": [],
        "baseline_issues": [],
        "backend": "stdlib_ooxml",
    }
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = set(zf.namelist())
            if "ppt/presentation.xml" in names:
                pr = ET.fromstring(zf.read("ppt/presentation.xml"))
                ssz = pr.find(f"{NS_P}sldSz")
                if ssz is not None:
                    sw, sh = int(ssz.attrib.get("cx", 12192000)), int(ssz.attrib.get("cy", 6858000))
                    ratio = "16:9" if abs(sw / max(1, sh) - 16 / 9) < 0.03 else ("4:3" if abs(sw / max(1, sh) - 4 / 3) < 0.03 else f"{sw/max(1,sh):.2f}:1")
                    info["slide_size"] = {"width_emu": sw, "height_emu": sh, "aspect_ratio": ratio}
            sw, sh = info["slide_size"]["width_emu"], info["slide_size"]["height_emu"]
            info["safe_zone"] = {"left_emu": int(sw * 0.05), "top_emu": int(sh * 0.05), "width_emu": int(sw * 0.90), "height_emu": int(sh * 0.87)}

            theme_files = sorted(n for n in names if re.match(r"^ppt/theme/theme\d+\.xml$", n))
            if theme_files:
                tr = ET.fromstring(zf.read(theme_files[0]))
                for tag, prefix in (("majorFont", "major"), ("minorFont", "minor")):
                    for script in ("latin", "ea", "cs"):
                        node = tr.find(f".//{NS_A}{tag}/{NS_A}{script}")
                        if node is not None and node.attrib.get("typeface"):
                            info["theme_fonts"][f"{prefix}_{script}"] = node.attrib["typeface"]
                cs = tr.find(f".//{NS_A}clrScheme")
                if cs is not None:
                    for ch in cs:
                        nm = ch.tag.split("}")[-1]
                        srgb, sysc = ch.find(f"{NS_A}srgbClr"), ch.find(f"{NS_A}sysClr")
                        if srgb is not None and srgb.attrib.get("val"):
                            info["theme_colors"][nm] = "#" + srgb.attrib["val"].upper()
                        elif sysc is not None and sysc.attrib.get("lastClr"):
                            info["theme_colors"][nm] = "#" + sysc.attrib["lastClr"].upper()

            master_phs: List[Dict[str, Any]] = []
            m_files = sorted(n for n in names if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml$", n))
            if m_files:
                mr = ET.fromstring(zf.read(m_files[0]))
                master_phs = _parse_placeholder_list(mr)
                resolved_bg = _resolve_color_node(mr.find(f".//{NS_P}cSld/{NS_P}bg"), info["theme_colors"])
                if resolved_bg:
                    info["master_background"] = resolved_bg

            layout_files = sorted((n for n in names if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n)), key=lambda s: int(re.findall(r"\d+", s)[-1]))
            layout_name_by_file: Dict[str, str] = {}
            for idx, lf in enumerate(layout_files):
                lr = ET.fromstring(zf.read(lf))
                csld = lr.find(f"{NS_P}cSld")
                lname = csld.attrib.get("name", f"Layout_{idx}") if csld is not None else f"Layout_{idx}"
                ltype = lr.attrib.get("type", "")
                phs = _parse_placeholder_list(lr)
                for p in phs:
                    if p["box"] is None:
                        fb = next(
                            (mp for mp in master_phs if mp["type"] == p["type"] and mp["box"] is not None),
                            next((mp for mp in master_phs if mp["idx"] == p["idx"] and mp["box"] is not None), None),
                        )
                        if fb:
                            p["box"] = fb["box"]
                layout_name_by_file[lf] = lname
                info["layouts"].append({"index": idx, "file": lf, "name": lname, "layout_type": ltype, "role": _infer_layout_role(lname, ltype, phs), "placeholders": phs})

            if media_out_dir is not None:
                for mf in sorted(n for n in names if n.startswith("ppt/media/")):
                    if Path(mf).suffix.lower() in {".png", ".jpg", ".jpeg"}:
                        raw = zf.read(mf)
                        media_out_dir.mkdir(parents=True, exist_ok=True)
                        dst = media_out_dir / f"{pptx_path.stem}_{Path(mf).name}"
                        dst.write_bytes(raw)
                        dims = _img_dims(raw)
                        info["extracted_media"].append({"file": str(dst.resolve()), "name": dst.name, "archive_path": mf, "dimensions": list(dims) if dims else None})

            slide_files = sorted((n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)), key=lambda s: int(re.findall(r"\d+", s)[-1]))
            for s_idx, sf in enumerate(slide_files, 1):
                raw_xml = zf.read(sf)
                sr = ET.fromstring(raw_xml)
                s_num = re.findall(r"\d+", sf)[-1]
                rel_file = f"ppt/slides/_rels/slide{s_num}.xml.rels"
                layout_name = ""
                notes_target = ""
                if rel_file in names:
                    for rel in ET.fromstring(zf.read(rel_file)):
                        rt, tgt = rel.attrib.get("Type", ""), rel.attrib.get("Target", "")
                        if rt.endswith("/slideLayout"):
                            layout_name = layout_name_by_file.get(tgt.replace("../", "ppt/"), Path(tgt).name)
                        elif rt.endswith("/notesSlide"):
                            notes_target = tgt.replace("../", "ppt/")
                texts = ["".join(t.text or "" for t in sp.iter(f"{NS_A}t")).strip() for sp in sr.iter(f"{NS_P}sp")]
                texts = [t for t in texts if t]
                for sp in sr.iter(f"{NS_P}sp"):
                    for rpr in sp.iter(f"{NS_A}rPr"):
                        if "sz" in rpr.attrib and int(rpr.attrib["sz"]) < 1200:
                            info["baseline_issues"].append(f"Slide {s_idx}: crushed font {int(rpr.attrib['sz'])/100:.1f} pt")
                tables = []
                for tbl in sr.iter(f"{NS_A}tbl"):
                    rows_d = [[" ".join("".join(t.text or "" for t in p.iter(f"{NS_A}t")).strip() for p in tc.findall(f".//{NS_A}p")).strip() for tc in tr_el.findall(f"{NS_A}tc")] for tr_el in tbl.findall(f"{NS_A}tr")]
                    if rows_d:
                        tables.append({"headers": rows_d[0], "rows": rows_d[1:]})
                nf = notes_target or f"ppt/notesSlides/notesSlide{s_num}.xml"
                notes_txt = ""
                if nf in names:
                    nr = ET.fromstring(zf.read(nf))
                    notes_txt = " ".join((t.text or "").strip() for t in nr.iter(f"{NS_A}t") if (t.text or "").strip())
                if not notes_txt:
                    info["baseline_issues"].append(f"Slide {s_idx}: missing speaker notes")
                info["slides"].append({
                    "slide_no": s_idx,
                    "layout": layout_name,
                    "title": texts[0] if texts else "",
                    "texts": texts,
                    "tables": tables,
                    "notes": notes_txt,
                    "slide_xml_sha256": hashlib.sha256(raw_xml).hexdigest(),
                })
            info["baseline_issues"] = sorted(set(info["baseline_issues"]))
    except Exception as exc:
        info["error"] = str(exc)
    return info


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
        for ch in body:
            tag = ch.tag.split("}")[-1]
            if tag == "p":
                txt = "".join(t.text or "" for t in ch.iter(f"{NS_W}t")).strip()
                if txt:
                    blocks.append(txt)
            elif tag == "tbl":
                for row in ch.findall(f"{NS_W}tr"):
                    cells = [" ".join("".join(t.text or "" for t in p.iter(f"{NS_W}t")).strip() for p in tc.findall(f".//{NS_W}p")).strip() for tc in row.findall(f"{NS_W}tc")]
                    if any(cells):
                        blocks.append(" | ".join(cells))
        return "\n\n".join(blocks)
    except Exception:
        return ""


def _read_sources(input_dir: Path, out_dir: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    blocks: List[Dict[str, Any]] = []
    source_records: List[Dict[str, Any]] = []
    pdf_imgs: List[Dict[str, Any]] = []
    warnings: List[str] = []
    src_dir = out_dir / "extracted_sources"
    media_dir = out_dir / "extracted_media"
    src_dir.mkdir(parents=True, exist_ok=True)

    def _save_src(rel: str, txt: str, kind: str, extra: Optional[Dict[str, Any]] = None) -> None:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", rel)
        ep = src_dir / f"{safe}.txt"
        ep.write_text(txt, encoding="utf-8")
        rec = {"file": rel, "kind": kind, "char_count": len(txt), "extracted_text_file": str(ep.resolve())}
        if extra:
            rec.update(extra)
        source_records.append(rec)

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        rel = str(p.relative_to(input_dir))
        if p.name.lower() in {"case.json", "input.json", "task.md"}:
            continue
        if ext in {".md", ".txt", ".tex", ".csv", ".tsv", ".json"}:
            txt = p.read_text(encoding="utf-8", errors="replace").strip()
            if txt:
                _save_src(rel, txt, ext)
                blocks.append({"anchor": f"S{len(blocks)+1:03d}", "file": rel, "text": txt[:25000]})
        elif ext == ".docx":
            txt = _read_docx_text(p)
            _save_src(rel, txt, ".docx")
            if txt:
                blocks.append({"anchor": f"S{len(blocks)+1:03d}", "file": rel, "text": txt[:25000]})
            else:
                warnings.append(f"DOCX {rel} yielded empty text.")
        elif ext == ".pdf":
            extracted = False
            engine = "unavailable"
            full_parts: List[str] = []
            if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
                try:
                    try:
                        import pymupdf as fitz  # type: ignore
                    except ImportError:
                        import fitz  # type: ignore
                    doc = fitz.open(str(p))
                    if doc.needs_pass:
                        warnings.append(f"Encrypted PDF cannot be extracted: {rel}")
                        engine = "encrypted"
                    else:
                        seen_x: Set[int] = set()
                        for pg_i, pg in enumerate(doc, 1):
                            ptxt = pg.get_text("text").strip()
                            if len(ptxt) < 25:
                                warnings.append(f"PDF p.{pg_i} ({rel}) has low text density; likely scanned.")
                            full_parts.append(f"--- Page {pg_i} ---\n{ptxt}")
                            if ptxt:
                                blocks.append({"anchor": f"S{len(blocks)+1:03d}", "file": rel, "page": pg_i, "text": ptxt[:12000]})
                            for im in pg.get_images(full=True):
                                xref = im[0]
                                if xref in seen_x:
                                    continue
                                seen_x.add(xref)
                                try:
                                    base = doc.extract_image(xref)
                                    w, h = int(base.get("width", 0)), int(base.get("height", 0))
                                    iext = str(base.get("ext", "")).lower()
                                    if base.get("image") and w >= 120 and h >= 120 and iext in {"png", "jpg", "jpeg"}:
                                        media_dir.mkdir(parents=True, exist_ok=True)
                                        dst = media_dir / f"{p.stem}_p{pg_i}_x{xref}.{iext}"
                                        dst.write_bytes(base["image"])
                                        pdf_imgs.append({"file": str(dst.resolve()), "name": dst.name, "dimensions": [w, h]})
                                except Exception:
                                    pass
                            # Filtered vector-plot fallback (only when 0 bitmaps, caption match, and >= 8 vector drawings)
                            if not any(d.get("name", "").startswith(f"{p.stem}_p{pg_i}_") for d in pdf_imgs) and re.search(r"\b(?:Fig(?:ure)?\.?|Scheme)\s*\d+|图\s*\d+", ptxt, re.I):
                                try:
                                    if len(pg.get_drawings()) >= 8 and importlib.util.find_spec("PIL") is not None:
                                        from PIL import Image  # type: ignore
                                        rdir = media_dir.parent / "pdf_page_renders"
                                        rdir.mkdir(parents=True, exist_ok=True)
                                        fpng = rdir / f"{p.stem}_p{pg_i}.png"
                                        pg.get_pixmap(dpi=180).save(str(fpng))
                                        im = Image.open(fpng).convert("RGB")
                                        gray = im.convert("L")
                                        gw, gh = im.size
                                        pix = gray.load()
                                        sx = max(1, gw // 240)
                                        ri = [sum(1 for x in range(0, gw, sx) if pix[x, y] < 242) / max(1, len(range(0, gw, sx))) for y in range(gh)]
                                        bands, in_b, sy = [], False, 0
                                        for y, r in enumerate(ri):
                                            if r > 0.015 and not in_b:
                                                in_b, sy = True, y
                                            elif r <= 0.015 and in_b:
                                                if (y - sy) >= int(gh * 0.14):
                                                    bands.append((sy, y))
                                                in_b = False
                                        if in_b and (gh - sy) >= int(gh * 0.14):
                                            bands.append((sy, gh))
                                        if bands:
                                            y0, y1 = max(bands, key=lambda b: b[1] - b[0])
                                            y0, y1 = max(0, y0 - 10), min(gh, y1 + 10)
                                            xs = [x for x in range(0, gw, max(1, gw // 320)) if any(pix[x, yy] < 242 for yy in range(y0, y1, max(1, (y1 - y0) // 120)))]
                                            x0, x1 = max(0, (min(xs) - 10) if xs else 0), min(gw, (max(xs) + 10) if xs else gw)
                                            cw, ch = x1 - x0, y1 - y0
                                            if cw >= 120 and ch >= 100 and 0.45 <= (cw / float(ch)) <= 3.2:
                                                media_dir.mkdir(parents=True, exist_ok=True)
                                                dst = media_dir / f"{p.stem}_p{pg_i}_vecfig.png"
                                                im.crop((x0, y0, x1, y1)).save(dst)
                                                pdf_imgs.append({"file": str(dst.resolve()), "name": dst.name, "dimensions": [cw, ch], "extraction_mode": "vector_page_crop"})
                                except Exception:
                                    pass
                        extracted, engine = True, "pymupdf"
                    doc.close()
                except Exception as exc:
                    warnings.append(f"pymupdf failed on {rel}: {exc}")
            if not extracted and engine != "encrypted":
                for mod in ("pypdf", "PyPDF2"):
                    if importlib.util.find_spec(mod) is not None:
                        try:
                            m = __import__(mod)
                            reader = m.PdfReader(str(p))
                            for pg_i, pg in enumerate(reader.pages, 1):
                                ptxt = (pg.extract_text() or "").strip()
                                full_parts.append(f"--- Page {pg_i} ---\n{ptxt}")
                                if ptxt:
                                    blocks.append({"anchor": f"S{len(blocks)+1:03d}", "file": rel, "page": pg_i, "text": ptxt[:12000]})
                            extracted, engine = True, mod
                            break
                        except Exception:
                            pass
            if not extracted and engine != "encrypted":
                pdftotext = shutil.which("pdftotext")
                if pdftotext:
                    proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, timeout=60, check=False)
                    if proc.returncode == 0 and proc.stdout.strip():
                        full_parts.append(proc.stdout)
                        blocks.append({"anchor": f"S{len(blocks)+1:03d}", "file": rel, "text": proc.stdout[:30000]})
                        extracted, engine = True, "pdftotext"
            _save_src(rel, "\n\n".join(full_parts), ".pdf", {"pdf_engine": engine})
            if not extracted and engine != "encrypted":
                warnings.append(f"PDF {rel} could not be parsed (no fitz/pypdf/pdftotext available).")
    return blocks, source_records, pdf_imgs, warnings


def _build_fig_table_registry(text: str) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    reg: Dict[str, Dict[str, Any]] = {}

    def _upsert(raw_id: str, kind: str, cap: str, is_cap: bool) -> None:
        nid = _norm_ref(raw_id)
        is_sch = bool(SCHEMATIC_RE.search(cap) or "scheme" in raw_id.lower())
        cur = reg.get(nid)
        if cur is None:
            reg[nid] = {
                "canonical_id": raw_id.strip(),
                "norm_id": nid,
                "kind": kind,
                "is_schematic_not_data": is_sch,
                "is_caption_source": is_cap,
                "caption_preview": cap.strip()[:180],
            }
        else:
            cur["is_schematic_not_data"] = bool(cur["is_schematic_not_data"] or is_sch)
            if is_cap and not cur["is_caption_source"]:
                cur["canonical_id"] = raw_id.strip()
                cur["is_caption_source"] = True
                cur["caption_preview"] = cap.strip()[:180]

    for rx, kind in ((FIG_CAP_RE, "figure"), (TAB_CAP_RE, "table"), (FIG_ZH_CAP_RE, "figure"), (TAB_ZH_CAP_RE, "table")):
        for m in rx.finditer(text):
            _upsert(m.group(1), kind, m.group(3), True)
    for rx, kind in ((FIG_INL_RE, "figure"), (TAB_INL_RE, "table"), (FIG_ZH_INL_RE, "figure"), (TAB_ZH_INL_RE, "table")):
        for m in rx.finditer(text):
            _upsert(m.group(1), kind, m.group(2), False)

    items = list(reg.values())
    figs = sorted({it["canonical_id"] for it in items if it["kind"] == "figure"})
    tabs = sorted({it["canonical_id"] for it in items if it["kind"] == "table"})
    return items, figs, tabs


def _disambiguate_decks(
    pptx_files: List[Dict[str, Any]],
    case_data: Dict[str, Any],
    task_md: str,
    tmpl_arg: Optional[str] = None,
    start_arg: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    if not pptx_files:
        return None, None
    by_name = {d["file"].lower(): d for d in pptx_files}
    by_path = {str(Path(d["path"]).resolve()).lower(): d for d in pptx_files}

    def _match(hint: Any) -> Optional[Dict[str, Any]]:
        if not hint:
            return None
        hs = str(hint).strip().lower()
        if hs in by_path:
            return by_path[hs]
        bn = Path(hs).name
        if bn in by_name:
            return by_name[bn]
        return next((d for d in pptx_files if bn and bn in d["file"].lower()), None)

    tmpl = _match(tmpl_arg)
    start = _match(start_arg)
    if tmpl is None:
        for k in ("template", "template_file", "template_path", "master_template"):
            tmpl = _match(case_data.get(k))
            if tmpl is not None:
                break
    if start is None:
        for k in ("starting_deck", "source_deck", "draft_deck", "input_deck", "existing_deck", "slides_file"):
            cand = _match(case_data.get(k))
            if cand is not None and cand is not tmpl:
                start = cand
                break
    if tmpl is None:
        tmpl = next((d for d in pptx_files if any(k in d["file"].lower() for k in ("template", "master", "theme", "模板", "母版"))), None)
    if start is None:
        start = next((d for d in pptx_files if d is not tmpl and d["slides"] and any(k in d["file"].lower() for k in ("start", "draft", "existing", "orig", "input", "deck", "raw", "原稿", "初稿"))), None)
    if start is None and len(pptx_files) == 1 and pptx_files[0] is not tmpl and pptx_files[0]["slides"]:
        start = pptx_files[0]
    if tmpl is None and len(pptx_files) >= 2:
        tmpl = next((d for d in pptx_files if d is not start), None)
    elif tmpl is None and start is None:
        tmpl = pptx_files[0]
    return tmpl, start


def inspect_case(
    input_dir: Path,
    out_dir: Path,
    template_arg: Optional[str] = None,
    starting_deck_arg: Optional[str] = None,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"

    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""
    res_yaml = _find_resources_yaml(input_dir)
    resources = _sanitize_resources(res_yaml.read_text(encoding="utf-8", errors="replace")) if res_yaml else {}

    blocks, source_records, pdf_imgs, warnings = _read_sources(input_dir, out_dir)
    media_dir = out_dir / "extracted_media"
    pptx_files = [_inspect_pptx_file(p, media_out_dir=media_dir) for p in sorted(input_dir.rglob("*.pptx"))]
    template_deck, starting_deck = _disambiguate_decks(pptx_files, case_data, task_md, template_arg, starting_deck_arg)

    deck_texts = []
    if starting_deck:
        for sl in starting_deck["slides"]:
            deck_texts.extend(sl["texts"])
            for tbl in sl.get("tables") or []:
                deck_texts.append(" ".join(tbl.get("headers") or []))
                for r in tbl.get("rows") or []:
                    deck_texts.append(" ".join(r))
    all_text = "\n\n".join([b["text"] for b in blocks] + deck_texts + [task_md])
    fig_table_items, registered_figs, registered_tabs = _build_fig_table_registry(all_text)

    available_images: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            dims = _img_dims(p.read_bytes())
            available_images.append({"file": str(p.resolve()), "rel_path": str(p.relative_to(input_dir)), "dimensions": list(dims) if dims else None})
    for pd in pptx_files:
        available_images.extend(pd.get("extracted_media") or [])
    available_images.extend(pdf_imgs)

    constraints = _extract_task_constraints(case_data, task_md)
    slide_limit = constraints["slide_count_rule"]["max_slides"] or constraints["slide_count_rule"]["exact_slides"] or case_data.get("slide_count")
    ref_fonts = (starting_deck or template_deck or {}).get("theme_fonts") or {}
    font_avail = _check_font_availability(ref_fonts)

    registry = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "audience": constraints["target_audience"] or "academic peer/advisor",
        "slide_limit": int(slide_limit) if isinstance(slide_limit, int) else None,
        "constraints": constraints,
        "output_contract": case_data.get("output_contract") or {},
        "contract_keys": _extract_contract_keys(case_data),
        "figures_and_tables": fig_table_items,
        "registered_figures": registered_figs,
        "registered_tables": registered_tabs,
        "available_images": available_images,
        "template_deck": template_deck,
        "starting_deck": starting_deck,
        "font_availability": font_avail,
        "source_records": source_records,
        "source_blocks": blocks,
        "resources": resources,
        "warnings": warnings,
        "task_md_excerpt": task_md[:3000],
    }
    (out_dir / "source_registry.json").write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Presentation Case Digest (`{registry['case_id']}`)",
        f"- Audience: `{registry['audience']}` | Slide Rule: `{constraints['slide_count_rule']}` | Duration: `{constraints['duration_minutes']}` min",
        f"- Template: `{template_deck['file'] if template_deck else 'None'}` (layouts={len(template_deck['layouts']) if template_deck else 0}, fonts={template_deck['theme_fonts'] if template_deck else {}})",
        f"- Starting Deck: `{starting_deck['file'] if starting_deck else 'None'}` (slides={len(starting_deck['slides']) if starting_deck else 0}, issues={starting_deck['baseline_issues'] if starting_deck else []})",
        f"- Missing Local Theme Fonts: `{font_avail.get('missing', [])}`",
        f"- Contract Keys: `{registry['contract_keys']}` | Required Outputs: `{constraints['required_output_files']}`",
        "\n## Registered Figures & Tables",
    ]
    for ft in fig_table_items[:20]:
        sch = " [SCHEMATIC - NOT DATA]" if ft["is_schematic_not_data"] else ""
        lines.append(f"- `{ft['canonical_id']}` ({ft['kind']}{sch}): {ft['caption_preview'][:100]}")
    lines.append("\n## Full Extracted Sources (`extracted_sources/`)")
    for sr in source_records[:12]:
        lines.append(f"- `{sr['file']}` ({sr['kind']}, {sr['char_count']} chars) -> `{sr['extracted_text_file']}`")
    lines.append("\n## Available Images")
    for im in available_images[:12]:
        lines.append(f"- `{Path(im['file']).name}` (dims={im.get('dimensions')}) -> `{im['file']}`")
    if warnings:
        lines.append("\n## Warnings")
        lines.extend(f"- {w}" for w in warnings[:6])
    lines += [
        "\n## Step 3 Command",
        "```bash",
        "python3 /skills/weekly-skill/scripts/edit_and_verify_deck.py \\",
        "  --registry /app/work/ppt/source_registry.json \\",
        "  --plan /app/work/ppt/slide_plan.json \\",
        "  --out-pptx /app/output/presentation.pptx \\",
        "  --diff-out /app/output/slide_diff.json \\",
        "  --result /app/output/result.json \\",
        "  --backup-out /app/work/ppt/rollback_source_snapshot.pptx \\",
        "  --md-report-out /app/output/edit_and_render_report.md \\",
        "  --sync-result",
        "```",
    ]
    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 4450:
        digest = digest[:4300] + "\n...(see source_registry.json)\n"
    (out_dir / "case_digest.md").write_text(digest, encoding="utf-8")
    return registry


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect presentation generation/editing Harbor case (v3).")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/ppt")
    parser.add_argument("--template", default=None)
    parser.add_argument("--starting-deck", default=None)
    args = parser.parse_args()
    reg = inspect_case(Path(args.input_dir), Path(args.out_dir), args.template, args.starting_deck)
    print(f"Inspected ppt v3 case_id={reg['case_id']!r} figs={len(reg['registered_figures'])} tabs={len(reg['registered_tables'])} imgs={len(reg['available_images'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
