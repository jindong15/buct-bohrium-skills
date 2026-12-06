#!/usr/bin/env python3
"""
export_artwork.py — Normative scientific artwork exporter and real-file preflight
inspector for challenge-aa714625.

Usage:
    python3 export_artwork.py <requirements.json> <plot_script.py> <output_dir>
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


COMPRESSION_MAP = {
    "lzw": "tiff_lzw",
    "tiff_lzw": "tiff_lzw",
    "deflate": "tiff_adobe_deflate",
    "zip": "tiff_adobe_deflate",
    "adobe_deflate": "tiff_adobe_deflate",
    "packbits": "packbits",
    "none": "raw",
    "raw": "raw",
    "uncompressed": "raw",
}

COLOR_MODE_MAP = {
    "rgb": "RGB",
    "rgba": "RGBA",
    "cmyk": "CMYK",
    "gray": "L",
    "grayscale": "L",
    "greyscale": "L",
    "l": "L",
}


def _to_mm(req: Dict[str, Any], prefix: str) -> Optional[float]:
    if req.get(f"{prefix}_mm") is not None:
        return float(req[f"{prefix}_mm"])
    if req.get(f"{prefix}_cm") is not None:
        return float(req[f"{prefix}_cm"]) * 10.0
    if req.get(f"{prefix}_in") is not None or req.get(f"{prefix}_inch") is not None:
        val = req.get(f"{prefix}_in") if req.get(f"{prefix}_in") is not None else req.get(f"{prefix}_inch")
        return float(val) * 25.4
    return None


def _load_module(script_path: Path) -> Any:
    spec = importlib.util.spec_from_file_location("user_plot_module", str(script_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load plot script: {script_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(script_path.parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        if sys.path and sys.path[0] == str(script_path.parent):
            sys.path.pop(0)
    return mod


def _configure_matplotlib(req: Dict[str, Any]) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib as mpl
        mpl.rcParams["pdf.fonttype"] = int(req.get("pdf_fonttype", 42))
        mpl.rcParams["ps.fonttype"] = int(req.get("ps_fonttype", 42))
        if req.get("font_family"):
            mpl.rcParams["font.family"] = req["font_family"]
        if req.get("dpi"):
            mpl.rcParams["savefig.dpi"] = float(req["dpi"])
        if req.get("min_linewidth_pt"):
            lw = float(req["min_linewidth_pt"])
            mpl.rcParams["lines.linewidth"] = max(float(mpl.rcParams.get("lines.linewidth", 1.5)), lw)
            mpl.rcParams["axes.linewidth"] = max(float(mpl.rcParams.get("axes.linewidth", 0.8)), lw)
    except ImportError:
        pass


def _enforce_fig_constraints(fig: Any, req: Dict[str, Any]) -> None:
    w_mm = _to_mm(req, "width")
    h_mm = _to_mm(req, "height")
    if w_mm and h_mm and hasattr(fig, "set_size_inches"):
        fig.set_size_inches(w_mm / 25.4, h_mm / 25.4, forward=True)
    min_lw = req.get("min_linewidth_pt")
    if min_lw and hasattr(fig, "get_axes"):
        lw_val = float(min_lw)
        for ax in fig.get_axes():
            for line in ax.get_lines():
                if line.get_linewidth() < lw_val:
                    line.set_linewidth(lw_val)
            for spine in ax.spines.values():
                if spine.get_linewidth() < lw_val:
                    spine.set_linewidth(lw_val)
    if hasattr(fig, "tight_layout"):
        try:
            fig.tight_layout(pad=0.35)
        except Exception:
            pass


def _export_tiff(fig: Any, out_file: Path, req: Dict[str, Any], dpi: float) -> None:
    from PIL import Image

    w_mm = _to_mm(req, "width")
    h_mm = _to_mm(req, "height")
    target_mode = COLOR_MODE_MAP.get(str(req.get("color_mode") or "RGB").strip().lower(), "RGB")
    comp_raw = str(req.get("compression") or "lzw").strip().lower()
    pil_comp = COMPRESSION_MAP.get(comp_raw, "tiff_lzw")
    transparent = bool(req.get("transparent", False))

    if isinstance(fig, Image.Image):
        img = fig.copy()
    else:
        buf = io.BytesIO()
        save_kwargs: Dict[str, Any] = {"format": "png", "dpi": dpi}
        if not (w_mm and h_mm):
            save_kwargs["bbox_inches"] = "tight"
            save_kwargs["pad_inches"] = 0.05
        if transparent and target_mode == "RGBA":
            save_kwargs["transparent"] = True
        fig.savefig(buf, **save_kwargs)
        buf.seek(0)
        img = Image.open(buf)
        img.load()

    if w_mm and h_mm:
        target_px = (max(1, round(w_mm / 25.4 * dpi)), max(1, round(h_mm / 25.4 * dpi)))
        if img.size != target_px:
            img = img.resize(target_px, Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS)

    if img.mode in ("RGBA", "LA", "P") and (target_mode != "RGBA" or not transparent):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, rgba).convert("RGB")

    if img.mode != target_mode:
        img = img.convert(target_mode)

    img.save(str(out_file), format="TIFF", dpi=(float(dpi), float(dpi)), compression=pil_comp)


def _export_vector(fig: Any, out_file: Path, fmt: str, req: Dict[str, Any], dpi: float) -> None:
    transparent = bool(req.get("transparent", False))
    save_kwargs: Dict[str, Any] = {
        "format": fmt.lower(),
        "dpi": dpi,
        "bbox_inches": "tight",
        "pad_inches": 0.05,
        "transparent": transparent,
    }
    fig.savefig(str(out_file), **save_kwargs)


def _inspect_exported_file(out_file: Path, fmt: str, req: Dict[str, Any]) -> Dict[str, Any]:
    checks: Dict[str, Dict[str, Any]] = {}
    exists = out_file.is_file() and out_file.stat().st_size > 0
    fsize = out_file.stat().st_size if out_file.is_file() else 0
    checks["file_exists"] = {"required": True, "measured": exists, "pass": exists}

    max_mb = req.get("max_size_mb")
    if max_mb is not None:
        meas_mb = round(fsize / (1024 * 1024), 6)
        checks["file_size_mb"] = {"required": f"<= {max_mb}", "measured": meas_mb, "pass": exists and meas_mb <= float(max_mb)}
    max_bytes = req.get("max_bytes")
    if max_bytes is not None:
        checks["file_size_bytes"] = {"required": f"<= {max_bytes}", "measured": fsize, "pass": exists and fsize <= int(max_bytes)}

    if not exists:
        return checks

    fmt_u = fmt.upper()
    if fmt_u in ("TIFF", "TIF"):
        try:
            from PIL import Image
            with Image.open(out_file) as im:
                im.load()
                actual_fmt = str(im.format or "").upper()
                checks["format"] = {"required": "TIFF", "measured": actual_fmt, "pass": actual_fmt == "TIFF"}
                dpi_info = im.info.get("dpi")
                meas_dpi = round(float(dpi_info[0]), 2) if isinstance(dpi_info, tuple) and dpi_info else None
                if req.get("dpi") is not None:
                    req_dpi = float(req["dpi"])
                    checks["dpi"] = {"required": req_dpi, "measured": meas_dpi, "pass": meas_dpi is not None and abs(meas_dpi - req_dpi) <= 1.0}
                if req.get("color_mode") is not None:
                    req_mode = COLOR_MODE_MAP.get(str(req["color_mode"]).strip().lower(), str(req["color_mode"]).upper())
                    checks["color_mode"] = {"required": req_mode, "measured": im.mode, "pass": im.mode == req_mode}
                if req.get("compression") is not None:
                    req_comp = COMPRESSION_MAP.get(str(req["compression"]).strip().lower(), str(req["compression"]).lower())
                    meas_comp = str(im.info.get("compression") or "unknown").lower()
                    checks["compression"] = {"required": req_comp, "measured": meas_comp, "pass": meas_comp == req_comp}
                w_mm = _to_mm(req, "width")
                h_mm = _to_mm(req, "height")
                if w_mm and h_mm and meas_dpi:
                    meas_w_mm = round(im.width / meas_dpi * 25.4, 2)
                    meas_h_mm = round(im.height / meas_dpi * 25.4, 2)
                    tol = 1.5
                    checks["physical_size_mm"] = {
                        "required": [round(w_mm, 2), round(h_mm, 2)],
                        "measured": [meas_w_mm, meas_h_mm],
                        "pass": abs(meas_w_mm - w_mm) <= tol and abs(meas_h_mm - h_mm) <= tol,
                    }
                checks["readable"] = {"required": True, "measured": f"{im.width}x{im.height} px", "pass": im.width > 0 and im.height > 0}
        except Exception as exc:
            checks["readable"] = {"required": True, "measured": str(exc), "pass": False}

    elif fmt_u == "PDF":
        raw = out_file.read_bytes()
        is_pdf = raw.startswith(b"%PDF-")
        checks["format"] = {"required": "PDF", "measured": "PDF" if is_pdf else "invalid", "pass": is_pdf}
        m_box = re.search(rb"/MediaBox\s*\[\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s*\]", raw)
        if m_box:
            w_pt = float(m_box.group(3)) - float(m_box.group(1))
            h_pt = float(m_box.group(4)) - float(m_box.group(2))
            meas_mm = [round(w_pt * 25.4 / 72.0, 2), round(h_pt * 25.4 / 72.0, 2)]
            w_mm, h_mm = _to_mm(req, "width"), _to_mm(req, "height")
            if w_mm and h_mm:
                checks["physical_size_mm"] = {
                    "required": [round(w_mm, 2), round(h_mm, 2)],
                    "measured": meas_mm,
                    "pass": abs(meas_mm[0] - w_mm) <= 5.0 and abs(meas_mm[1] - h_mm) <= 5.0,
                }
        has_fonts = b"/Font" in raw or b"/FontDescriptor" in raw
        checks["vector_fonts_present"] = {"required": True, "measured": has_fonts, "pass": has_fonts}
        checks["readable"] = {"required": True, "measured": f"{len(raw)} bytes", "pass": is_pdf and b"%%EOF" in raw[-256:]}

    elif fmt_u == "EPS":
        raw_txt = out_file.read_text(encoding="latin-1", errors="replace")
        is_eps = raw_txt.startswith("%!PS-Adobe-") and "EPSF" in raw_txt[:120]
        checks["format"] = {"required": "EPS", "measured": "EPS" if is_eps else "invalid", "pass": is_eps}
        m_bb = re.search(r"%%BoundingBox:\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)", raw_txt)
        if m_bb:
            w_pt = float(m_bb.group(3)) - float(m_bb.group(1))
            h_pt = float(m_bb.group(4)) - float(m_bb.group(2))
            meas_mm = [round(w_pt * 25.4 / 72.0, 2), round(h_pt * 25.4 / 72.0, 2)]
            checks["bounding_box_mm"] = {"required": "non-empty", "measured": meas_mm, "pass": w_pt > 0 and h_pt > 0}
        checks["readable"] = {"required": True, "measured": f"{len(raw_txt)} chars", "pass": is_eps and "%%EOF" in raw_txt[-512:]}

    return checks


def run_export(req_path: Path, script_path: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    req = json.loads(req_path.read_text(encoding="utf-8", errors="replace"))
    file_name = str(req.get("file_name") or req.get("filename") or req.get("output_file") or "figure.tiff")
    fmt = str(req.get("format") or Path(file_name).suffix.lstrip(".") or "TIFF").strip().upper()
    if fmt == "TIF":
        fmt = "TIFF"
    dpi = float(req.get("dpi") or 300)

    _configure_matplotlib(req)
    mod = _load_module(script_path)
    if not hasattr(mod, "make_figure"):
        raise RuntimeError(f"{script_path} does not define make_figure()")
    fig = mod.make_figure()
    _enforce_fig_constraints(fig, req)

    out_file = out_dir / file_name
    if fmt == "TIFF":
        _export_tiff(fig, out_file, req, dpi)
    elif fmt in ("PDF", "EPS"):
        _export_vector(fig, out_file, fmt, req, dpi)
    else:
        raise ValueError(f"Unsupported export format: {fmt}")

    checks = _inspect_exported_file(out_file, fmt, req)
    all_pass = bool(checks) and all(bool(c.get("pass")) for c in checks.values())
    preflight = {
        "file_name": file_name,
        "format": fmt,
        "checks": checks,
        "all_pass": all_pass,
    }
    (out_dir / "preflight.json").write_text(json.dumps(preflight, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result_payload = {
        "case_id": req.get("case_id") or "",
        "result": {
            "exported_file": file_name,
            "preflight_file": "preflight.json",
            "all_pass": all_pass,
        },
        "evidence": [f"Exported {file_name} from {script_path.name} and verified real file properties in preflight.json."],
        "status": "success" if all_pass else "partial",
        "uncertainties": [] if all_pass else [k for k, v in checks.items() if not v.get("pass")],
    }
    (out_dir / "result.json").write_text(json.dumps(result_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return preflight


def main() -> int:
    if len(sys.argv) < 4:
        print("Usage: export_artwork.py <requirements.json> <plot_script.py> <output_dir>", file=sys.stderr)
        return 2
    preflight = run_export(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    print(json.dumps(preflight, ensure_ascii=False, indent=2))
    return 0 if preflight["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
