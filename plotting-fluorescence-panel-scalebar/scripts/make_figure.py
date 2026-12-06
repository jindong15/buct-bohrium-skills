#!/usr/bin/env python3
"""
make_figure.py — Multi-channel 16-bit TIFF fluorescence microscopy panel
assembler, unified-range pseudocolor/Merge compositor, and physical scale-bar
renderer for challenge-b4718418.

Usage:
    python3 make_figure.py <input_dir> <output_dir>
"""

from __future__ import annotations

import base64
import html
import io
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageSequence


CHANNEL_COLORS: Dict[str, Tuple[int, int, int]] = {
    "dapi": (0, 120, 255),
    "hoechst": (0, 120, 255),
    "blue": (0, 120, 255),
    "gfp": (0, 255, 0),
    "fitc": (0, 255, 0),
    "alexa488": (0, 255, 0),
    "green": (0, 255, 0),
    "rfp": (255, 0, 0),
    "mcherry": (255, 0, 0),
    "tritc": (255, 0, 0),
    "red": (255, 0, 0),
    "cy5": (255, 0, 255),
    "magenta": (255, 0, 255),
    "cyan": (0, 255, 255),
    "yellow": (255, 255, 0),
    "gray": (255, 255, 255),
    "brightfield": (255, 255, 255),
}


def _parse_rgb(c: Any, ch_name: str) -> Tuple[int, int, int]:
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        vals = [float(x) for x in c[:3]]
        if max(vals) <= 1.0:
            return (int(vals[0] * 255), int(vals[1] * 255), int(vals[2] * 255))
        return (int(vals[0]), int(vals[1]), int(vals[2]))
    s = str(c or "").strip().lower()
    if s.startswith("#") and len(s) == 7:
        return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
    if s in CHANNEL_COLORS:
        return CHANNEL_COLORS[s]
    cn = ch_name.lower()
    for k, rgb in CHANNEL_COLORS.items():
        if k in cn:
            return rgb
    return (0, 255, 0)


