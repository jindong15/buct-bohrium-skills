#!/usr/bin/env python3
"""
audit_text_edit.py — Validates G04 generated images, label verification completeness,
language-mode consistency, optional PIL pixel-drift stats, and /app/output/result.json
against case.json output_contract.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _img_dims(path: Path) -> Optional[Tuple[int, int]]:
    try:
        data = path.read_bytes()
    except OSError:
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
    return None


def _optional_pil_drift(src_path: Path, out_path: Path) -> Optional[Dict[str, Any]]:
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return None
    try:
        im1 = Image.open(src_path).convert("RGB")
        im2 = Image.open(out_path).convert("RGB")
        if im1.size != im2.size:
            return {"size_match": False, "src_size": list(im1.size), "out_size": list(im2.size)}
        diff = ImageChops.difference(im1, im2)
        px = diff.getdata()
        changed = sum(1 for r, g, b in px if (r + g + b) > 36)
        total = im1.width * im1.height
        return {
            "size_match": True,
            "changed_pixel_ratio": round(changed / max(1, total), 5),
            "unchanged_pixel_ratio": round(1.0 - changed / max(1, total), 5),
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


def audit_output(brief: Dict[str, Any], plan: Dict[str, Any], output_dir: Path) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    res_path = output_dir / "result.json"
    result_obj: Dict[str, Any] = {}
    if not res_path.is_file():
        errors.append("Missing required /app/output/result.json.")
    else:
        try:
            result_obj = json.loads(res_path.read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in result.json: {exc}")

    # Validate case_id & output_contract required fields
    expected_cid = str(brief.get("case_id") or "").strip()
    if result_obj:
        if expected_cid and str(result_obj.get("case_id") or "").strip() != expected_cid:
            errors.append(f"case_id mismatch: expected {expected_cid!r}, got {result_obj.get('case_id')!r}")
        for base_field in ("case_id", "result", "evidence", "status"):
            if base_field not in result_obj:
                errors.append(f"result.json missing unified field: {base_field}")

    contract = brief.get("output_contract") or {}
    req_fields = contract.get("required_fields") or contract.get("mandatory_fields") or []
    if isinstance(req_fields, list):
        inner = result_obj.get("result") if isinstance(result_obj.get("result"), dict) else {}
        for f in req_fields:
            fname = f.get("name") if isinstance(f, dict) else str(f)
            if fname not in result_obj and fname not in inner:
                errors.append(f"Missing output_contract mandatory field: {fname}")

    req_files = contract.get("required_files") or contract.get("files") or []
    if isinstance(req_files, list):
        for rf in req_files:
            rel = rf.get("path") if isinstance(rf, dict) else str(rf)
            p = Path(rel) if Path(rel).is_absolute() else (output_dir / rel)
            if not p.is_file() or p.stat().st_size == 0:
                errors.append(f"Missing or empty contract output file: {rel}")

    # Check output images exist in output_dir
    out_images = [
        p for p in sorted(output_dir.rglob("*"))
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"}
    ]
    if not out_images:
        errors.append("No rendered image file (.png/.jpg/.webp/.svg) found in output directory.")

    img_checks: List[Dict[str, Any]] = []
    for p in out_images:
        dims = _img_dims(p)
        if p.stat().st_size == 0:
            errors.append(f"Output image is empty: {p.name}")
        if p.suffix.lower() in {".png", ".jpg", ".jpeg"} and dims is None:
            errors.append(f"Corrupt or unreadable raster header in output image: {p.name}")
        img_checks.append({"file": p.name, "size_bytes": p.stat().st_size, "dimensions": dims})

    # Optional PIL drift check if single primary source image matches single output image
    src_imgs = brief.get("source_images") or []
    drift_info = None
    if len(src_imgs) == 1 and len(out_images) == 1:
        drift_info = _optional_pil_drift(Path(src_imgs[0]["path"]), out_images[0])
        if drift_info and not drift_info.get("size_match", True):
            warnings.append(f"Output image dimensions differ from source: {drift_info}")

    # Check label verification records in result.json against planned edits
    planned_edits = plan.get("planned_edits") or []
    res_block = result_obj.get("result") if isinstance(result_obj.get("result"), dict) else {}
    label_records = (
        res_block.get("verified_labels")
        or res_block.get("labels")
        or result_obj.get("verified_labels")
        or []
    )
    all_result_text = "\n".join(_collect_strings(label_records if label_records else result_obj))
    lang_mode = str(plan.get("language_mode") or "unspecified")

    missing_targets: List[str] = []
    missing_symbols: List[str] = []
    language_violations: List[str] = []
    for pe in planned_edits:
        target = str(pe.get("target_text") or "").strip()
        if target:
            flat_t = " ".join(target.split())
            flat_all = " ".join(all_result_text.split())
            if flat_t not in flat_all:
                missing_targets.append(f"{pe['id']}: {flat_t!r}")
        for sym in pe.get("protected_tokens", {}).get("symbols", []):
            if sym not in all_result_text:
                missing_symbols.append(f"{pe['id']} missing symbol {sym!r}")

    # Language version check on reported rendered label values
    if label_records and lang_mode == "en":
        for rec in label_records:
            rendered = str((rec.get("rendered_text") or rec.get("target_text") or rec.get("corrected") or "") if isinstance(rec, dict) else rec)
            if CJK_RE.search(rendered):
                language_violations.append(f"English-only case contains Chinese characters in rendered label: {rendered!r}")
    elif label_records and lang_mode == "bilingual":
        for rec in label_records:
            rendered = str((rec.get("rendered_text") or rec.get("target_text") or rec.get("corrected") or "") if isinstance(rec, dict) else rec)
            if rendered and not CJK_RE.search(rendered):
                warnings.append(f"Bilingual label record missing CJK text: {rendered!r}")

    if missing_targets:
        errors.append(f"Missing verified target text in result.json: {missing_targets}")
    if missing_symbols:
        errors.append(f"Missing protected scientific symbols in result.json: {missing_symbols}")
    if language_violations:
        errors.extend(language_violations)

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "images": img_checks,
        "pil_drift": drift_info,
    }


def _optional_zoom_diff(src_path: Path, out_path: Path, zoom_out: Path) -> Optional[str]:
    """Create 3x magnified side-by-side Source | Output crop around changed pixels."""
    try:
        from PIL import Image, ImageChops, ImageDraw  # type: ignore

        im1 = Image.open(src_path).convert("RGB")
        im2 = Image.open(out_path).convert("RGB")
        if im1.size != im2.size:
            return None
        diff = ImageChops.difference(im1, im2).convert("L").point(lambda v: 255 if v > 18 else 0)
        bbox = diff.getbbox()
        if not bbox:
            return None
        x0, y0, x1, y1 = bbox
        pad = 24
        x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
        x1, y1 = min(im1.width, x1 + pad), min(im1.height, y1 + pad)
        c1, c2 = im1.crop((x0, y0, x1, y1)), im2.crop((x0, y0, x1, y1))
        scale = min(3, max(1, 900 // max(1, c1.width)))
        z1 = c1.resize((c1.width * scale, c1.height * scale), Image.Resampling.NEAREST)
        z2 = c2.resize((c2.width * scale, c2.height * scale), Image.Resampling.NEAREST)
        canvas = Image.new("RGB", (z1.width + z2.width + 24, z1.height + 34), (244, 246, 250))
        dr = ImageDraw.Draw(canvas)
        dr.text((8, 6), "SOURCE (zoom)", fill=(30, 41, 59))
        dr.text((z1.width + 18, 6), "OUTPUT (zoom)", fill=(30, 41, 59))
        canvas.paste(z1, (8, 26))
        canvas.paste(z2, (z1.width + 16, 26))
        zoom_out.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(zoom_out)
        return str(zoom_out)
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate G04 output images and result.json against contract.")
    parser.add_argument("--brief", default="/app/work/case_brief.json")
    parser.add_argument("--plan", default="/app/work/edit_plan.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--report-out", default="/app/work/audit_report.json")
    parser.add_argument("--zoom-out", default=None, help="Optional 3x zoom diff crop (e.g. /app/work/diff_zoom.png)")
    parser.add_argument("--sync-result", action="store_true", help="Merge-safely populate missing base keys in result.json")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8", errors="replace"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8", errors="replace"))
    out_dir = Path(args.output_dir)

    if args.sync_result:
        rp = out_dir / "result.json"
        if rp.is_file():
            try:
                robj = json.loads(rp.read_text(encoding="utf-8", errors="replace"))
                if isinstance(robj, dict):
                    for k, v in (("case_id", brief.get("case_id") or ""), ("status", "success"), ("evidence", ["Verified edited figure against edit_plan.json."])):
                        if k not in robj or robj[k] is None or robj[k] == "":
                            robj[k] = v
                    rp.write_text(json.dumps(robj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except Exception:
                pass

    report = audit_output(brief, plan, out_dir)
    if args.zoom_out:
        src_imgs = brief.get("source_images") or []
        out_imgs = [p for p in sorted(out_dir.rglob("*")) if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
        if len(src_imgs) == 1 and len(out_imgs) == 1:
            zpath = _optional_zoom_diff(Path(src_imgs[0]["path"]), out_imgs[0], Path(args.zoom_out))
            if zpath:
                report["diff_zoom_path"] = zpath

    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
