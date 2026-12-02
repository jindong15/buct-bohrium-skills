#!/usr/bin/env python3
"""
chart_and_table_analyzer.py — Multi-modal scientific figure & table analyzer
for Reading 02 (Scientific Chart & Figure Parsing).

Capabilities:
  --mode inspect   : Discovers ALL provided image files (.png/.jpg/.jpeg/.tif/.bmp/.webp/.svg)
                     and ALL table sources (.csv/.tsv/.json/.md/.pdf), reads exact image
                     dimensions (PIL or stdlib PNG/JPEG header fallback), draws a crisp
                     coordinate-grid overlay (when PIL is installed) to help precision
                     pixel reading, runs optional Tesseract OCR on chart text, parses
                     all accompanying tables, flags text figure captions lacking image
                     pixels, and emits compact `inspect_digest.md`.
  --mode calibrate : Converts tick/feature pixel coordinates into exact physical X/Y
                     values supporting `linear`, `log10`, and `scale_bar` calibration,
                     reporting resolution tolerance per pixel.
  --mode verify    : Audits `/app/output/result.json` against `/input/case.json`
                     `output_contract`, checks provided-image & table coverage, and
                     validates Harbor `status`/`sources`/`uncertainty` fields.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import re
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


IMG_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".svg"}
FIG_REF_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Scheme|图)\s*([A-Za-z]?\d+(?:[.\-]\d+)?)", re.IGNORECASE)


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
        if isinstance(oc.get("fields"), list):
            for it in oc["fields"]:
                if isinstance(it, str):
                    keys.add(it)
                elif isinstance(it, dict) and isinstance(it.get("name"), str):
                    keys.add(it["name"])
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return keys


def _png_jpeg_size_stdlib(path: Path) -> Optional[Tuple[int, int]]:
    data = path.read_bytes()[:65536]
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                break
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                return int(w), int(h)
            if i + 4 >= len(data):
                break
            seg_len = struct.unpack(">H", data[i + 2 : i + 4])[0]
            if seg_len < 2:
                break
            i += 2 + seg_len
    return None


def _inspect_image(img_path: Path, out_dir: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "file": img_path.name,
        "path": str(img_path),
        "bytes": img_path.stat().st_size,
        "width": None,
        "height": None,
        "mode": None,
        "grid_overlay_path": None,
        "ocr_tokens_preview": [],
    }
    if img_path.suffix.lower() == ".svg":
        txt = img_path.read_text(encoding="utf-8", errors="replace")
        texts = re.findall(r"<text[^>]*>(.*?)</text>", txt, re.S)
        info["svg_text_elements"] = [re.sub(r"<[^>]+>", "", t).strip() for t in texts if t.strip()][:60]
        return info

    if importlib.util.find_spec("PIL") is not None:
        try:
            from PIL import Image, ImageDraw  # type: ignore

            with Image.open(img_path) as im:
                w, h = im.size
                info["width"], info["height"], info["mode"] = w, h, im.mode
                # Draw subtle coordinate ruler grid overlay every 100px for accurate pixel digitization
                grid_im = im.convert("RGB")
                draw = ImageDraw.Draw(grid_im)
                step = 100 if max(w, h) >= 500 else 50
                for x in range(step, w, step):
                    draw.line([(x, 0), (x, h)], fill=(255, 80, 80), width=1)
                    draw.text((x + 2, 2), str(x), fill=(220, 20, 20))
                for y in range(step, h, step):
                    draw.line([(0, y), (w, y)], fill=(60, 120, 255), width=1)
                    draw.text((2, y + 2), str(y), fill=(20, 60, 220))
                ov_path = out_dir / "overlays" / f"grid_{img_path.stem}.png"
                ov_path.parent.mkdir(parents=True, exist_ok=True)
                grid_im.save(ov_path)
                info["grid_overlay_path"] = str(ov_path)
        except Exception:
            pass

    if info["width"] is None:
        sz = _png_jpeg_size_stdlib(img_path)
        if sz:
            info["width"], info["height"] = sz

    # Optional quick OCR hint for axis labels / legends / scale bars
    tess = shutil.which("tesseract")
    if tess:
        try:
            p = subprocess.run([tess, str(img_path), "stdout", "--psm", "11"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, check=False)
            if p.returncode == 0:
                lines = [ln.strip() for ln in (p.stdout or "").splitlines() if ln.strip()]
                info["ocr_tokens_preview"] = lines[:40]
        except Exception:
            pass

    return info


def _parse_csv_tsv(p: Path) -> Optional[Dict[str, Any]]:
    delim = "\t" if p.suffix.lower() == ".tsv" else ","
    try:
        rows = list(csv.reader(p.open("r", encoding="utf-8", errors="replace"), delimiter=delim))
    except Exception:
        return None
    rows = [[c.strip() for c in r] for r in rows if any(c.strip() for c in r)]
    if not rows:
        return None
    return {
        "table_id": f"tbl_{p.stem}",
        "source_file": p.name,
        "format": p.suffix.lower().lstrip("."),
        "num_rows": len(rows),
        "num_cols": max(len(r) for r in rows),
        "headers": rows[0],
        "rows": rows[1:],
    }


def _parse_md_tables(p: Path) -> List[Dict[str, Any]]:
    text = p.read_text(encoding="utf-8", errors="replace")
    tables: List[Dict[str, Any]] = []
    lines = text.splitlines()
    i = 0
    idx = 0
    while i < len(lines):
        if lines[i].strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s:\-|]+\|\s*$", lines[i + 1]):
            block = [lines[i], lines[i + 1]]
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                block.append(lines[j])
                j += 1
            parsed_rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in [block[0]] + block[2:]]
            if len(parsed_rows) >= 2:
                idx += 1
                tables.append({
                    "table_id": f"md_{p.stem}_{idx:02d}",
                    "source_file": p.name,
                    "format": "markdown_table",
                    "num_rows": len(parsed_rows),
                    "num_cols": len(parsed_rows[0]),
                    "headers": parsed_rows[0],
                    "rows": parsed_rows[1:],
                })
            i = j
        else:
            i += 1
    return tables


def _parse_pdf_tables(p: Path) -> List[Dict[str, Any]]:
    if importlib.util.find_spec("pdfplumber") is None:
        return []
    import pdfplumber  # type: ignore

    out: List[Dict[str, Any]] = []
    try:
        with pdfplumber.open(str(p)) as pdf:
            for pno, page in enumerate(pdf.pages, start=1):
                for idx, tb in enumerate(page.find_tables() or [], start=1):
                    grid = [[(c or "").strip() for c in r] for r in (tb.extract() or []) if any((c or "").strip() for c in r)]
                    if len(grid) >= 2:
                        out.append({
                            "table_id": f"pdf_p{pno}_t{idx}",
                            "source_file": f"{p.name}#p.{pno}",
                            "format": "pdfplumber",
                            "num_rows": len(grid),
                            "num_cols": max(len(r) for r in grid),
                            "headers": grid[0],
                            "rows": grid[1:],
                        })
    except Exception:
        return []
    return out


def run_inspect(input_dir: Path, out_dir: Path, export_tables: Optional[Path]) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
    contract_keys = sorted(_extract_contract_keys(case_data))

    images: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    mentioned_fig_nums: Set[str] = set()

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        suf = p.suffix.lower()
        if suf in IMG_EXTS:
            images.append(_inspect_image(p, out_dir))
        elif suf in (".csv", ".tsv"):
            tb = _parse_csv_tsv(p)
            if tb:
                tables.append(tb)
        elif suf in (".md", ".txt"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            mentioned_fig_nums.update(FIG_REF_RE.findall(txt))
            tables.extend(_parse_md_tables(p))
        elif suf == ".json":
            txt = p.read_text(encoding="utf-8", errors="replace")
            mentioned_fig_nums.update(FIG_REF_RE.findall(txt))
            try:
                jd = json.loads(txt)
                if isinstance(jd, dict) and isinstance(jd.get("tables"), list):
                    for idx, t in enumerate(jd["tables"], start=1):
                        if isinstance(t, dict):
                            tables.append({"table_id": t.get("id") or f"json_{p.stem}_{idx:02d}", "source_file": p.name, "format": "json", **t})
            except Exception:
                pass
        elif suf == ".pdf":
            tables.extend(_parse_pdf_tables(p))

    if case_data:
        mentioned_fig_nums.update(FIG_REF_RE.findall(json.dumps(case_data, ensure_ascii=False)))

    summary = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "image_count": len(images),
        "table_count": len(tables),
        "images": images,
        "tables": tables,
        "mentioned_figure_numbers_in_text": sorted(mentioned_fig_nums),
    }
    (out_dir / "inspect_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if export_tables:
        export_tables.parent.mkdir(parents=True, exist_ok=True)
        export_tables.write_text(json.dumps(tables, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact digest
    lines = [
        "# Scientific Chart & Table Inspection Digest",
        f"- **Case ID**: `{summary['case_id']}` | **Provided Images**: {len(images)} | **Extracted Tables**: {len(tables)}",
        f"- **Required `output_contract` keys**: `{contract_keys}`",
    ]
    if images:
        lines.append("\n## Provided Source Images")
        for im in images:
            ov = im.get("grid_overlay_path") or "none"
            lines.append(f"- `{im['file']}` ({im['width']}x{im['height']} px, {im['bytes']} B) | grid_overlay: `{ov}`")
            if im.get("ocr_tokens_preview"):
                lines.append(f"  - OCR preview: {', '.join(im['ocr_tokens_preview'][:15])}")
    if tables:
        lines.append("\n## Extracted Source Tables")
        for tb in tables:
            lines.append(f"- `{tb['table_id']}` from `{tb['source_file']}` ({tb.get('num_rows')}x{tb.get('num_cols')}): headers={tb.get('headers')}")
    if len(mentioned_fig_nums) > len(images):
        lines.append(
            f"\n## Missing-Pixel Reminder\n"
            f"- Text/case mentions Figure number(s) {sorted(mentioned_fig_nums)}, while {len(images)} image file(s) exist in `/input`. "
            f"Do NOT fabricate unprovided figures; log any missing pixel figures under `uncertainty`."
        )
    (out_dir / "inspect_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "image_count": len(images),
        "table_count": len(tables),
        "mentioned_figures": sorted(mentioned_fig_nums),
        "digest_path": str(out_dir / "inspect_digest.md"),
    }


def _map_axis(px: float, p0: float, v0: float, p1: float, v1: float, scale: str) -> Tuple[float, float]:
    """Map pixel coordinate `px` to physical value along linear or log10 axis. Returns (val, unit_per_px)."""
    if abs(p1 - p0) < 1e-6:
        raise ValueError("Calibration reference pixels p0 and p1 must differ.")
    t = (px - p0) / (p1 - p0)
    if scale == "log10":
        if v0 <= 0 or v1 <= 0:
            raise ValueError("log10 axis calibration requires strictly positive reference values.")
        l0, l1 = math.log10(v0), math.log10(v1)
        lv = l0 + t * (l1 - l0)
        val = 10.0 ** lv
        # ±1 px relative tolerance
        tol = abs(val - (10.0 ** (l0 + (t + 1.0 / abs(p1 - p0)) * (l1 - l0))))
        return val, tol
    val = v0 + t * (v1 - v0)
    tol = abs(v1 - v0) / abs(p1 - p0)
    return val, tol


def run_calibrate(spec_path: Path, out_path: Path) -> Dict[str, Any]:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    mode = spec.get("calibration_mode", "xy_axes")

    if mode == "scale_bar":
        sb_px = float(spec["scale_bar_pixels"])
        sb_val = float(spec["scale_bar_value"])
        unit = str(spec.get("unit") or "um")
        if sb_px <= 0:
            raise ValueError("scale_bar_pixels must be > 0")
        um_per_px = sb_val / sb_px
        features = []
        for f in spec.get("measurements", []):
            px_len = float(f["pixels"])
            features.append({
                "label": f.get("label", "feature"),
                "pixels": px_len,
                "value": round(px_len * um_per_px, 4),
                "unit": unit,
                "one_px_tolerance": round(um_per_px, 4),
                "evidence_tier": "calibrated_estimate",
            })
        res = {"calibration_mode": "scale_bar", "unit_per_pixel": round(um_per_px, 6), "unit": unit, "measurements": features}
    else:
        x_ax = spec["x_axis"]
        y_ax = spec["y_axis"]
        x_scale = str(x_ax.get("scale", "linear")).lower()
        y_scale = str(y_ax.get("scale", "linear")).lower()
        series_out: Dict[str, List[Dict[str, Any]]] = {}

        for sname, pts in (spec.get("series") or {}).items():
            converted = []
            for pt in pts:
                xv, xtol = _map_axis(float(pt["px"]), float(x_ax["p0"]), float(x_ax["v0"]), float(x_ax["p1"]), float(x_ax["v1"]), x_scale)
                yv, ytol = _map_axis(float(pt["py"]), float(y_ax["p0"]), float(y_ax["v0"]), float(y_ax["p1"]), float(y_ax["v1"]), y_scale)
                converted.append({
                    "px": pt["px"], "py": pt["py"],
                    "x": round(xv, 5), "x_tol_1px": round(xtol, 5),
                    "y": round(yv, 5), "y_tol_1px": round(ytol, 5),
                    "label": pt.get("label"),
                })
            series_out[sname] = converted

        res = {
            "calibration_mode": "xy_axes",
            "x_unit": x_ax.get("unit", ""),
            "x_scale": x_scale,
            "y_unit": y_ax.get("unit", ""),
            "y_scale": y_scale,
            "series": series_out,
        }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return res


def run_verify(inspect_path: Optional[Path], result_path: Path, case_path: Optional[Path], out_path: Optional[Path]) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not result_path.is_file():
        errors.append(f"result.json not found at {result_path}")
        rep = {"passed": False, "error_count": 1, "errors": errors, "warnings": warnings}
    else:
        res = json.loads(result_path.read_text(encoding="utf-8"))
        case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
        insp = json.loads(inspect_path.read_text(encoding="utf-8")) if (inspect_path and inspect_path.is_file()) else {}

        exp_cid = case_data.get("case_id") or case_data.get("id")
        if not res.get("case_id"):
            errors.append("result.json missing 'case_id'")
        elif exp_cid and str(res["case_id"]) != str(exp_cid):
            errors.append(f"case_id mismatch: got '{res['case_id']}', expected '{exp_cid}'")

        contract_keys = _extract_contract_keys(case_data)
        missing_c = sorted(k for k in contract_keys if k not in res)
        if missing_c:
            errors.append(f"result.json missing output_contract fields: {missing_c}")

        for req in ("status", "sources", "uncertainty"):
            if req not in res:
                errors.append(f"result.json missing required Harbor field '{req}'")

        # Check coverage of provided input images & tables
        res_blob = json.dumps(res, ensure_ascii=False)
        for im in insp.get("images", []):
            if im["file"] not in res_blob:
                warnings.append(f"Provided image '{im['file']}' not explicitly referenced in result.json.")
        if insp.get("table_count", 0) > 0 and "table" not in res_blob.lower():
            warnings.append("Input contains table(s) but no table reference detected in result.json.")

        # Check if extra figures were mentioned in text without pixels -> should appear in uncertainty
        if len(insp.get("mentioned_figure_numbers_in_text", [])) > insp.get("image_count", 0) and not res.get("uncertainty"):
            warnings.append("Text mentions figures lacking supplied pixels, yet result.uncertainty is empty; log missing-pixel figures honestly.")

        rep = {
            "passed": len(errors) == 0,
            "checked_contract_keys": sorted(contract_keys),
            "images_checked": insp.get("image_count", 0),
            "tables_checked": insp.get("table_count", 0),
            "error_count": len(errors),
            "warning_count": len(warnings),
            "errors": errors,
            "warnings": warnings,
        }

    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Scientific chart, scale-bar & table parser (Reading 02).")
    parser.add_argument("--mode", required=True, choices=["inspect", "calibrate", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--export-tables", default=None)
    parser.add_argument("--spec", default=None)
    parser.add_argument("--inspect", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    if args.mode == "inspect":
        res = run_inspect(Path(args.input_dir), Path(args.out_dir), Path(args.export_tables) if args.export_tables else None)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.mode == "calibrate":
        res = run_calibrate(Path(args.spec), Path(args.out))
        print(json.dumps({"calibrated": True, "out": args.out, "mode": res["calibration_mode"]}, ensure_ascii=False, indent=2))
        return 0
    rep = run_verify(
        Path(args.inspect) if args.inspect else None,
        Path(args.result),
        Path(args.case) if args.case else None,
        Path(args.out) if args.out else None,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
