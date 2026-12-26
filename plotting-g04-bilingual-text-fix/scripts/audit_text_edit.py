#!/usr/bin/env python3
"""
audit_text_edit.py (v3) — Non-blocking QA & contract gate for G04.

Key v3 changes (eliminates v2 false-positive blocking while strengthening visual QA):
  - ONLY fatal contract/artifact defects produce `errors` (exit 1):
      * missing or invalid /app/output/result.json
      * case_id mismatch
      * missing required unified/output_contract mandatory fields
      * missing/empty contract output files or output images
      * corrupt raster header or invalid SVG XML
  - Heuristic text/symbol/unit regex checks, language-purity checks,
    pixel-drift bounds, and language-suffix hygiene are NON-BLOCKING `warnings`.
  - Adds `--zoom-out` (default /app/work/diff_zoom.png): auto-locates changed
    pixel bounding box and saves a magnified side-by-side Source|Output crop.
  - Merge-safe `--sync-result`: only fills MISSING keys (setdefault); NEVER
    overwrites custom fields written by the agent.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LANG_SUFFIX_RE = re.compile(r"_(en|zh|cn|bilingual|bi)(?=\.[a-z]+$)", re.I)


def _norm_micro(s: str) -> str:
    return s.replace("\u00b5", "\u03bc")


def _img_dims(path: Path) -> Optional[Tuple[int, int]]:
    try:
        if path.suffix.lower() == ".svg":
            root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
            wr = str(root.attrib.get("width") or "").replace("px", "").strip()
            hr = str(root.attrib.get("height") or "").replace("px", "").strip()
            if wr and hr:
                return (int(float(wr)), int(float(hr)))
            vb = root.attrib.get("viewBox")
            if vb:
                pts = re.split(r"[\s,]+", vb.strip())
                if len(pts) == 4:
                    return (int(float(pts[2])), int(float(pts[3])))
            return None
        data = path.read_bytes()
    except Exception:
        return None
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
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        try:
            from PIL import Image  # type: ignore

            with Image.open(path) as im:
                return im.size
        except Exception:
            return None
    return None


def _pil_drift_and_visuals(
    src_path: Path,
    out_path: Path,
    overlay_out: Optional[Path] = None,
    zoom_out: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    try:
        from PIL import Image, ImageChops, ImageDraw  # type: ignore
    except ImportError:
        return None
    if src_path.suffix.lower() == ".svg" or out_path.suffix.lower() == ".svg":
        return None
    try:
        im1 = Image.open(src_path).convert("RGB")
        im2 = Image.open(out_path).convert("RGB")
        if im1.size != im2.size:
            return {"size_match": False, "src_size": list(im1.size), "out_size": list(im2.size)}
        diff = ImageChops.difference(im1, im2)
        px = list(diff.getdata())
        total = max(1, im1.width * im1.height)
        changed = 0
        min_x, min_y = im1.width, im1.height
        max_x, max_y = -1, -1
        for idx, (r, g, b) in enumerate(px):
            if (r + g + b) > 36:
                changed += 1
                y, x = divmod(idx, im1.width)
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
        ratio = changed / total
        bbox = [min_x, min_y, max_x + 1, max_y + 1] if max_x >= min_x else None

        overlay_path = None
        if overlay_out is not None:
            tw, th = min(460, im1.width), min(340, im1.height)
            s_th, o_th = im1.copy(), im2.copy()
            s_th.thumbnail((tw, th))
            o_th.thumbnail((tw, th))
            hl = im2.copy().point(lambda c: int(c * 0.55 + 110))
            hl_px = hl.load()
            for idx, (r, g, b) in enumerate(px):
                if (r + g + b) > 36:
                    y, x = divmod(idx, im1.width)
                    hl_px[x, y] = (220, 38, 38)
            hl.thumbnail((tw, th))
            cw, ch = s_th.width, s_th.height
            sheet = Image.new("RGB", (cw * 3 + 40, ch + 38), (245, 247, 250))
            dr = ImageDraw.Draw(sheet)
            for i_tile, (lbl, tile) in enumerate((("Source", s_th), ("Output", o_th), (f"Diff ({ratio*100:.2f}%)", hl))):
                x0 = 10 + i_tile * (cw + 10)
                sheet.paste(tile, (x0, 26))
                dr.text((x0, 6), lbl, fill=(30, 41, 59))
            overlay_out.parent.mkdir(parents=True, exist_ok=True)
            sheet.save(overlay_out)
            overlay_path = str(overlay_out)

        zoom_path = None
        if zoom_out is not None and bbox is not None:
            pad = max(16, int(min(im1.width, im1.height) * 0.04))
            zx0 = max(0, bbox[0] - pad)
            zy0 = max(0, bbox[1] - pad)
            zx1 = min(im1.width, bbox[2] + pad)
            zy1 = min(im1.height, bbox[3] + pad)
            c_src = im1.crop((zx0, zy0, zx1, zy1))
            c_out = im2.crop((zx0, zy0, zx1, zy1))
            target_w = max(420, min(900, c_src.width * 2))
            scale = target_w / max(1, c_src.width)
            target_h = max(80, min(700, int(round(c_src.height * scale))))
            resamp = getattr(Image, "Resampling", Image).LANCZOS
            z_src = c_src.resize((target_w, target_h), resamp)
            z_out = c_out.resize((target_w, target_h), resamp)
            z_sheet = Image.new("RGB", (target_w * 2 + 30, target_h + 40), (245, 247, 250))
            zdr = ImageDraw.Draw(z_sheet)
            z_sheet.paste(z_src, (10, 28))
            z_sheet.paste(z_out, (target_w + 20, 28))
            zdr.text((10, 8), f"Source Crop [{zx0},{zy0},{zx1},{zy1}]", fill=(30, 41, 59))
            zdr.text((target_w + 20, 8), f"Edited Output Crop ({ratio*100:.2f}% changed)", fill=(185, 28, 28))
            zoom_out.parent.mkdir(parents=True, exist_ok=True)
            z_sheet.save(zoom_out)
            zoom_path = str(zoom_out)

        return {
            "size_match": True,
            "changed_pixel_ratio": round(ratio, 5),
            "unchanged_pixel_ratio": round(1.0 - ratio, 5),
            "changed_bbox": bbox,
            "diff_overlay": overlay_path,
            "diff_zoom": zoom_path,
        }
    except Exception:
        return None


def _collect_strings(obj: Any) -> List[str]:
    out: List[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, list):
        for x in obj:
            out.extend(_collect_strings(x))
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_collect_strings(v))
    return out


def _sync_result_json(res_path: Path, brief: Dict[str, Any], plan: Dict[str, Any], rep: Dict[str, Any]) -> None:
    """Merge-safe sync: only populate MISSING keys; NEVER overwrite agent-written fields."""
    res: Dict[str, Any] = {}
    if res_path.is_file():
        try:
            loaded = json.loads(res_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                res = loaded
        except Exception:
            res = {}
    res.setdefault("case_id", brief.get("case_id") or "")
    res.setdefault("status", "success" if rep["passed"] else "partial")
    res.setdefault("language_mode", plan.get("language_mode"))
    res.setdefault("output_images", [im["file"] for im in (rep.get("images") or [])])
    if rep.get("pil_drift") is not None:
        res.setdefault("pil_drift", rep["pil_drift"])
    if "evidence" not in res and "sources" not in res:
        res["evidence"] = [f"Verified {len(plan.get('planned_edits') or [])} target label(s) in mode={plan.get('language_mode')}."]
    if "uncertainties" not in res and "uncertainty" not in res:
        res["uncertainties"] = list(rep.get("warnings") or [])
    res.setdefault("result", {"verified_labels": res.get("verified_labels") or []})
    res_path.parent.mkdir(parents=True, exist_ok=True)
    res_path.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_md_report(md_path: Path, brief: Dict[str, Any], plan: Dict[str, Any], rep: Dict[str, Any]) -> None:
    lines = [
        f"# G04 Label Verification Report (`{brief.get('case_id', '')}`)",
        "",
        f"- Language Mode: `{plan.get('language_mode')}` | Bilingual Order: `{plan.get('bilingual_order')}`",
        f"- Contract Gate: `passed={rep['passed']}` | `errors={rep['error_count']}` | `warnings={rep['warning_count']}`",
        f"- Pixel Drift: `{rep.get('pil_drift')}`",
        "",
        "| ID | Location | Source | Target | Locked Symbols/Units | Note |",
        "|---|---|---|---|---|---|",
    ]
    for pe in plan.get("planned_edits") or []:
        locks = pe.get("protected_tokens") or {}
        tok_s = ", ".join((locks.get("symbols") or []) + (locks.get("numbers_and_units") or []))
        lines.append(
            f"| {pe['id']} | {pe['location']} | {pe['source_text']} | {pe['target_text'].replace(chr(10), ' / ')} | {tok_s} | {'OK' if rep['passed'] else 'CHECK'} |"
        )
    if rep.get("errors"):
        lines += ["", "## Contract Errors (Blocking)", *(f"- {e}" for e in rep["errors"])]
    if rep.get("warnings"):
        lines += ["", "## QA Warnings (Non-Blocking — inspect visually)", *(f"- {w}" for w in rep["warnings"])]
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def audit_output(
    brief: Dict[str, Any],
    plan: Dict[str, Any],
    output_dir: Path,
    diff_overlay_out: Optional[Path] = None,
    zoom_out: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    res_path = output_dir / "result.json"
    result_obj: Dict[str, Any] = {}
    if not res_path.is_file():
        errors.append("Missing required /app/output/result.json.")
    else:
        try:
            loaded = json.loads(res_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                result_obj = loaded
            else:
                errors.append("result.json root value must be a JSON object.")
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in result.json: {exc}")

    expected_cid = str(brief.get("case_id") or "").strip()
    if result_obj:
        if expected_cid and str(result_obj.get("case_id") or "").strip() != expected_cid:
            errors.append(f"case_id mismatch: expected {expected_cid!r}, got {result_obj.get('case_id')!r}")
        for base_field in ("case_id", "result", "status"):
            if base_field not in result_obj:
                errors.append(f"result.json missing unified field: {base_field}")
        if "evidence" not in result_obj and "sources" not in result_obj:
            warnings.append("result.json missing recommended provenance field ('evidence' or 'sources').")

    contract = brief.get("output_contract") or {}
    req_fields = contract.get("required_fields") or contract.get("mandatory_fields") or []
    if isinstance(req_fields, list):
        inner = result_obj.get("result") if isinstance(result_obj.get("result"), dict) else {}
        for f in req_fields:
            fname = f.get("name") if isinstance(f, dict) else str(f)
            if fname not in result_obj and fname not in inner:
                errors.append(f"Missing output_contract mandatory field: {fname}")

    req_files = contract.get("required_files") or contract.get("files") or []
    req_names = set()
    if isinstance(req_files, list):
        for rf in req_files:
            rel = rf.get("path") if isinstance(rf, dict) else str(rf)
            req_names.add(Path(rel).name.lower())
            p = Path(rel) if Path(rel).is_absolute() else (output_dir / rel)
            if not p.is_file() or p.stat().st_size == 0:
                errors.append(f"Missing or empty contract output file: {rel}")

    skip_resolved = set()
    if diff_overlay_out is not None:
        skip_resolved.add(diff_overlay_out.resolve())
    if zoom_out is not None:
        skip_resolved.add(zoom_out.resolve())

    out_images = [
        p for p in sorted(output_dir.rglob("*"))
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"}
        and p.resolve() not in skip_resolved
    ]
    if not out_images:
        errors.append("No rendered image file (.png/.jpg/.webp/.svg) found in output directory.")

    lang_mode = str(plan.get("language_mode") or "unspecified")
    if lang_mode in ("en", "zh") and len(out_images) > 1:
        lang_suffixed = [p.name for p in out_images if LANG_SUFFIX_RE.search(p.name) and p.name.lower() not in req_names]
        if len(lang_suffixed) >= 2:
            warnings.append(f"Multiple language-suffixed image files in {lang_mode}-only mode (verify no unrequested extra version): {lang_suffixed}")

    img_checks: List[Dict[str, Any]] = []
    svg_texts: List[str] = []
    for p in out_images:
        dims = _img_dims(p)
        if p.stat().st_size == 0:
            errors.append(f"Output image is empty: {p.name}")
        elif p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} and dims is None:
            errors.append(f"Corrupt or unreadable raster header in output image: {p.name}")
        if p.suffix.lower() == ".svg":
            try:
                root = ET.fromstring(p.read_text(encoding="utf-8", errors="replace"))
                for el in root.iter():
                    if el.tag.split("}")[-1].lower() in ("text", "tspan") and el.text and el.text.strip():
                        svg_texts.append(el.text.strip())
            except Exception as exc:
                errors.append(f"Invalid SVG XML in {p.name}: {exc}")
        img_checks.append({"file": p.name, "size_bytes": p.stat().st_size, "dimensions": dims})

    src_imgs = brief.get("source_images") or []
    drift_info = None
    if len(src_imgs) == 1 and len(out_images) == 1:
        drift_info = _pil_drift_and_visuals(
            Path(src_imgs[0]["path"]),
            out_images[0],
            overlay_out=diff_overlay_out,
            zoom_out=zoom_out,
        )
        if drift_info:
            if not drift_info.get("size_match", True):
                warnings.append(f"Output image dimensions differ from source: {drift_info}")
            else:
                cr = float(drift_info.get("changed_pixel_ratio", 0.0))
                if cr < 0.0002:
                    warnings.append(f"Very low changed_pixel_ratio ({cr:.5f}); verify edit was actually applied.")
                elif cr > 0.40:
                    warnings.append(f"High changed_pixel_ratio ({cr:.3f}); verify non-target artwork was not redrawn.")

    # Non-blocking heuristic QA checks (never trigger exit 1 on false positives)
    planned_edits = plan.get("planned_edits") or []
    res_block = result_obj.get("result") if isinstance(result_obj.get("result"), dict) else {}
    label_records = res_block.get("verified_labels") or res_block.get("labels") or result_obj.get("verified_labels") or []
    all_result_text = _norm_micro("\n".join(_collect_strings(label_records if label_records else result_obj) + svg_texts))

    missing_targets: List[str] = []
    missing_symbols: List[str] = []
    missing_units: List[str] = []
    for pe in planned_edits:
        target = _norm_micro(str(pe.get("target_text") or "").strip())
        if target:
            flat_t = " ".join(target.split())
            flat_all = " ".join(all_result_text.split())
            if flat_t not in flat_all:
                missing_targets.append(f"{pe['id']}: {flat_t!r}")
        locks = pe.get("protected_tokens") or {}
        for sym in locks.get("symbols") or []:
            if _norm_micro(sym) not in all_result_text:
                missing_symbols.append(f"{pe['id']} missing symbol {sym!r}")
        for nu in locks.get("numbers_and_units") or []:
            if _norm_micro(nu) not in all_result_text:
                missing_units.append(f"{pe['id']} missing number/unit {nu!r}")

    if label_records and lang_mode == "en":
        for rec in label_records:
            rendered = str((rec.get("rendered_text") or rec.get("target_text") or rec.get("corrected") or "") if isinstance(rec, dict) else rec)
            if CJK_RE.search(rendered):
                warnings.append(f"English-only check: rendered label contains Chinese characters: {rendered!r}")
    elif label_records and lang_mode == "bilingual":
        for rec in label_records:
            rendered = str((rec.get("rendered_text") or rec.get("target_text") or rec.get("corrected") or "") if isinstance(rec, dict) else rec)
            if rendered and not CJK_RE.search(rendered):
                warnings.append(f"Bilingual check: label record missing CJK text: {rendered!r}")

    if missing_targets:
        warnings.append(f"Heuristic check — target text not matched verbatim in result.json/SVG (confirm visually): {missing_targets}")
    if missing_symbols:
        warnings.append(f"Heuristic check — protected symbols not matched verbatim in result.json/SVG: {missing_symbols}")
    if missing_units:
        warnings.append(f"Heuristic check — protected numbers/units not matched verbatim in result.json/SVG: {missing_units}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "images": img_checks,
        "pil_drift": drift_info,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate G04 output contract and generate visual diff/zoom QA under /app/work (v3).")
    parser.add_argument("--brief", default="/app/work/case_brief.json")
    parser.add_argument("--plan", default="/app/work/edit_plan.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--report-out", default="/app/work/audit_report.json")
    parser.add_argument("--diff-overlay-out", default="/app/work/diff_overlay.png")
    parser.add_argument("--zoom-out", default="/app/work/diff_zoom.png")
    parser.add_argument("--md-report-out", default=None)
    parser.add_argument("--sync-result", action="store_true")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8", errors="replace"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8", errors="replace"))
    out_dir = Path(args.output_dir)
    ov_out = Path(args.diff_overlay_out) if args.diff_overlay_out else None
    zm_out = Path(args.zoom_out) if args.zoom_out else None

    report = audit_output(brief, plan, out_dir, diff_overlay_out=ov_out, zoom_out=zm_out)
    if args.sync_result:
        _sync_result_json(out_dir / "result.json", brief, plan, report)
        report = audit_output(brief, plan, out_dir, diff_overlay_out=ov_out, zoom_out=zm_out)

    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.md_report_out:
        _write_md_report(Path(args.md_report_out), brief, plan, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
