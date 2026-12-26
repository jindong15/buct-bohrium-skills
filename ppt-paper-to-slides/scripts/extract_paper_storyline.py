#!/usr/bin/env python3
"""
extract_paper_storyline.py (v3) — Comprehensive paper, figure/table registry,
extracted-source, constraint, and .pptx template analyzer for ppt-paper-to-slides
(ppt-c7b80f0d).

Pure Python 3.8+ stdlib (+ optional pymupdf/fitz, pypdf/PyPDF2, pdftotext, fc-list).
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


NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
NS_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
NS_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Match Figure / Fig. / Scheme / Chart / Table / 图 / 表 (including S1, 1a, 2B)
FIG_ID_PAT = r"(?:Fig(?:ure)?\.?|Scheme|Chart)\s*S?\d+[A-Za-z]?"
TAB_ID_PAT = r"Table\s*S?\d+[A-Za-z]?"
FIG_ZH_PAT = r"图\s*S?\d+[A-Za-z]?"
TAB_ZH_PAT = r"表\s*S?\d+[A-Za-z]?"

FIG_CAPTION_RE = re.compile(rf"(?:^|[\n\r]|(?<=[.!?。；;]\s))\s*({FIG_ID_PAT})\s*([:：.\-—–])\s*([^\n\r]{{1,220}})", re.IGNORECASE)
TAB_CAPTION_RE = re.compile(rf"(?:^|[\n\r]|(?<=[.!?。；;]\s))\s*({TAB_ID_PAT})\s*([:：.\-—–])\s*([^\n\r]{{1,220}})", re.IGNORECASE)
FIG_ZH_CAP_RE = re.compile(rf"(?:^|[\n\r]|(?<=[.!?。；;]\s))\s*({FIG_ZH_PAT})\s*([:：.\-—–\s])\s*([^\n\r]{{1,160}})")
TAB_ZH_CAP_RE = re.compile(rf"(?:^|[\n\r]|(?<=[.!?。；;]\s))\s*({TAB_ZH_PAT})\s*([:：.\-—–\s])\s*([^\n\r]{{1,160}})")

FIG_INLINE_RE = re.compile(rf"\b({FIG_ID_PAT})\b[:.\s]*([^\n\r]{{0,160}})", re.IGNORECASE)
TAB_INLINE_RE = re.compile(rf"\b({TAB_ID_PAT})\b[:.\s]*([^\n\r]{{0,160}})", re.IGNORECASE)
FIG_ZH_INLINE_RE = re.compile(rf"({FIG_ZH_PAT})\s*[:：.\s]*([^\n\r]{{0,120}})")
TAB_ZH_INLINE_RE = re.compile(rf"({TAB_ZH_PAT})\s*[:：.\s]*([^\n\r]{{0,120}})")

SCHEMATIC_RE = re.compile(
    r"\b(?:schematic|illustration|overview|pipeline|architecture|workflow|concept(?:ual)?|framework|mechanism diagram)\b"
    r"|(?:示意图|流程图|架构图|机理图|框架图|路线图|概念图)",
    re.IGNORECASE,
)

METRIC_RE = re.compile(
    r"(?:(?:p|q)\s*[<=>≤≥]\s*0?\.\d+(?:e[-+]?\d+)?)"
    r"|(?:[rR]\s*[²2]\s*=\s*0?\.\d+)"
    r"|(?:±\s*\d+(?:\.\d+)?)"
    r"|(?:[-+]?\d+(?:\.\d+)?\s*(?:%|‰|eV|meV|nm|µm|μm|mm|cm|mL|µL|μL|mg|kg|g/L|mol/L|mM|µM|μM|nM|M|K|°C|℃|min|h|hr|hrs|s|ms|Hz|kHz|MHz|GPa|MPa|kPa|Pa|mA|A/g|mAh/g|F/g|W|mW|kJ/mol|kcal/mol|fold|x|×))",
    re.IGNORECASE,
)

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


def _norm_ref_id(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw.strip()).lower()
    s = s.replace("figure ", "fig ").replace("fig.", "fig").replace("scheme ", "scheme ")
    return re.sub(r"\s+", "", s)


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

    duration_minutes = case_data.get("duration_minutes") or case_data.get("talk_duration_minutes") or case_data.get("time_limit")
    if isinstance(duration_minutes, str):
        m_d = re.search(r"(\d{1,3})", duration_minutes)
        duration_minutes = int(m_d.group(1)) if m_d else None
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
        "target_audience": str(target_audience),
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
        "path": str(pptx_path.resolve()),
        "slide_size": {"width_emu": 12192000, "height_emu": 6858000, "aspect_ratio": "16:9"},
        "safe_zone": {},
        "slide_count": 0,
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
                csld = lr.find(f"{NS_P}cSld")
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
                        entry = {"file": dst.name, "path": str(dst.resolve()), "archive_path": mf, "dimensions": list(dims) if dims else None}
                        prof["extracted_media"].append(entry)
                        media_by_target[mf] = entry

            slide_files = sorted(
                (n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)),
                key=lambda s: int(re.findall(r"\d+", s)[-1]),
            )
            prof["slide_count"] = len(slide_files)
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
                    for rpr in sp.iter(f"{NS_A}rPr"):
                        if "sz" in rpr.attrib and int(rpr.attrib["sz"]) < 1200:
                            prof["baseline_issues"].append(f"Slide {sno}: crushed font {int(rpr.attrib['sz'])/100:.1f} pt (<12 pt)")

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

                notes_txt = ""
                nf = notes_target or f"ppt/notesSlides/notesSlide{sno}.xml"
                if nf in names:
                    nr = ET.fromstring(zf.read(nf))
                    notes_txt = " ".join((t.text or "").strip() for t in nr.iter(f"{NS_A}t") if (t.text or "").strip())

                prof["slides"].append(
                    {
                        "slide_no": sno,
                        "layout_name": slide_layout_name,
                        "title": texts[0] if texts else "",
                        "texts": texts,
                        "tables": tables,
                        "notes": notes_txt,
                    }
                )
            prof["baseline_issues"] = sorted(set(prof["baseline_issues"]))
    except Exception as exc:
        prof["error"] = str(exc)
    return prof


def _disambiguate_decks(
    parsed_decks: List[Dict[str, Any]],
    case_data: Dict[str, Any],
    task_md: str,
    tmpl_arg: Optional[str],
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
    starting_deck: Optional[Dict[str, Any]] = None

    if chosen_tmpl is None:
        for k in ("template", "template_file", "template_path", "master_template"):
            chosen_tmpl = _match_hint(case_data.get(k))
            if chosen_tmpl is not None:
                break
    for k in ("starting_deck", "source_deck", "draft_deck", "input_deck", "slides_file"):
        cand = _match_hint(case_data.get(k))
        if cand is not None and cand is not chosen_tmpl:
            starting_deck = cand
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

    if chosen_tmpl is None:
        if len(parsed_decks) == 1:
            chosen_tmpl = parsed_decks[0]
        else:
            chosen_tmpl = max(
                parsed_decks,
                key=lambda d: (len(d["layouts"]) * 10 - sum(len(s["texts"]) for s in d["slides"])),
            )
    if starting_deck is None and len(parsed_decks) >= 2:
        others = [d for d in parsed_decks if d is not chosen_tmpl]
        starting_deck = max(others, key=lambda d: (len(d["slides"]), sum(len(s["texts"]) for s in d["slides"])))

    return chosen_tmpl, starting_deck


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
        return "\n\n".join(blocks)
    except Exception:
        return ""


def _autocrop_vector_figure_region(page_png: Path, out_crop: Path) -> Optional[Dict[str, Any]]:
    """Detect the largest non-white visual band on a rendered PDF page (vector plot fallback)."""
    try:
        from PIL import Image  # type: ignore

        im = Image.open(page_png).convert("RGB")
        gray = im.convert("L")
        w, h = im.size
        if w < 100 or h < 100:
            return None
        # Compute per-row ink ratio (pixels darker than 242)
        pix = gray.load()
        step_x = max(1, w // 240)
        row_ink = []
        for y in range(h):
            dark = 0
            total = 0
            for x in range(0, w, step_x):
                total += 1
                if pix[x, y] < 242:
                    dark += 1
            row_ink.append(dark / max(1, total))
        # Find tallest contiguous active vertical band (height >= 12% of page)
        bands: List[Tuple[int, int]] = []
        in_band = False
        start_y = 0
        for y, r in enumerate(row_ink):
            active = r > 0.015
            if active and not in_band:
                in_band, start_y = True, y
            elif not active and in_band:
                if (y - start_y) >= int(h * 0.12):
                    bands.append((start_y, y))
                in_band = False
        if in_band and (h - start_y) >= int(h * 0.12):
            bands.append((start_y, h))
        if not bands:
            return None
        y0, y1 = max(bands, key=lambda b: b[1] - b[0])
        pad = 12
        y0, y1 = max(0, y0 - pad), min(h, y1 + pad)
        # Tight horizontal crop within chosen band
        xs = [x for x in range(0, w, max(1, w // 320)) if any(pix[x, yy] < 242 for yy in range(y0, y1, max(1, (y1 - y0) // 120)))]
        x0 = max(0, (min(xs) - pad) if xs else 0)
        x1 = min(w, (max(xs) + pad) if xs else w)
        if (x1 - x0) < 120 or (y1 - y0) < 100:
            return None
        cropped = im.crop((x0, y0, x1, y1))
        out_crop.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(out_crop)
        return {"file": out_crop.name, "path": str(out_crop.resolve()), "dimensions": [cropped.width, cropped.height]}
    except Exception:
        return None


def _extract_pdf_pages(
    pdf_path: Path, rel: str, fig_out_dir: Path, warnings: List[str]
) -> Tuple[List[Tuple[int, str]], List[Dict[str, Any]], str]:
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
                return [], [], "encrypted"
            seen_xrefs: Set[int] = set()
            for pno in range(len(doc)):
                pg = doc[pno]
                txt = pg.get_text("text").strip()
                if len(txt) < 25:
                    warnings.append(f"PDF p.{pno + 1} ({rel}) has low text density; likely scanned or image-only.")
                pages.append((pno + 1, txt))
                page_imgs_before = len(extracted_imgs)
                for img_idx, im in enumerate(pg.get_images(full=True), 1):
                    try:
                        xref = im[0]
                        if xref in seen_xrefs:
                            continue
                        seen_xrefs.add(xref)
                        base = doc.extract_image(xref)
                        w, h = int(base.get("width", 0)), int(base.get("height", 0))
                        ext = str(base.get("ext", "png")).lower()
                        raw = base.get("image")
                        if raw and w >= 120 and h >= 120 and ext in {"png", "jpg", "jpeg"}:
                            fig_out_dir.mkdir(parents=True, exist_ok=True)
                            out_img = fig_out_dir / f"{pdf_path.stem}_p{pno+1}_x{xref}.{ext}"
                            out_img.write_bytes(raw)
                            extracted_imgs.append(
                                {
                                    "file": out_img.name,
                                    "path": str(out_img.resolve()),
                                    "source_pdf": rel,
                                    "page": pno + 1,
                                    "dimensions": [w, h],
                                    "extraction_mode": "embedded_bitmap",
                                }
                            )
                    except Exception:
                        pass
                # v4: Vector-plot fallback — render page & crop high-ink region when page cites a Figure but has no bitmap xref
                if len(extracted_imgs) == page_imgs_before and (FIG_CAPTION_RE.search(txt) or FIG_ZH_CAP_RE.search(txt)):
                    try:
                        renders_dir = fig_out_dir.parent / "pdf_page_renders"
                        renders_dir.mkdir(parents=True, exist_ok=True)
                        pix = pg.get_pixmap(dpi=180)
                        full_png = renders_dir / f"{pdf_path.stem}_p{pno+1}.png"
                        pix.save(str(full_png))
                        crop_meta = _autocrop_vector_figure_region(full_png, fig_out_dir / f"{pdf_path.stem}_p{pno+1}_vecfig.png")
                        if crop_meta is not None:
                            extracted_imgs.append(
                                {
                                    "file": crop_meta["file"],
                                    "path": crop_meta["path"],
                                    "source_pdf": rel,
                                    "page": pno + 1,
                                    "dimensions": crop_meta["dimensions"],
                                    "extraction_mode": "vector_page_crop",
                                    "full_page_render": str(full_png.resolve()),
                                }
                            )
                    except Exception:
                        pass
            doc.close()
            return pages, extracted_imgs, "pymupdf"
        except Exception as exc:
            warnings.append(f"pymupdf failed on {rel}: {exc}")

    for mod in ("pypdf", "PyPDF2"):
        if importlib.util.find_spec(mod) is not None:
            try:
                m = __import__(mod)
                reader = m.PdfReader(str(pdf_path))
                if getattr(reader, "is_encrypted", False):
                    warnings.append(f"Encrypted PDF cannot be extracted: {rel}")
                    return [], [], "encrypted"
                for pno, pg in enumerate(reader.pages, 1):
                    txt = (pg.extract_text() or "").strip()
                    if len(txt) < 25:
                        warnings.append(f"PDF p.{pno} ({rel}) has low text density; likely scanned.")
                    pages.append((pno, txt))
                return pages, [], mod
            except Exception as exc:
                warnings.append(f"{mod} failed on {rel}: {exc}")

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=60, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                for pno, chunk in enumerate(proc.stdout.split("\x0c"), 1):
                    if chunk.strip():
                        pages.append((pno, chunk.strip()))
                return pages, [], "pdftotext"
        except Exception as exc:
            warnings.append(f"pdftotext failed on {rel}: {exc}")

    warnings.append(f"No PDF backend (pymupdf/pypdf/pdftotext) available for {rel}.")
    return [], [], "unavailable"


def _classify_storyline_bucket(section: str, text: str) -> str:
    s = f"{section} {text[:120]}".lower()
    if any(k in s for k in ("abstract", "title", "摘要", "标题")):
        return "title_abstract"
    if any(k in s for k in ("limitation", "discussion", "caveat", "threat", "scope", "讨论", "局限", "限制", "不足")):
        return "discussion_limitations"
    if any(k in s for k in ("conclusion", "future", "takeaway", "summary", "结论", "总结", "展望")):
        return "conclusion"
    if any(k in s for k in ("method", "experiment", "setup", "dataset", "material", "implementation", "approach", "protocol", "方法", "实验", "数据", "制备", "流程")):
        return "method"
    if any(k in s for k in ("result", "finding", "evaluation", "ablation", "performance", "comparison", "结果", "实验结果", "消融", "性能", "对比")):
        return "results"
    if any(k in s for k in ("intro", "background", "motivation", "gap", "problem", "related", "引言", "背景", "动机", "问题")):
        return "problem_gap"
    return "results" if METRIC_RE.search(text) else "problem_gap"


def _extract_metrics(text: str, limit: int = 8) -> List[str]:
    seen: List[str] = []
    for m in METRIC_RE.finditer(text):
        val = re.sub(r"\s+", " ", m.group(0).strip())
        if val and val not in seen:
            seen.append(val)
        if len(seen) >= limit:
            break
    return seen


def _read_all_sources(
    input_dir: Path, case_data: Dict[str, Any], out_dir: Path
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    blocks: List[Dict[str, Any]] = []
    source_records: List[Dict[str, Any]] = []
    image_assets: List[Dict[str, Any]] = []
    warnings: List[str] = []

    sources_dir = out_dir / "extracted_sources"
    media_dir = out_dir / "extracted_media"
    sources_dir.mkdir(parents=True, exist_ok=True)

    files = sorted(p for p in input_dir.rglob("*") if p.is_file())

    def add_blk(sec: str, txt: str, fname: str, page: Optional[int] = None) -> None:
        c = txt.strip()
        if c:
            blocks.append(
                {
                    "anchor": f"B{len(blocks) + 1:03d}",
                    "section": sec,
                    "file": fname,
                    "page": page,
                    "text": c,
                    "metrics_detected": _extract_metrics(c),
                }
            )

    def save_full_text(rel: str, full_text: str) -> str:
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", rel)
        ext_path = sources_dir / f"{safe_stem}.txt"
        ext_path.write_text(full_text, encoding="utf-8")
        return str(ext_path.resolve())

    for k in ("paper_text", "manuscript", "content", "abstract"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            add_blk(k.title(), v, "case.json")

    for p in files:
        low = p.name.lower()
        sfx = p.suffix.lower()
        rel = str(p.relative_to(input_dir))
        if low in ("case.json", "input.json", "task.md") or sfx == ".pptx":
            continue
        if sfx in (".png", ".jpg", ".jpeg"):
            try:
                dims = _img_dims(p.read_bytes())
            except Exception:
                dims = None
            image_assets.append({"file": rel, "path": str(p.resolve()), "dimensions": list(dims) if dims else None})
            continue
        if sfx in (".md", ".txt", ".tex", ".csv", ".tsv"):
            raw_txt = p.read_text(encoding="utf-8", errors="replace")
            ext_path = save_full_text(rel, raw_txt)
            source_records.append({"file": rel, "kind": sfx, "char_count": len(raw_txt), "extracted_text_file": ext_path})
            sec = "Document"
            for blk in re.split(r"\r?\n\s*\r?\n", raw_txt):
                c = blk.strip()
                if not c:
                    continue
                if c.startswith("#"):
                    sec = c.splitlines()[0].lstrip("#").strip()[:80]
                    if "\n" not in c:
                        continue
                add_blk(sec, c, rel)
        elif sfx == ".docx":
            raw_txt = _read_docx_text(p)
            ext_path = save_full_text(rel, raw_txt)
            source_records.append({"file": rel, "kind": ".docx", "char_count": len(raw_txt), "extracted_text_file": ext_path})
            if not raw_txt.strip():
                warnings.append(f"DOCX {rel} yielded empty text.")
            for blk in re.split(r"\r?\n\s*\r?\n", raw_txt):
                add_blk("DOCX", blk, rel)
        elif sfx == ".json":
            raw_txt = p.read_text(encoding="utf-8", errors="replace")
            try:
                obj = json.loads(raw_txt)
            except Exception:
                continue
            ext_path = save_full_text(rel, raw_txt)
            source_records.append({"file": rel, "kind": ".json", "char_count": len(raw_txt), "extracted_text_file": ext_path})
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
            pages, pdf_imgs, engine = _extract_pdf_pages(p, rel, media_dir, warnings)
            full_pdf_txt = "\n\n".join(f"--- Page {pno} ---\n{txt}" for pno, txt in pages)
            ext_path = save_full_text(rel, full_pdf_txt)
            source_records.append(
                {
                    "file": rel,
                    "kind": ".pdf",
                    "pdf_engine": engine,
                    "page_count": len(pages),
                    "char_count": len(full_pdf_txt),
                    "extracted_text_file": ext_path,
                }
            )
            image_assets.extend(pdf_imgs)
            for pno, txt in pages:
                for blk in re.split(r"\n\s*\n", txt):
                    add_blk(f"Page {pno}", re.sub(r"\s+", " ", blk), rel, page=pno)

    return blocks, source_records, image_assets, warnings


def _build_figure_table_registry(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    registry: Dict[str, Dict[str, Any]] = {}

    def _upsert(raw_id: str, kind: str, cap: str, block: Dict[str, Any], is_caption: bool) -> None:
        norm_id = _norm_ref_id(raw_id)
        is_sch = bool(SCHEMATIC_RE.search(cap) or "scheme" in raw_id.lower())
        existing = registry.get(norm_id)
        if existing is None:
            registry[norm_id] = {
                "canonical_id": raw_id.strip(),
                "norm_id": norm_id,
                "kind": kind,
                "is_schematic_not_data": is_sch,
                "is_caption_source": is_caption,
                "anchor": block["anchor"],
                "section": block["section"],
                "page": block.get("page"),
                "caption_preview": cap.strip()[:180],
            }
        else:
            # OR-merge schematic flag across all sightings
            existing["is_schematic_not_data"] = bool(existing["is_schematic_not_data"] or is_sch)
            # Prioritize explicit caption over passing inline mention
            if is_caption and not existing.get("is_caption_source"):
                existing["canonical_id"] = raw_id.strip()
                existing["is_caption_source"] = True
                existing["anchor"] = block["anchor"]
                existing["section"] = block["section"]
                existing["page"] = block.get("page")
                existing["caption_preview"] = cap.strip()[:180]
            elif is_caption == existing.get("is_caption_source") and len(cap.strip()) > len(existing.get("caption_preview", "")):
                if len(existing.get("caption_preview", "")) < 20:
                    existing["caption_preview"] = cap.strip()[:180]

    for b in blocks:
        txt = b["text"]
        for rx, kind in ((FIG_CAPTION_RE, "figure"), (TAB_CAPTION_RE, "table"), (FIG_ZH_CAP_RE, "figure"), (TAB_ZH_CAP_RE, "table")):
            for m in rx.finditer(txt):
                _upsert(m.group(1), kind, m.group(3), b, is_caption=True)
        for rx, kind in ((FIG_INLINE_RE, "figure"), (TAB_INLINE_RE, "table"), (FIG_ZH_INLINE_RE, "figure"), (TAB_ZH_INLINE_RE, "table")):
            for m in rx.finditer(txt):
                _upsert(m.group(1), kind, m.group(2), b, is_caption=False)

    return list(registry.values())


def extract_storyline(input_dir: Path, out_dir: Path, template_arg: Optional[str] = None) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = next((p for p in sorted(input_dir.rglob("*")) if p.is_file() and p.name.lower() in ("case.json", "input.json")), None)
    task_path = next((p for p in sorted(input_dir.rglob("*")) if p.is_file() and p.name.lower() == "task.md"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path else ""

    blocks, source_records, image_assets, warnings = _read_all_sources(input_dir, case_data, out_dir)
    media_dir = out_dir / "extracted_media"
    pptx_files = sorted(p for p in input_dir.rglob("*.pptx") if p.is_file())
    parsed_decks = [_inspect_pptx_ooxml(pp, media_out_dir=media_dir) for pp in pptx_files]
    chosen_tmpl, starting_deck = _disambiguate_decks(parsed_decks, case_data, task_md, template_arg)

    if chosen_tmpl and chosen_tmpl.get("extracted_media"):
        pass  # Keep template logos separate from paper figures
    if starting_deck and starting_deck.get("extracted_media"):
        for m in starting_deck["extracted_media"]:
            image_assets.append(m)

    fig_table_list = _build_figure_table_registry(blocks)

    storyline_buckets: Dict[str, List[str]] = {
        "title_abstract": [],
        "problem_gap": [],
        "method": [],
        "results": [],
        "discussion_limitations": [],
        "conclusion": [],
    }
    for b in blocks:
        bucket = _classify_storyline_bucket(b["section"], b["text"])
        storyline_buckets[bucket].append(b["anchor"])

    constraints = _extract_task_constraints(case_data, task_md)
    font_avail = _check_font_availability((chosen_tmpl or {}).get("theme_fonts") or {})
    templates_ordered = [chosen_tmpl] + [d for d in parsed_decks if d is not chosen_tmpl] if chosen_tmpl else []

    registry = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "output_contract_keys": _extract_contract_keys(case_data),
        "constraints": constraints,
        "target_audience": constraints["target_audience"] or "academic seminar",
        "target_slide_count": (
            constraints["slide_count_rule"]["exact_slides"]
            or constraints["slide_count_rule"]["max_slides"]
            or case_data.get("slide_count")
            or "unspecified (typical 8-12)"
        ),
        "duration_minutes": constraints["duration_minutes"],
        "source_files": [s["file"] for s in source_records],
        "source_records": source_records,
        "image_assets": image_assets,
        "template": chosen_tmpl,
        "starting_deck": starting_deck,
        "templates": templates_ordered,
        "font_availability": font_avail,
        "resources": _sanitize_resources(input_dir),
        "warnings": warnings,
        "figures_and_tables": fig_table_list,
        "storyline_buckets": storyline_buckets,
        "sections_seen": list(dict.fromkeys(b["section"] for b in blocks)),
        "blocks": blocks,
    }
    (out_dir / "paper_registry.json").write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Paper-to-PPT Storyline & Template Digest (`case_id={registry['case_id']}`)",
        f"- **Audience**: `{registry['target_audience']}` | **Slide Rule**: `{constraints['slide_count_rule']}` | **Duration**: `{constraints['duration_minutes']}` min",
        f"- **Required `output_contract` fields**: `{registry['output_contract_keys']}` | **Required outputs**: `{constraints['required_output_files']}`",
    ]
    if chosen_tmpl:
        lines.append(
            f"- **Template**: `{chosen_tmpl['file']}` | Size: `{chosen_tmpl['slide_size']['aspect_ratio']}` | "
            f"BG: `{chosen_tmpl['master_background']}` | Fonts: `{chosen_tmpl['theme_fonts']}` | Missing local: `{font_avail.get('missing', [])}`"
        )
        for lay in chosen_tmpl["layouts"][:10]:
            phs = ", ".join(f"{p['type']}(idx={p['idx']})" for p in lay["placeholders"])
            lines.append(f"  - Layout `index={lay['index']}` name=`{lay['name']}` role=`{lay['role']}` [{phs}]")
    else:
        lines.append("- **Template**: None (clean 16:9 editable deck via python-pptx)")

    lines.append("\n## Full Extracted Sources (read before authoring `slide_plan.json`)")
    for sr in source_records[:12]:
        lines.append(f"- `{sr['file']}` ({sr['kind']}, {sr['char_count']} chars) -> `{sr['extracted_text_file']}`")

    lines.append("\n## Available Image Assets")
    for im in image_assets[:12]:
        lines.append(f"- `{im['file']}` (dims={im.get('dimensions')}) -> `{im['path']}`")
    if not image_assets:
        lines.append("- (None)")

    lines.append("\n## Registered Figures & Tables (ONLY Cite Verified IDs!)")
    for ft in fig_table_list[:20]:
        sch = " [SCHEMATIC - NOT DATA]" if ft["is_schematic_not_data"] else ""
        src_tag = "cap" if ft.get("is_caption_source") else "ref"
        lines.append(f"- `{ft['canonical_id']}` ({ft['kind']}/{src_tag}{sch}) @ `{ft['anchor']}`: {ft['caption_preview'][:100]}")
    if not fig_table_list:
        lines.append("- None explicitly detected; cite section/block anchors (`B001..`).")

    lines.append("\n## Storyline Buckets")
    for bk, ans in storyline_buckets.items():
        if ans:
            lines.append(f"- `{bk}`: `{ans[:10]}`")

    if warnings:
        lines.append("\n## Warnings")
        for w in warnings[:8]:
            lines.append(f"- {w}")

    lines += [
        "\n## Step 3 Command",
        "```bash",
        "python3 /skills/weekly-skill/scripts/build_and_verify_deck.py \\",
        "  --registry /app/work/ppt/paper_registry.json \\",
        "  --plan /app/work/ppt/slide_plan.json \\",
        "  --out-pptx /app/output/presentation.pptx \\",
        "  --result /app/output/result.json \\",
        "  --out-report /app/work/ppt/verify_report.json \\",
        "  --md-report-out /app/output/evidence_and_render_report.md \\",
        "  --sync-result",
        "```",
    ]

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 4450:
        digest = digest[:4300] + "\n...(truncated; see `paper_registry.json`)\n"
    (out_dir / "storyline_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": registry["case_id"],
        "block_count": len(blocks),
        "source_count": len(source_records),
        "registered_figures_tables": len(fig_table_list),
        "image_assets": len(image_assets),
        "templates_found": len(parsed_decks),
        "chosen_template": chosen_tmpl["file"] if chosen_tmpl else None,
        "constraints": constraints,
        "digest_path": str(out_dir / "storyline_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract storyline, Fig/Table registry, full sources, images & template spec (v3).")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--template", default=None, help="Optional explicit path or filename of .pptx template")
    args = parser.parse_args()
    print(json.dumps(extract_storyline(Path(args.input_dir), Path(args.out_dir), args.template), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
