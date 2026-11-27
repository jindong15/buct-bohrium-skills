#!/usr/bin/env python3
"""
ocr_and_render.py — Quality-gated visual rendering & OCR verification for scientific PDFs.

Instead of blindly OCR-ing every page (wasting execution budget), consumes
quality_audit.json from pdf_layout_parser.py (or explicit --pages / --all) to:
  1. Render flagged scanned/garbled/table/equation pages or crops to high-DPI PNGs
     using PyMuPDF (fitz) or Poppler (pdftoppm).
  2. Apply lightweight Pillow contrast/grayscale preprocessing when PIL is available.
  3. Run Tesseract OCR with TSV word-level confidence scoring and explicitly flag
     low-confidence tokens (< 60%) as uncertain/unreadable rather than silently guessing.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import json
import shutil
import statistics
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _detect_tesseract_lang(requested: Optional[str]) -> str:
    tesseract = shutil.which("tesseract")
    if not tesseract:
        return requested or "eng"
    try:
        proc = subprocess.run([tesseract, "--list-langs"], capture_output=True, text=True, timeout=5, check=False)
        avail = {ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip() and not ln.lower().startswith("list of")}
    except Exception:
        avail = {"eng"}

    if requested:
        parts = [p for p in requested.split("+") if p in avail]
        if parts:
            return "+".join(parts)
    if "chi_sim" in avail and "eng" in avail:
        return "eng+chi_sim"
    if "eng" in avail:
        return "eng"
    return sorted(avail)[0] if avail else "eng"


def _render_page_png(pdf_path: Path, page_num: int, out_png: Path, dpi: int = 220, clip_bbox: Optional[List[float]] = None) -> Tuple[bool, str]:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore

        doc = fitz.open(str(pdf_path))
        if page_num < 1 or page_num > len(doc):
            doc.close()
            return False, f"Page {page_num} out of bounds (1..{len(doc)})"
        page = doc[page_num - 1]
        zoom = dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        clip = None
        if clip_bbox and len(clip_bbox) == 4:
            pad = 8.0
            clip = fitz.Rect(
                max(0.0, clip_bbox[0] - pad),
                max(0.0, clip_bbox[1] - pad),
                min(page.rect.width, clip_bbox[2] + pad),
                min(page.rect.height, clip_bbox[3] + pad),
            )
        pix = page.get_pixmap(matrix=mat, clip=clip, alpha=False)
        pix.save(str(out_png))
        doc.close()
        return True, "fitz"

    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        prefix = out_png.with_suffix("")
        cmd = [pdftoppm, "-png", "-r", str(dpi), "-f", str(page_num), "-l", str(page_num), "-singlefile", str(pdf_path), str(prefix)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        rendered = Path(f"{prefix}.png")
        if proc.returncode == 0 and rendered.is_file():
            if rendered != out_png:
                rendered.replace(out_png)
            # Crop via PIL if bbox requested
            if clip_bbox and importlib.util.find_spec("PIL") is not None:
                _crop_png_with_pil(out_png, clip_bbox, dpi)
            return True, "pdftoppm"
        return False, f"pdftoppm failed: {(proc.stderr or '').strip()}"

    return False, "No render backend (fitz or pdftoppm) available"


def _crop_png_with_pil(png_path: Path, bbox_pt: List[float], dpi: int) -> None:
    from PIL import Image  # type: ignore

    scale = dpi / 72.0
    pad = 8.0 * scale
    with Image.open(png_path) as im:
        w, h = im.size
        x0 = max(0, int(bbox_pt[0] * scale - pad))
        y0 = max(0, int(bbox_pt[1] * scale - pad))
        x1 = min(w, int(bbox_pt[2] * scale + pad))
        y1 = min(h, int(bbox_pt[3] * scale + pad))
        if x1 > x0 + 10 and y1 > y0 + 10:
            im.crop((x0, y0, x1, y1)).save(png_path)


def _preprocess_for_ocr(png_path: Path, out_path: Path) -> Path:
    if importlib.util.find_spec("PIL") is None:
        return png_path
    try:
        from PIL import Image, ImageOps  # type: ignore

        with Image.open(png_path) as im:
            gray = ImageOps.grayscale(im)
            enhanced = ImageOps.autocontrast(gray, cutoff=1)
            enhanced.save(out_path)
            return out_path
    except Exception:
        return png_path


def _run_tesseract_tsv(img_path: Path, lang: str, psm: int = 6) -> Dict[str, Any]:
    tesseract = shutil.which("tesseract")
    if not tesseract:
        return {
            "status": "unavailable",
            "reason": "tesseract executable not found on PATH",
            "text": "",
            "mean_confidence": None,
            "uncertain_tokens": [],
        }

    cmd = [tesseract, str(img_path), "stdout", "-l", lang, "--psm", str(psm), "tsv"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, check=False)
    if proc.returncode != 0:
        return {
            "status": "error",
            "reason": (proc.stderr or "").strip()[:300],
            "text": "",
            "mean_confidence": None,
            "uncertain_tokens": [],
        }

    reader = csv.DictReader(io.StringIO(proc.stdout), delimiter="\t")
    lines_map: Dict[Tuple[str, str, str], List[str]] = {}
    confs: List[float] = []
    uncertain: List[Dict[str, Any]] = []

    for row in reader:
        txt = (row.get("text") or "").strip()
        conf_raw = row.get("conf", "-1")
        try:
            conf = float(conf_raw)
        except ValueError:
            conf = -1.0
        if not txt or conf < 0:
            continue
        key = (row.get("block_num", "0"), row.get("par_num", "0"), row.get("line_num", "0"))
        lines_map.setdefault(key, []).append(txt)
        confs.append(conf)
        if conf < 60.0:
            uncertain.append({"token": txt, "confidence": round(conf, 1)})

    text_out = "\n".join(" ".join(words) for words in lines_map.values()).strip()
    mean_conf = round(statistics.mean(confs), 2) if confs else 0.0
    min_conf = round(min(confs), 2) if confs else 0.0

    status = "ok"
    if not text_out:
        status = "unreadable"
    elif mean_conf < 65.0:
        status = "low_confidence"

    return {
        "status": status,
        "language": lang,
        "text": text_out,
        "word_count": len(confs),
        "mean_confidence": mean_conf,
        "min_confidence": min_conf,
        "uncertain_tokens": uncertain[:50],
    }


def run_visual_and_ocr(
    pdf_path: Path,
    audit_path: Optional[Path],
    out_dir: Path,
    dpi: int = 220,
    lang: Optional[str] = None,
    explicit_pages: Optional[List[int]] = None,
    max_crops: int = 12,
    run_ocr: bool = True,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    renders_dir = out_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)

    audit = json.loads(audit_path.read_text(encoding="utf-8")) if (audit_path and audit_path.is_file()) else {}
    resolved_lang = _detect_tesseract_lang(lang)

    pages_to_render = set(explicit_pages or [])
    for p_info in audit.get("pages_needing_ocr", []):
        pages_to_render.add(int(p_info["page"]))
    # Always render page 1 for quick visual sanity inspection if no pages flagged
    if not pages_to_render and audit.get("total_pages", 0) >= 1:
        pages_to_render.add(1)

    ocr_pages_set = {int(p["page"]) for p in audit.get("pages_needing_ocr", [])}
    page_results: List[Dict[str, Any]] = []

    for p_num in sorted(pages_to_render):
        png_path = renders_dir / f"page_{p_num:03d}.png"
        ok, backend = _render_page_png(pdf_path, p_num, png_path, dpi=dpi)
        rec: Dict[str, Any] = {
            "page": p_num,
            "rendered": ok,
            "render_backend": backend,
            "image_path": str(png_path) if ok else None,
            "ocr": None,
        }
        if ok and run_ocr and (p_num in ocr_pages_set or explicit_pages):
            pre_path = renders_dir / f"page_{p_num:03d}_pre.png"
            ocr_input = _preprocess_for_ocr(png_path, pre_path)
            rec["ocr"] = _run_tesseract_tsv(ocr_input, lang=resolved_lang, psm=3)
        page_results.append(rec)

    crop_results: List[Dict[str, Any]] = []
    for idx, reg in enumerate(audit.get("regions_for_visual_check", [])[:max_crops], start=1):
        p_num = int(reg["page"])
        bbox = reg.get("bbox")
        block_id = reg.get("block_id") or f"region_{idx:02d}"
        crop_png = renders_dir / f"crop_{idx:02d}_p{p_num:03d}_{block_id}.png"
        ok, backend = _render_page_png(pdf_path, p_num, crop_png, dpi=max(dpi, 260), clip_bbox=bbox)
        crop_rec: Dict[str, Any] = {
            "region_index": idx,
            "page": p_num,
            "block_id": block_id,
            "reason": reg.get("reason"),
            "bbox": bbox,
            "rendered": ok,
            "render_backend": backend,
            "image_path": str(crop_png) if ok else None,
            "ocr": None,
        }
        if ok and run_ocr and reg.get("reason") == "garbled_glyphs_or_cid":
            pre_path = renders_dir / f"crop_{idx:02d}_pre.png"
            ocr_input = _preprocess_for_ocr(crop_png, pre_path)
            crop_rec["ocr"] = _run_tesseract_tsv(ocr_input, lang=resolved_lang, psm=6)
        crop_results.append(crop_rec)

    report = {
        "source_pdf": str(pdf_path),
        "dpi": dpi,
        "tesseract_lang": resolved_lang,
        "rendered_pages": page_results,
        "rendered_crops": crop_results,
    }
    (out_dir / "ocr_and_renders.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Quality-gated visual rendering & OCR for PDFs.")
    parser.add_argument("--pdf", required=True, help="Input PDF path")
    parser.add_argument("--audit", default=None, help="Path to quality_audit.json")
    parser.add_argument("--out-dir", required=True, help="Output work directory")
    parser.add_argument("--dpi", type=int, default=220, help="Render DPI (default: 220)")
    parser.add_argument("--lang", default=None, help="Optional Tesseract language string (e.g. eng+chi_sim)")
    parser.add_argument("--pages", default=None, help="Optional comma-separated 1-based page list")
    parser.add_argument("--max-crops", type=int, default=12, help="Max targeted region crops")
    parser.add_argument("--no-ocr", action="store_true", help="Render PNGs only without running Tesseract")
    args = parser.parse_args()

    explicit_pages = [int(x.strip()) for x in args.pages.split(",") if x.strip()] if args.pages else None
    rep = run_visual_and_ocr(
        pdf_path=Path(args.pdf),
        audit_path=Path(args.audit) if args.audit else None,
        out_dir=Path(args.out_dir),
        dpi=args.dpi,
        lang=args.lang,
        explicit_pages=explicit_pages,
        max_crops=args.max_crops,
        run_ocr=not args.no_ocr,
    )
    print(json.dumps({
        "pages_rendered": sum(1 for p in rep["rendered_pages"] if p["rendered"]),
        "crops_rendered": sum(1 for c in rep["rendered_crops"] if c["rendered"]),
        "ocr_runs": sum(1 for p in rep["rendered_pages"] if p["ocr"]) + sum(1 for c in rep["rendered_crops"] if c["ocr"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
