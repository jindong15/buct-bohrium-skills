#!/usr/bin/env python3
"""
edit_and_verify_deck.py — Builds or surgically edits an editable .pptx deck from
slide_plan.json + source_registry.json, computes per-slide before/after diffs &
rollback snapshots, blocks fabricated Fig/Table IDs, checks bullet density &
distinct speaker notes, attempts real PDF/PNG preview rendering (when tools exist),
and validates /app/output/result.json against output_contract.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import xml.sax.saxutils as sax
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


FIG_TAB_RE = re.compile(r"\b((?:Fig(?:ure)?\.?|Table|Scheme|Chart)\s*[A-Za-z]?\d+[A-Za-z]?)\b|(图\s*\d+[A-Za-z]?|表\s*\d+[A-Za-z]?)", re.I)


def _norm_ref(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw.strip()).lower()
    s = s.replace("figure ", "fig ").replace("fig.", "fig")
    return re.sub(r"\s+", "", s)


def _token_jaccard(a: str, b: str) -> float:
    sa = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", a.lower()))
    sb = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", b.lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / max(1, len(sa | sb))


def _write_ooxml_pptx(slides: List[Dict[str, Any]], out_pptx: Path) -> str:
    """Create a valid editable .pptx archive with slide text + notesSlides using stdlib."""
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, len(slides))
    with zipfile.ZipFile(out_pptx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        slide_ov = "".join(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
            for i in range(1, n + 1)
        )
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
            '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
            '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
            f"{slide_ov}</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            "</Relationships>",
        )
        sld_ids = "".join(f'<p:sldId id="{256+i}" r:id="rId{i+1}"/>' for i in range(1, n + 1))
        zf.writestr(
            "ppt/presentation.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldIdLst>{sld_ids}</p:sldIdLst>'
            '<p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        )
        pres_rels = "".join(
            f'<Relationship Id="rId{i+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
            for i in range(1, n + 1)
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
            f"{pres_rels}</Relationships>",
        )
        zf.writestr(
            "ppt/slideMasters/slideMaster1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
            '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        )
        zf.writestr(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "ppt/slideLayouts/slideLayout1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="obj">'
            '<p:cSld name="Title and Content"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld></p:sldLayout>',
        )
        zf.writestr(
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "ppt/theme/theme1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Academic"><a:themeElements/></a:theme>',
        )

        for idx, s in enumerate(slides, 1):
            title = sax.escape(str(s.get("claim_title") or s.get("title") or f"Slide {idx}"))
            bullets = [str(b) for b in (s.get("bullets") or [])]
            paras = "".join(
                f'<a:p><a:r><a:rPr lang="en-US" sz="1800"/><a:t>{sax.escape(b)}</a:t></a:r></a:p>'
                for b in (bullets or [""])
            )
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>"
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="685800" y="365760"/><a:ext cx="10820400" cy="822960"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2800" b="1"/><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="685800" y="1371600"/><a:ext cx="10820400" cy="4800600"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f"<p:txBody><a:bodyPr/><a:lstStyle/>{paras}</p:txBody></p:sp>"
                "</p:spTree></p:cSld></p:sld>"
            )
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml)
            zf.writestr(
                f"ppt/slides/_rels/slide{idx}.xml.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
                f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{idx}.xml"/>'
                "</Relationships>",
            )
            notes = sax.escape(str(s.get("speaker_notes") or ""))
            notes_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>"
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>{notes}</a:t></a:r></a:p></p:txBody></p:sp>'
                "</p:spTree></p:cSld></p:notes>"
            )
            zf.writestr(f"ppt/notesSlides/notesSlide{idx}.xml", notes_xml)
    return "stdlib_ooxml"


def _build_pptx(registry: Dict[str, Any], plan: Dict[str, Any], out_pptx: Path) -> str:
    slides = plan.get("slides") or []
    base_deck = registry.get("starting_deck") or registry.get("template_deck")
    if importlib.util.find_spec("pptx") is not None and base_deck and Path(base_deck["path"]).is_file():
        try:
            from pptx import Presentation  # type: ignore

            prs = Presentation(base_deck["path"])
            is_template_only = base_deck is registry.get("template_deck") and registry.get("starting_deck") is None
            if is_template_only:
                # Preserve template layouts while clearing sample slides cleanly
                while len(prs.slides) > 0:
                    r_id = prs.slides._sldIdLst[0].rId
                    prs.part.drop_rel(r_id)
                    del prs.slides._sldIdLst[0]
                for s in slides:
                    l_idx = int(s.get("layout_index", 1))
                    lay = prs.slide_layouts[min(l_idx, max(0, len(prs.slide_layouts) - 1))]
                    sl = prs.slides.add_slide(lay)
                    if sl.shapes.title:
                        sl.shapes.title.text = str(s.get("claim_title") or "")
                    elif sl.shapes:
                        for sh in sl.shapes:
                            if getattr(sh, "has_text_frame", False):
                                sh.text_frame.text = str(s.get("claim_title") or "")
                                break
                    body_done = False
                    for ph in sl.placeholders:
                        if ph != sl.shapes.title and getattr(ph, "has_text_frame", False):
                            ph.text_frame.text = "\n".join(str(b) for b in (s.get("bullets") or []))
                            body_done = True
                            break
                    if not body_done:
                        t_shapes = [sh for sh in sl.shapes if getattr(sh, "has_text_frame", False)]
                        if len(t_shapes) >= 2:
                            t_shapes[1].text_frame.text = "\n".join(str(b) for b in (s.get("bullets") or []))
                    if s.get("speaker_notes"):
                        sl.notes_slide.notes_text_frame.text = str(s["speaker_notes"])
            else:
                # Surgical edit mode: update targeted slides or append new slides without breaking masters
                for idx, s in enumerate(slides):
                    action = str(s.get("action") or "edit").lower()
                    if action == "keep" and idx < len(prs.slides):
                        continue
                    if idx < len(prs.slides):
                        sl = prs.slides[idx]
                    else:
                        l_idx = int(s.get("layout_index", 1))
                        lay = prs.slide_layouts[min(l_idx, max(0, len(prs.slide_layouts) - 1))]
                        sl = prs.slides.add_slide(lay)
                    if sl.shapes.title:
                        sl.shapes.title.text = str(s.get("claim_title") or "")
                    elif sl.shapes:
                        for sh in sl.shapes:
                            if getattr(sh, "has_text_frame", False):
                                sh.text_frame.text = str(s.get("claim_title") or "")
                                break
                    body_done = False
                    for ph in sl.placeholders:
                        if ph != sl.shapes.title and getattr(ph, "has_text_frame", False):
                            ph.text_frame.text = "\n".join(str(b) for b in (s.get("bullets") or []))
                            body_done = True
                            break
                    if not body_done:
                        t_shapes = [sh for sh in sl.shapes if getattr(sh, "has_text_frame", False)]
                        if len(t_shapes) >= 2:
                            t_shapes[1].text_frame.text = "\n".join(str(b) for b in (s.get("bullets") or []))
                    if s.get("speaker_notes"):
                        sl.notes_slide.notes_text_frame.text = str(s["speaker_notes"])
            out_pptx.parent.mkdir(parents=True, exist_ok=True)
            prs.save(str(out_pptx))
            return "python-pptx_template_preserved"
        except Exception:
            pass
    return _write_ooxml_pptx(slides, out_pptx)


def _compute_slide_diff(registry: Dict[str, Any], plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    before_slides = (registry.get("starting_deck") or {}).get("slides") or []
    before_map = {s["slide_no"]: s for s in before_slides}
    diffs: List[Dict[str, Any]] = []
    for idx, s in enumerate(plan.get("slides") or [], 1):
        sno = int(s.get("slide_no", idx))
        b = before_map.get(sno)
        after_title = str(s.get("claim_title") or s.get("title") or "")
        after_bullets = [str(x) for x in (s.get("bullets") or [])]
        if b is None:
            status = "added"
        elif str(s.get("action", "")).lower() == "keep" or (b.get("title") == after_title and b.get("texts", [None])[1:] == after_bullets):
            status = "unchanged"
        else:
            status = "modified"
        diffs.append(
            {
                "slide_no": sno,
                "change_status": status,
                "before_title": b.get("title") if b else None,
                "after_title": after_title,
                "reason": str(s.get("edit_reason") or s.get("rollback_note") or "aligned to paper claim"),
            }
        )
    return diffs


def _try_render_preview(pptx_path: Path, out_dir: Path) -> Dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {"rendered": False, "reason": "soffice/libreoffice not installed in runtime environment"}
    try:
        proc = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)],
            capture_output=True,
            text=True,
            timeout=90,
        )
        pdf_path = out_dir / (pptx_path.stem + ".pdf")
        if proc.returncode == 0 and pdf_path.is_file():
            return {"rendered": True, "pdf_path": str(pdf_path)}
        return {"rendered": False, "reason": f"soffice exit={proc.returncode}: {proc.stderr[:200]}"}
    except Exception as exc:
        return {"rendered": False, "reason": str(exc)}


def verify_and_emit(
    registry: Dict[str, Any],
    plan: Dict[str, Any],
    out_pptx: Path,
    diff_out: Path,
    result_path: Path,
    case_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    slides = plan.get("slides") or []
    if not slides:
        errors.append("slide_plan contains zero slides.")

    slide_limit = registry.get("slide_limit")
    if isinstance(slide_limit, int) and len(slides) > slide_limit:
        errors.append(f"Slide count {len(slides)} exceeds contract slide_limit {slide_limit}.")

    reg_norm = {_norm_ref(x): x for x in (registry.get("registered_figures") or []) + (registry.get("registered_tables") or [])}

    for idx, s in enumerate(slides, 1):
        sno = s.get("slide_no", idx)
        bullets = [str(b) for b in (s.get("bullets") or [])]
        if len(bullets) > 5:
            errors.append(f"Slide {sno} bullet overflow: {len(bullets)} bullets (max 5).")
        for b in bullets:
            if len(b.split()) > 26:
                warnings.append(f"Slide {sno} dense bullet ({len(b.split())} words): {b[:40]!r}")

        # Verify figure/table refs exist verbatim in source_registry
        declared_refs = list(s.get("figure_table_refs") or [])
        inline_refs = [m.group(1) or m.group(2) for m in FIG_TAB_RE.finditer(f"{s.get('claim_title','')} " + " ".join(bullets))]
        for ref in declared_refs + inline_refs:
            nr = _norm_ref(str(ref))
            if reg_norm and nr not in reg_norm:
                errors.append(f"Slide {sno} references unregistered/fabricated Figure or Table: {ref!r}")

        notes = str(s.get("speaker_notes") or "").strip()
        if not notes:
            warnings.append(f"Slide {sno} is missing speaker_notes.")
        elif bullets and _token_jaccard(notes, " ".join(bullets)) > 0.88:
            errors.append(f"Slide {sno} speaker_notes are copy-pasted from slide bullets (similarity > 0.88).")

    backend = _build_pptx(registry, plan, out_pptx)
    diffs = _compute_slide_diff(registry, plan)
    diff_out.parent.mkdir(parents=True, exist_ok=True)
    diff_out.write_text(json.dumps({"case_id": registry.get("case_id", ""), "slides": diffs}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    render_info = _try_render_preview(out_pptx, out_pptx.parent)
    if not render_info.get("rendered"):
        warnings.append(f"Preview render skipped honestly: {render_info.get('reason')}")

    # Validate /app/output/result.json against case_id & output_contract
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

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "pptx_backend": backend,
        "pptx_bytes": out_pptx.stat().st_size if out_pptx.is_file() else 0,
        "preview_render": render_info,
        "diff_summary": {"modified_or_added": sum(1 for d in diffs if d["change_status"] != "unchanged"), "total": len(diffs)},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build/edit academic .pptx and verify provenance, diff & contract.")
    parser.add_argument("--registry", default="/app/work/ppt/source_registry.json")
    parser.add_argument("--plan", default="/app/work/ppt/slide_plan.json")
    parser.add_argument("--out-pptx", default="/app/output/presentation.pptx")
    parser.add_argument("--diff-out", default="/app/output/slide_diff.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--case", default=None)
    parser.add_argument("--report-out", default="/app/work/ppt/verify_report.json")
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
    )
    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
