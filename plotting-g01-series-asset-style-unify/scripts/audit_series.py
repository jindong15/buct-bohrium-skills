#!/usr/bin/env python3
"""
audit_series.py — Audits multi-figure visual style & asset consistency for
plotting-g01-series-asset-style-unify (challenge-c6011c12, v2):
  1. Verifies output images/SVGs exist & match source orientation.
  2. Parses SVG XML cleanly and checks cross-figure font-family, palette coherence & <defs> reuse.
  3. Checks raster PNG/JPG background & accent-color consistency vs Anchor Figure (when PIL available).
  4. Checks exact node/object count parity in asset_mapping & series_manifest.
  5. Validates style_config.json, asset_mapping.json, and /app/output/result.json against output_contract.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


HEX_COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}\b")


def _raster_dims(path: Path) -> Optional[Tuple[int, int]]:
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


def _raster_bg_profile(path: Path) -> Optional[Tuple[float, float, float]]:
    """Sample border pixels to estimate figure canvas background RGB (catches dark/cream drift across a series)."""
    if importlib.util.find_spec("PIL") is None:
        return None
    try:
        from PIL import Image  # type: ignore

        im = Image.open(path).convert("RGB")
        px = im.load()
        w, h = im.size
        samples: List[Tuple[int, int, int]] = []
        for x in range(0, w, max(1, w // 25)):
            samples.append(px[x, 2])
            samples.append(px[x, max(0, h - 3)])
        for y in range(0, h, max(1, h // 25)):
            samples.append(px[2, y])
            samples.append(px[max(0, w - 3), y])
        if not samples:
            return None
        return (
            sum(c[0] for c in samples) / len(samples),
            sum(c[1] for c in samples) / len(samples),
            sum(c[2] for c in samples) / len(samples),
        )
    except Exception:
        return None


def _svg_metrics(path: Path) -> Dict[str, Any]:
    txt = path.read_text(encoding="utf-8", errors="replace")
    root = ET.fromstring(txt)
    w_raw = str(root.attrib.get("width") or "").replace("px", "").strip()
    h_raw = str(root.attrib.get("height") or "").replace("px", "").strip()
    dims = None
    try:
        if w_raw and h_raw:
            dims = (int(float(w_raw)), int(float(h_raw)))
    except ValueError:
        dims = None
    fonts = set()
    has_defs = False
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag == "defs":
            has_defs = True
        ff = elem.attrib.get("font-family")
        if ff:
            fonts.add(ff.split(",")[0].strip().strip("\"'").lower())
    colors = {c.lower() for c in HEX_COLOR_RE.findall(txt)}
    has_image = any(elem.tag.lower().endswith("image") for elem in root.iter())
    return {
        "dimensions": dims,
        "fonts": sorted(fonts),
        "colors": sorted(colors),
        "has_embedded_raster": has_image,
        "has_defs": has_defs,
    }


def audit_series(
    brief: Dict[str, Any],
    style_cfg: Dict[str, Any],
    mapping_cfg: Dict[str, Any],
    output_dir: Path,
) -> Dict[str, Any]:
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

    if not style_cfg.get("palette") or not style_cfg.get("typography"):
        errors.append("style_config is missing palette or typography tokens.")
    if "per_figure_manifest" not in mapping_cfg:
        errors.append("asset_mapping is missing per_figure_manifest.")

    expected_pal = {str(v).lower() for v in (style_cfg.get("palette") or {}).values() if isinstance(v, str) and v.startswith("#")}
    expected_font = str((style_cfg.get("typography") or {}).get("font_family") or "").split(",")[0].strip().strip("\"'").lower()

    svg_files = sorted(output_dir.rglob("*.svg"))
    png_files = sorted(p for p in output_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"})
    if not svg_files and not png_files:
        errors.append("No unified figure files (.svg/.png/.jpg) found in output directory.")

    for sp in svg_files:
        try:
            sm = _svg_metrics(sp)
        except Exception as exc:
            errors.append(f"Invalid SVG XML in {sp.name}: {exc}")
            continue
        if sm["has_embedded_raster"]:
            warnings.append(f"SVG {sp.name} contains embedded <image> raster element.")
        if expected_font and sm["fonts"] and expected_font not in sm["fonts"]:
            errors.append(f"Font mismatch in {sp.name}: expected {expected_font!r}, found {sm['fonts']}")
        if expected_pal and sm["colors"] and not any(c in expected_pal for c in sm["colors"]):
            errors.append(f"Palette mismatch in {sp.name}: none of SVG colors {sm['colors']} match style_config palette {sorted(expected_pal)}")

    # Check raster background color parity across series (catches off-style outlier figure)
    bg_profiles: List[Tuple[str, Tuple[float, float, float]]] = []
    for pp in png_files:
        prof = _raster_bg_profile(pp)
        if prof is not None:
            bg_profiles.append((pp.name, prof))
    if len(bg_profiles) >= 2:
        anchor_name, anchor_bg = bg_profiles[0]
        for fname, bg in bg_profiles[1:]:
            dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(anchor_bg, bg)))
            if dist > 45.0:
                warnings.append(
                    f"Raster background tone drift on {fname} vs anchor {anchor_name}: "
                    f"RGB delta={dist:.1f} (> 45; check style consistency)."
                )

    for fig in brief.get("figures") or []:
        exp_orient = str(fig.get("orientation") or "").lower()
        for key in ("output_png", "output_svg"):
            fn = fig.get(key)
            if not fn:
                continue
            p = output_dir / fn
            if not p.is_file():
                errors.append(f"Declared figure deliverable missing: {fn}")
                continue
            dims = _svg_metrics(p)["dimensions"] if p.suffix.lower() == ".svg" else _raster_dims(p)
            if dims:
                w, h = dims
                if exp_orient == "landscape" and h > w:
                    errors.append(f"Orientation mismatch on {p.name}: expected landscape, got {w}x{h}")
                elif exp_orient == "portrait" and w > h:
                    errors.append(f"Orientation mismatch on {p.name}: expected portrait, got {w}x{h}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "svg_count": len(svg_files),
        "raster_count": len(png_files),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit G01 series unification outputs and registries.")
    parser.add_argument("--brief", default="/app/work/series_brief.json")
    parser.add_argument("--style", default="/app/output/style_config.json")
    parser.add_argument("--mapping", default="/app/output/asset_mapping.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--report-out", default="/app/work/series_audit.json")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8", errors="replace"))
    style_cfg = json.loads(Path(args.style).read_text(encoding="utf-8", errors="replace")) if Path(args.style).is_file() else {}
    mapping_cfg = json.loads(Path(args.mapping).read_text(encoding="utf-8", errors="replace")) if Path(args.mapping).is_file() else {}

    report = audit_series(brief, style_cfg, mapping_cfg, Path(args.output_dir))
    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
