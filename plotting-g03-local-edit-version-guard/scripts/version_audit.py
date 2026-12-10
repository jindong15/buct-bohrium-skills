#!/usr/bin/env python3
"""
version_audit.py — Verifies multi-round base-version lineage, computes localized
pixel diff metrics, optionally generates side-by-side before/after comparison strips,
writes concise change records, and validates /app/output/result.json against output_contract.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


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


def compute_diff_and_compare(
    before_path: Path,
    after_path: Path,
    compare_out: Optional[Path] = None,
) -> Dict[str, Any]:
    """Compute PIL pixel-change bounding box & ratio, and optionally save Before|After strip."""
    try:
        from PIL import Image, ImageChops, ImageDraw
    except ImportError:
        return {"pil_available": False}

    im_b = Image.open(before_path).convert("RGB")
    im_a = Image.open(after_path).convert("RGB")
    metrics: Dict[str, Any] = {
        "pil_available": True,
        "before_size": list(im_b.size),
        "after_size": list(im_a.size),
        "size_match": im_b.size == im_a.size,
    }
    if im_b.size == im_a.size:
        diff = ImageChops.difference(im_b, im_a)
        px = diff.load()
        changed = 0
        min_x, min_y, max_x, max_y = im_b.width, im_b.height, -1, -1
        for y in range(im_b.height):
            for x in range(im_b.width):
                r, g, b = px[x, y]
                if r + g + b > 36:
                    changed += 1
                    min_x = min(min_x, x)
                    min_y = min(min_y, y)
                    max_x = max(max_x, x)
                    max_y = max(max_y, y)
        total = max(1, im_b.width * im_b.height)
        metrics["changed_pixel_ratio"] = round(changed / total, 5)
        metrics["changed_bbox_px"] = [min_x, min_y, max_x, max_y] if max_x >= 0 else None

    if compare_out is not None:
        gap = 20
        hdr = 28
        w1, h1 = im_b.size
        w2, h2 = im_a.size
        canvas = Image.new("RGB", (w1 + gap + w2, max(h1, h2) + hdr), (255, 255, 255))
        canvas.paste(im_b, (0, hdr))
        canvas.paste(im_a, (w1 + gap, hdr))
        dr = ImageDraw.Draw(canvas)
        dr.text((8, 6), f"BEFORE: {before_path.name}", fill=(20, 20, 20))
        dr.text((w1 + gap + 8, 6), f"AFTER: {after_path.name}", fill=(20, 20, 20))
        compare_out.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(compare_out)
        metrics["compare_image"] = str(compare_out)
    return metrics


def audit_version_chain(plan: Dict[str, Any], output_dir: Path) -> Dict[str, Any]:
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

    expected_cid = str(plan.get("case_id") or "").strip()
    if result_obj:
        if expected_cid and str(result_obj.get("case_id") or "").strip() != expected_cid:
            errors.append(f"case_id mismatch: expected {expected_cid!r}, got {result_obj.get('case_id')!r}")
        for base_field in ("case_id", "result", "evidence", "status"):
            if base_field not in result_obj:
                errors.append(f"result.json missing unified field: {base_field}")

    contract = plan.get("output_contract") or {}
    req_fields = contract.get("required_fields") or contract.get("mandatory_fields") or []
    inner = result_obj.get("result") if isinstance(result_obj.get("result"), dict) else {}
    if isinstance(req_fields, list):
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
                errors.append(f"Missing or empty contract file: {rel}")

    out_images = [
        p for p in sorted(output_dir.rglob("*"))
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"}
    ]
    if not out_images:
        errors.append("No output image files found in output directory.")
    for p in out_images:
        if p.stat().st_size == 0:
            errors.append(f"Empty output image: {p.name}")
        elif p.suffix.lower() in {".png", ".jpg", ".jpeg"} and _img_dims(p) is None:
            errors.append(f"Invalid raster header in {p.name}")

    # Verify round lineage against plan execution order
    rounds_meta = {r["round_id"]: r for r in (plan.get("rounds") or [])}
    reported_rounds = (
        inner.get("rounds")
        or inner.get("version_history")
        or inner.get("change_log")
        or result_obj.get("rounds")
        or []
    )
    if rounds_meta:
        rep_by_id = {str(x.get("round_id")): x for x in reported_rounds if isinstance(x, dict) and x.get("round_id")}
        for rid in plan.get("execution_order") or []:
            if rid not in rep_by_id:
                errors.append(f"Round {rid!r} missing from result.json version_history/rounds lineage.")
                continue
            exp_base = rounds_meta[rid]["base_version"]
            got_base = str(rep_by_id[rid].get("base_version") or "")
            if exp_base and got_base != exp_base:
                errors.append(f"Wrong base_version for {rid}: expected {exp_base!r}, got {got_base!r}")
            # Verify inherited edits acknowledgement for multi-round chains
            ancs = rounds_meta[rid].get("inherited_confirmed_edits") or []
            if ancs and not rep_by_id[rid].get("inherited_edits") and not rep_by_id[rid].get("inherited_edits_preserved"):
                warnings.append(f"Round {rid} has ancestors {[a['round_id'] for a in ancs]} but omitted explicit inherited_edits check.")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "output_image_count": len(out_images),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit G03 localized edit lineage, diff, and contract.")
    parser.add_argument("--plan", default="/app/work/version_plan.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--report-out", default="/app/work/version_audit.json")
    parser.add_argument("--before", default=None, help="Optional before image for diff/comparison")
    parser.add_argument("--after", default=None, help="Optional after image for diff/comparison")
    parser.add_argument("--compare-out", default=None, help="Optional side-by-side comparison PNG path")
    args = parser.parse_args()

    if args.before and args.after:
        metrics = compute_diff_and_compare(
            Path(args.before),
            Path(args.after),
            Path(args.compare_out) if args.compare_out else None,
        )
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
        return 0

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8", errors="replace"))
    report = audit_version_chain(plan, Path(args.output_dir))
    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
