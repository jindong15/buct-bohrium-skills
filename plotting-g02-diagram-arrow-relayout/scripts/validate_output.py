#!/usr/bin/env python3
"""
validate_output.py — Validates G02 rendered diagram orientation, edge checklist
coverage, file integrity, and /app/output/result.json against output_contract.
"""

from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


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


def validate_output(brief: Dict[str, Any], checklist: Dict[str, Any], output_dir: Path) -> Dict[str, Any]:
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

    expected_cid = str(brief.get("case_id") or "").strip()
    if result_obj:
        if expected_cid and str(result_obj.get("case_id") or "").strip() != expected_cid:
            errors.append(f"case_id mismatch: expected {expected_cid!r}, got {result_obj.get('case_id')!r}")
        for f in ("case_id", "result", "evidence", "status"):
            if f not in result_obj:
                errors.append(f"result.json missing unified field: {f}")

    contract = brief.get("output_contract") or {}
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
        errors.append("No rendered diagram image found in output directory.")

    orient = str(checklist.get("target_orientation") or brief.get("target_orientation") or "unspecified")
    checked_imgs: List[Dict[str, Any]] = []
    for p in out_images:
        dims = _img_dims(p)
        checked_imgs.append({"file": p.name, "dimensions": dims})
        if dims:
            w, h = dims
            if orient == "vertical" and w > h:
                errors.append(f"Orientation mismatch on {p.name}: expected vertical (portrait w<=h), got {w}x{h}")
            elif orient == "horizontal" and h > w:
                errors.append(f"Orientation mismatch on {p.name}: expected horizontal (landscape w>=h), got {w}x{h}")

    # Verify edge audit coverage in result.json
    expected_edges = checklist.get("edges") or []
    reported_edges = inner.get("verified_edges") or inner.get("edges") or result_obj.get("verified_edges") or []
    if expected_edges:
        rep_ids = {str(e.get("id")) for e in reported_edges if isinstance(e, dict) and e.get("id")}
        missing = [e["id"] for e in expected_edges if e["id"] not in rep_ids]
        if missing:
            errors.append(f"Edge checklist incomplete in result.json; missing verified_edges IDs: {missing}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "images": checked_imgs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate G02 rendered diagram and result.json.")
    parser.add_argument("--brief", default="/app/work/case_brief.json")
    parser.add_argument("--checklist", default="/app/work/edge_checklist.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--report-out", default="/app/work/validation_report.json")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8", errors="replace"))
    checklist = json.loads(Path(args.checklist).read_text(encoding="utf-8", errors="replace"))
    report = validate_output(brief, checklist, Path(args.output_dir))

    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