def _parse_ome_xml(desc: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not desc:
        return out
    m_px = re.search(r'PhysicalSizeX\s*=\s*"([0-9.eE+-]+)"', desc)
    m_unit = re.search(r'PhysicalSizeXUnit\s*=\s*"([^"]+)"', desc)
    if m_px:
        val = float(m_px.group(1))
        unit = (m_unit.group(1) if m_unit else "um").lower()
        if "nm" in unit:
            val /= 1000.0
        elif "mm" in unit:
            val *= 1000.0
        out["pixel_size_um"] = val
    ch_names = re.findall(r'<Channel[^>]*Name\s*=\s*"([^"]+)"', desc)
    if ch_names:
        out["channels"] = ch_names
    return out


def _load_tiff_pages(tif_path: Path) -> Tuple[List[Image.Image], Dict[str, Any]]:
    pages: List[Image.Image] = []
    meta: Dict[str, Any] = {}
    with Image.open(tif_path) as im:
        desc = str(im.tag_v2.get(270) or im.info.get("description") or "") if hasattr(im, "tag_v2") else ""
        meta.update(_parse_ome_xml(desc))
        meta["bit_depth"] = 16 if "16" in str(im.mode) else 8
        for frame in ImageSequence.Iterator(im):
            pages.append(frame.copy())
    return pages, meta


def _page_minmax(im: Image.Image) -> Tuple[int, int]:
    ext = im.getextrema()
    if isinstance(ext, tuple) and len(ext) == 2 and isinstance(ext[0], (int, float)):
        return int(ext[0]), int(ext[1])
    return 0, 65535


def _colorize_page(im: Image.Image, vmin: float, vmax: float, rgb: Tuple[int, int, int]) -> Image.Image:
    w, h = im.size
    src = list(im.getdata())
    span = max(1.0, float(vmax - vmin))
    r_c, g_c, b_c = rgb
    out_pixels = []
    for val in src:
        v = float(val[0] if isinstance(val, tuple) else val)
        f = max(0.0, min(1.0, (v - vmin) / span))
        out_pixels.append((int(f * r_c), int(f * g_c), int(f * b_c)))
    out_im = Image.new("RGB", (w, h))
    out_im.putdata(out_pixels)
    return out_im


def _merge_rgb(images: List[Image.Image]) -> Image.Image:
    if not images:
        return Image.new("RGB", (64, 64))
    w, h = images[0].size
    datas = [list(im.getdata()) for im in images]
    merged = []
    for idx in range(w * h):
        r = min(255, sum(d[idx][0] for d in datas))
        g = min(255, sum(d[idx][1] for d in datas))
        b = min(255, sum(d[idx][2] for d in datas))
        merged.append((r, g, b))
    out_im = Image.new("RGB", (w, h))
    out_im.putdata(merged)
    return out_im


def run_fluorescence(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    fig_cfg_p = next((p for p in files if p.name.lower() in ("figure.json", "config.json", "input.json")), None)
    cfg = json.loads(fig_cfg_p.read_text(encoding="utf-8", errors="replace")) if fig_cfg_p else {}

    tifs = [p for p in files if p.suffix.lower() in (".tif", ".tiff")]
    if not tifs:
        raise FileNotFoundError(f"No TIFF files found in {input_dir}")

    # Load samples
    samples_cfg = cfg.get("samples") or []
    sample_records: List[Dict[str, Any]] = []
    if samples_cfg:
        for sc in samples_cfg:
            fname = sc.get("file") or sc.get("tiff") or ""
            tp = next((p for p in tifs if p.name == fname or str(p).endswith(fname)), tifs[0])
            side_p = tp.with_suffix(".json")
            side_meta = json.loads(side_p.read_text(encoding="utf-8", errors="replace")) if side_p.is_file() else {}
            pages, ome = _load_tiff_pages(tp)
            px_um = float(sc.get("pixel_size_um") or side_meta.get("pixel_size_um") or cfg.get("pixel_size_um") or ome.get("pixel_size_um") or 0.5)
            sample_records.append({
                "name": sc.get("name") or tp.stem,
                "file": tp.name,
                "pages": pages,
                "pixel_size_um": px_um,
                "bit_depth": ome.get("bit_depth", 16),
                "ome_channels": ome.get("channels") or side_meta.get("channels"),
            })
    else:
        for tp in tifs:
            side_p = tp.with_suffix(".json")
            side_meta = json.loads(side_p.read_text(encoding="utf-8", errors="replace")) if side_p.is_file() else {}
            pages, ome = _load_tiff_pages(tp)
            px_um = float(side_meta.get("pixel_size_um") or cfg.get("pixel_size_um") or ome.get("pixel_size_um") or 0.5)
            sample_records.append({
                "name": tp.stem,
                "file": tp.name,
                "pages": pages,
                "pixel_size_um": px_um,
                "bit_depth": ome.get("bit_depth", 16),
                "ome_channels": ome.get("channels") or side_meta.get("channels"),
            })

    # Resolve channels & colors
    n_ch = min(len(sr["pages"]) for sr in sample_records)
    raw_chs = cfg.get("channels") or sample_records[0].get("ome_channels") or [f"Channel_{i + 1}" for i in range(n_ch)]
    ch_names: List[str] = []
    ch_colors: Dict[str, Tuple[int, int, int]] = {}
    cfg_colors = cfg.get("channel_colors") or {}
    for i in range(n_ch):
        item = raw_chs[i] if i < len(raw_chs) else f"Channel_{i + 1}"
        if isinstance(item, dict):
            cname = str(item.get("name") or f"Channel_{i + 1}")
            rgb = _parse_rgb(item.get("color") or cfg_colors.get(cname), cname)
        else:
            cname = str(item)
            rgb = _parse_rgb(cfg_colors.get(cname), cname)
        ch_names.append(cname)
        ch_colors[cname] = rgb

    # Compute UNIFIED display_range [vmin, vmax] per channel across ALL samples
    cfg_ranges = cfg.get("display_ranges") or {}
    display_ranges: Dict[str, List[float]] = {}
    for ci, cname in enumerate(ch_names):
        if cname in cfg_ranges and len(cfg_ranges[cname]) >= 2:
            display_ranges[cname] = [float(cfg_ranges[cname][0]), float(cfg_ranges[cname][1])]
        else:
            mins, maxs = [], []
            for sr in sample_records:
                lo, hi = _page_minmax(sr["pages"][ci])
                mins.append(lo)
                maxs.append(hi)
            vmin = float(min(mins))
            vmax = float(max(maxs))
            if vmax <= vmin:
                vmax = vmin + 1.0
            display_ranges[cname] = [vmin, vmax]

    include_merge = bool(cfg.get("include_merge", True))
    scale_bar_um = float(cfg.get("scale_bar_um") or 20.0)
    cols = ch_names + (["Merge"] if include_merge else [])

    # Render panel bitmaps (preserving exact aspect ratio!) + compose 300 dpi PNG & SVG
    panel_w_disp = 240
    margin_l, margin_t, gap = 110, 48, 14
    sample_h_disp = max(80, int(round(panel_w_disp * sample_records[0]["pages"][0].height / max(1, sample_records[0]["pages"][0].width))))

    total_w = margin_l + len(cols) * (panel_w_disp + gap) + 20
    total_h = margin_t + len(sample_records) * (sample_h_disp + gap) + 20

    svg_elems = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" viewBox="0 0 {total_w} {total_h}">',
        f'  <rect x="0" y="0" width="{total_w}" height="{total_h}" fill="#ffffff"/>',
    ]
    for ci, cname in enumerate(cols):
        cx = margin_l + ci * (panel_w_disp + gap) + panel_w_disp / 2.0
        svg_elems.append(f'  <text x="{cx:.1f}" y="30" text-anchor="middle" font-family="Arial, sans-serif" font-size="14" font-weight="bold" fill="#111111">{html.escape(cname)}</text>')

    # High-res 300 dpi canvas for PNG/PDF
    png_scale = 2
    canvas = Image.new("RGB", (total_w * png_scale, total_h * png_scale), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    sample_infos: List[Dict[str, Any]] = []
    for ri, sr in enumerate(sample_records):
        ry = margin_t + ri * (sample_h_disp + gap)
        svg_elems.append(f'  <text x="{margin_l - 12}" y="{ry + sample_h_disp / 2.0:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="13" font-weight="bold" fill="#111111">{html.escape(sr["name"])}</text>')

        colored_native: List[Image.Image] = []
        for ci, cname in enumerate(ch_names):
            vmin, vmax = display_ranges[cname]
            cim = _colorize_page(sr["pages"][ci], vmin, vmax, ch_colors[cname])
            colored_native.append(cim)

        panels_native = list(colored_native)
        if include_merge:
            panels_native.append(_merge_rgb(colored_native))

        nat_w, nat_h = sr["pages"][0].size
        sb_px_native = scale_bar_um / max(1e-9, sr["pixel_size_um"])
        sb_len_disp = max(6.0, sb_px_native * (panel_w_disp / max(1.0, float(nat_w))))

        sample_infos.append({
            "sample": sr["name"],
            "file": sr["file"],
            "image_size_px": [nat_w, nat_h],
            "pixel_size_um": sr["pixel_size_um"],
            "bit_depth": sr["bit_depth"],
            "scale_bar_um": scale_bar_um,
            "scale_bar_px_native": round(sb_px_native, 3),
        })

        for ci, pim in enumerate(panels_native):
            px_x = margin_l + ci * (panel_w_disp + gap)
            # Embed full-FOV native-aspect PNG in SVG
            buf = io.BytesIO()
            pim.save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            svg_elems.append(f'  <image x="{px_x}" y="{ry}" width="{panel_w_disp}" height="{sample_h_disp}" href="data:image/png;base64,{b64}"/>')
            # Draw scale bar on bottom-right of panel in SVG (editable vector + text)
            sb_x2 = px_x + panel_w_disp - 12
            sb_x1 = sb_x2 - sb_len_disp
            sb_y = ry + sample_h_disp - 12
            svg_elems.append(f'  <line x1="{sb_x1:.1f}" y1="{sb_y}" x2="{sb_x2:.1f}" y2="{sb_y}" stroke="#ffffff" stroke-width="3"/>')
            svg_elems.append(f'  <text x="{(sb_x1 + sb_x2) / 2:.1f}" y="{sb_y - 5}" text-anchor="middle" font-family="Arial, sans-serif" font-size="10" fill="#ffffff">{scale_bar_um:g} µm</text>')

            # Paste into 300 dpi PNG canvas
            resized = pim.resize((panel_w_disp * png_scale, sample_h_disp * png_scale), Image.Resampling.BICUBIC if hasattr(Image, "Resampling") else Image.BICUBIC)
            canvas.paste(resized, (px_x * png_scale, ry * png_scale))
            draw.line([(int(sb_x1 * png_scale), int(sb_y * png_scale)), (int(sb_x2 * png_scale), int(sb_y * png_scale))], fill=(255, 255, 255), width=6)

    svg_elems.append("</svg>")
    (out_dir / "figure.svg").write_text("\n".join(svg_elems) + "\n", encoding="utf-8")
    canvas.save(str(out_dir / "figure.png"), format="PNG", dpi=(300, 300))
    canvas.save(str(out_dir / "figure.pdf"), format="PDF", resolution=300.0)

    fig_info = {
        "case_id": cfg.get("case_id") or "",
        "channels": ch_names,
        "display_ranges": display_ranges,
        "scale_bar_um": scale_bar_um,
        "samples": sample_infos,
    }
    (out_dir / "figure_info.json").write_text(json.dumps(fig_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    res = {
        "case_id": cfg.get("case_id") or "",
        "result": {
            "svg_file": "figure.svg",
            "pdf_file": "figure.pdf",
            "png_file": "figure.png",
            "info_file": "figure_info.json",
            "channels": ch_names,
            "display_ranges": display_ranges,
        },
        "evidence": [f"Assembled {len(sample_records)} samples x {len(cols)} panels with unified channel display_ranges and {scale_bar_um} um scale bars."],
        "status": "success",
        "uncertainties": [],
    }
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return res


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: make_figure.py <input_dir> <output_dir>", file=sys.stderr)
        return 2
    res = run_fluorescence(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
