#!/usr/bin/env python3
"""
audit_series.py (v3) — Comprehensive cross-series visual style, asset, overlap,
node-count, raster-palette, contact-sheet & contract auditor for G01 (challenge-c6011c12).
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
from typing import Any, Dict, List, Optional, Set, Tuple


HEX_COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}\b")


def _hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    h = hx.strip().lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)) if len(h) == 6 else (0, 0, 0)


def _is_neutral_hex(hx: str) -> bool:
    r, g, b = _hex_to_rgb(hx)
    return (max(r, g, b) - min(r, g, b)) <= 22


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


def _raster_metrics(path: Path) -> Optional[Dict[str, Any]]:
    if importlib.util.find_spec("PIL") is None:
        return None
    try:
        from PIL import Image  # type: ignore

        im = Image.open(path).convert("RGB")
        w, h = im.size
        px = im.load()
        samples: List[Tuple[int, int, int]] = []
        for x in range(0, w, max(1, w // 25)):
            samples.append(px[x, min(2, h - 1)])
            samples.append(px[x, max(0, h - 3)])
        for y in range(0, h, max(1, h // 25)):
            samples.append(px[min(2, w - 1), y])
            samples.append(px[max(0, w - 3), y])
        bg_rgb = (
            sum(c[0] for c in samples) / max(1, len(samples)),
            sum(c[1] for c in samples) / max(1, len(samples)),
            sum(c[2] for c in samples) / max(1, len(samples)),
        )
        ext = im.convert("L").getextrema()
        is_blank = bool(ext and (ext[1] - ext[0]) < 8)

        # Coarse 12-hue chromatic histogram for cross-series palette similarity
        small = im.copy()
        small.thumbnail((128, 128))
        hsv_img = small.convert("HSV")
        bins = [0.0] * 12
        for hv, sv, vv in hsv_img.getdata():
            if sv >= 45 and vv >= 40:
                bins[min(11, int(hv * 12 / 256))] += 1.0
        return {
            "dimensions": [w, h],
            "bg_rgb": bg_rgb,
            "is_blank": is_blank,
            "hue_hist": bins,
        }
    except Exception:
        return None


def _cosine_sim(a: List[float], b: List[float]) -> Optional[float]:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return None
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def _boxes_overlap(b1: Tuple[float, float, float, float], b2: Tuple[float, float, float, float], tol: float = 2.0) -> bool:
    x1, y1, w1, h1 = b1
    x2, y2, w2, h2 = b2
    return (min(x1 + w1, x2 + w2) - max(x1, x2)) > tol and (min(y1 + h1, y2 + h2) - max(y1, y2)) > tol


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
    if dims is None and root.attrib.get("viewBox"):
        pts = re.split(r"[\s,]+", root.attrib["viewBox"].strip())
        if len(pts) == 4:
            try:
                dims = (int(float(pts[2])), int(float(pts[3])))
            except ValueError:
                pass

    fonts: Set[str] = set()
    has_defs = False
    node_boxes: List[Tuple[str, Tuple[float, float, float, float]]] = []
    series_node_count = 0
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag == "defs":
            has_defs = True
        ff = elem.attrib.get("font-family")
        if ff:
            fonts.add(ff.split(",")[0].strip().strip("\"'").lower())
        if tag == "g" and "series-node" in (elem.attrib.get("class") or "").split():
            series_node_count += 1
            nid = elem.attrib.get("data-node-id") or f"node_{series_node_count}"
            try:
                node_boxes.append((nid, (float(elem.attrib["data-x"]), float(elem.attrib["data-y"]), float(elem.attrib["data-w"]), float(elem.attrib["data-h"]))))
            except (KeyError, ValueError):
                pass

    colors = {c.lower() for c in HEX_COLOR_RE.findall(txt)}
    has_image = any(elem.tag.lower().endswith("image") for elem in root.iter())
    return {
        "dimensions": dims,
        "fonts": sorted(fonts),
        "colors": sorted(colors),
        "has_embedded_raster": has_image,
        "has_defs": has_defs,
        "series_node_count": series_node_count,
        "node_boxes": node_boxes,
    }


def _build_contact_sheet(png_files: List[Path], out_path: Path, bg_map: Dict[str, Tuple[float, float, float]]) -> Optional[str]:
    if not png_files or importlib.util.find_spec("PIL") is None:
        return None
    try:
        from PIL import Image, ImageDraw  # type: ignore

        thumb_w, thumb_h = 340, 260
        pad, label_h = 20, 48
        cols = min(3, len(png_files))
        rows = math.ceil(len(png_files) / cols)
        canvas = Image.new("RGB", (cols * (thumb_w + pad) + pad, rows * (thumb_h + label_h + pad) + pad), (244, 246, 250))
        dr = ImageDraw.Draw(canvas)
        for i, pp in enumerate(png_files):
            r, c = i // cols, i % cols
            x0 = pad + c * (thumb_w + pad)
            y0 = pad + r * (thumb_h + label_h + pad)
            im = Image.open(pp).convert("RGB")
            orig_w, orig_h = im.size
            orient = "L" if orig_w >= orig_h else "P"
            im.thumbnail((thumb_w - 8, thumb_h - 8))
            dr.rectangle([x0, y0, x0 + thumb_w, y0 + thumb_h], fill=(255, 255, 255), outline=(148, 163, 184), width=1)
            canvas.paste(im, (x0 + (thumb_w - im.size[0]) // 2, y0 + (thumb_h - im.size[1]) // 2))
            bg = bg_map.get(pp.name, (255, 255, 255))
            dr.rectangle([x0, y0 + thumb_h + 6, x0 + 18, y0 + thumb_h + 24], fill=(int(bg[0]), int(bg[1]), int(bg[2])), outline=(30, 41, 59))
            dr.text((x0 + 24, y0 + thumb_h + 6), f"{pp.name} ({orig_w}x{orig_h} {orient})", fill=(30, 41, 59))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_path)
        return str(out_path)
    except Exception:
        return None


def _sync_result_json(
    res_path: Path, brief: Dict[str, Any], style_path: Path, mapping_path: Path, rep: Dict[str, Any], output_dir: Path
) -> None:
    res: Dict[str, Any] = {}
    if res_path.is_file():
        try:
            res = json.loads(res_path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            res = {}

    manifest = []
    for fig in brief.get("figures") or []:
        files = [fn for fn in (fig.get("output_svg"), fig.get("output_png")) if fn and (output_dir / fn).is_file()]
        manifest.append(
            {
                "figure_id": fig.get("figure_id"),
                "role": fig.get("role"),
                "orientation": fig.get("orientation"),
                "expected_node_count": fig.get("node_count"),
                "output_files": files,
            }
        )

    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    updates: Dict[str, Any] = {
        "case_id": res.get("case_id") or brief.get("case_id") or "",
        "status": res.get("status") or ("success" if rep["passed"] else "partial"),
        "style_config_path": style_path.name if style_path.parent == output_dir else str(style_path),
        "asset_mapping_path": mapping_path.name if mapping_path.parent == output_dir else str(mapping_path),
        "series_manifest": manifest,
        "audit_summary": {
            "passed": rep["passed"],
            "error_count": rep["error_count"],
            "warning_count": rep["warning_count"],
            "svg_count": rep["svg_count"],
            "raster_count": rep["raster_count"],
            "contact_sheet": rep.get("contact_sheet"),
        },
    }
    # Merge-safe sync: preserve custom agent-authored keys while populating missing contract keys
    for k, v in updates.items():
        if k not in res or res[k] is None or res[k] == "":
            res[k] = v
    if not res.get("evidence") and not res.get("sources"):
        res["evidence"] = [
            f"Audited {rep['svg_count']} SVG(s) and {rep['raster_count']} raster figure(s) against locked style_config.json and asset_mapping.json."
        ]
    if "uncertainties" not in res and "uncertainty" not in res:
        res["uncertainties"] = list(rep.get("warnings") or [])
    if "result" not in res:
        res["result"] = {"series_figures": [m["figure_id"] for m in manifest], "style_config_path": updates["style_config_path"], "asset_mapping_path": updates["asset_mapping_path"]}
    elif isinstance(inner, dict):
        for k in ("series_figures", "style_config_path", "asset_mapping_path", "series_manifest"):
            if k in (brief.get("contract_keys") or []) and k not in inner:
                inner[k] = updates.get(k, [m["figure_id"] for m in manifest])
        res["result"] = inner

    res_path.parent.mkdir(parents=True, exist_ok=True)
    res_path.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_md_report(md_path: Path, brief: Dict[str, Any], rep: Dict[str, Any]) -> None:
    lines = [
        f"# G01 Series Consistency Audit Report (`{brief.get('case_id', '')}`)",
        "",
        "## 1. Summary",
        f"- Status: `passed={rep['passed']}` | `errors={rep['error_count']}` | `warnings={rep['warning_count']}`",
        f"- Deliverables: `svgs={rep['svg_count']}`, `rasters={rep['raster_count']}`, `contact_sheet={rep.get('contact_sheet')}`",
        f"- SVG Font Families Seen: `{rep.get('svg_fonts_seen', [])}`",
        "",
        "## 2. Per-Figure Checks",
    ]
    for pf in rep.get("per_figure_checks") or []:
        lines.append(
            f"- `{pf['figure_id']}` (role=`{pf['role']}`, orient=`{pf['orientation']}`, "
            f"expected_nodes=`{pf['expected_node_count']}`, svg_nodes=`{pf.get('svg_node_count')}`)"
        )
    if rep.get("errors"):
        lines += ["", "## 3. Errors", *(f"- {e}" for e in rep["errors"])]
    if rep.get("warnings"):
        lines += ["", "## 4. Warnings", *(f"- {w}" for w in rep["warnings"])]
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def audit_series(
    brief: Dict[str, Any],
    style_cfg: Dict[str, Any],
    mapping_cfg: Dict[str, Any],
    output_dir: Path,
    contact_sheet_out: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not style_cfg.get("palette") or not style_cfg.get("typography"):
        errors.append("style_config is missing palette or typography tokens.")
    if "per_figure_manifest" not in mapping_cfg:
        errors.append("asset_mapping is missing per_figure_manifest.")

    expected_pal = {str(v).lower() for v in (style_cfg.get("palette") or {}).values() if isinstance(v, str) and v.startswith("#")}
    allowed_neutrals = {str(v).lower() for v in (style_cfg.get("allowed_extra_neutral_colors") or [])}
    expected_font = str((style_cfg.get("typography") or {}).get("font_family") or "").split(",")[0].strip().strip("\"'").lower()

    svg_files = sorted(output_dir.rglob("*.svg"))
    png_files = sorted(
        p for p in output_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}
        and (contact_sheet_out is None or p.resolve() != contact_sheet_out.resolve())
    )
    if not svg_files and not png_files:
        errors.append("No unified figure files (.svg/.png/.jpg) found in output directory.")

    all_svg_fonts: Set[str] = set()
    svg_info_by_name: Dict[str, Dict[str, Any]] = {}
    for sp in svg_files:
        try:
            sm = _svg_metrics(sp)
            svg_info_by_name[sp.name] = sm
        except Exception as exc:
            errors.append(f"Invalid SVG XML in {sp.name}: {exc}")
            continue
        all_svg_fonts.update(sm["fonts"])
        if sm["has_embedded_raster"]:
            warnings.append(f"SVG {sp.name} contains embedded <image> raster element.")
        if not sm["has_defs"]:
            warnings.append(f"SVG {sp.name} lacks shared <defs> block.")
        if expected_font and sm["fonts"] and expected_font not in sm["fonts"]:
            errors.append(f"Font mismatch in {sp.name}: expected {expected_font!r}, found {sm['fonts']}")

        # Palette compliance ratio (chromatic colors)
        if expected_pal and sm["colors"]:
            if not any(c in expected_pal for c in sm["colors"]):
                errors.append(f"Palette mismatch in {sp.name}: zero colors match style_config palette {sorted(expected_pal)}")
            else:
                chrom = [c for c in sm["colors"] if not _is_neutral_hex(c) and c not in allowed_neutrals]
                off_pal = [c for c in chrom if c not in expected_pal]
                if chrom and (len(off_pal) / len(chrom)) > 0.35:
                    errors.append(
                        f"Palette drift in {sp.name}: {len(off_pal)}/{len(chrom)} chromatic colors off-palette ({sorted(off_pal)})."
                    )

        # 2D node-box overlap check
        boxes = sm.get("node_boxes") or []
        for i in range(len(boxes)):
            n1, b1 = boxes[i]
            for j in range(i + 1, len(boxes)):
                n2, b2 = boxes[j]
                if _boxes_overlap(b1, b2):
                    errors.append(f"SVG {sp.name}: 2D node-box overlap between {n1!r} and {n2!r}.")

    if len(all_svg_fonts) > 1:
        errors.append(f"Cross-series SVG font-family inconsistency: {sorted(all_svg_fonts)}")

    # Raster checks: size/blank, border RGB delta, coarse chromatic hue-histogram similarity
    bg_map: Dict[str, Tuple[float, float, float]] = {}
    rm_list: List[Tuple[str, Dict[str, Any]]] = []
    for pp in png_files:
        rm = _raster_metrics(pp)
        if rm is not None:
            rm_list.append((pp.name, rm))
            bg_map[pp.name] = rm["bg_rgb"]
            w, h = rm["dimensions"]
            if w < 120 or h < 120:
                warnings.append(f"Raster {pp.name} is small ({w}x{h} < 120px).")
            if rm["is_blank"]:
                errors.append(f"Raster {pp.name} appears nearly blank/uniform.")
    if len(rm_list) >= 2:
        anchor_name, anchor_rm = rm_list[0]
        aw, ah = anchor_rm["dimensions"]
        anchor_orient = "landscape" if aw >= ah else "portrait"
        exp_anchor_orient = str((style_cfg.get("orientation") or "")).lower()
        for fname, rm in rm_list[1:]:
            rw, rh = rm["dimensions"]
            r_orient = "landscape" if rw >= rh else "portrait"
            if exp_anchor_orient in ("landscape", "portrait") and r_orient != exp_anchor_orient:
                errors.append(f"Orientation mismatch vs style_config on {fname}: expected {exp_anchor_orient}, got {rw}x{rh} ({r_orient}).")
            elif not any(str(f.get("output_png") or "") == fname and str(f.get("orientation") or "").lower() in ("landscape", "portrait") for f in (brief.get("figures") or [])) and r_orient != anchor_orient:
                errors.append(f"Accidental orientation flip on {fname} vs anchor {anchor_name}: anchor={aw}x{ah} ({anchor_orient}), got {rw}x{rh} ({r_orient}).")
            dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(anchor_rm["bg_rgb"], rm["bg_rgb"])))
            if dist > 75.0:
                errors.append(f"Severe raster background drift on {fname} vs {anchor_name}: RGB delta={dist:.1f} (> 75).")
            elif dist > 30.0:
                warnings.append(f"Moderate raster background drift on {fname} vs {anchor_name}: RGB delta={dist:.1f} (> 30).")
            hsim = _cosine_sim(anchor_rm["hue_hist"], rm["hue_hist"])
            if hsim is not None and hsim < 0.45:
                warnings.append(f"Low chromatic histogram similarity on {fname} vs {anchor_name}: cosine={hsim:.2f} (< 0.45).")

    # Per-figure orientation, aspect drift & node count parity
    per_fig_checks: List[Dict[str, Any]] = []
    for fig in brief.get("figures") or []:
        fid = str(fig.get("figure_id") or "")
        exp_orient = str(fig.get("orientation") or "").lower()
        exp_nodes = fig.get("node_count")
        src_dims = fig.get("source_dimensions")
        svg_nc = None
        for key in ("output_png", "output_svg"):
            fn = fig.get(key)
            if not fn:
                continue
            p = output_dir / fn
            if not p.is_file():
                errors.append(f"Declared figure deliverable missing: {fn}")
                continue
            if p.suffix.lower() == ".svg":
                sm = svg_info_by_name.get(p.name) or _svg_metrics(p)
                dims = sm.get("dimensions")
                if sm.get("series_node_count", 0) > 0:
                    svg_nc = sm["series_node_count"]
                    if isinstance(exp_nodes, int) and svg_nc != exp_nodes:
                        errors.append(f"Node count mismatch on {p.name}: expected {exp_nodes}, rendered {svg_nc}.")
            else:
                dims = _raster_dims(p)
            if dims:
                w, h = dims
                if exp_orient == "landscape" and h > w:
                    errors.append(f"Orientation mismatch on {p.name}: expected landscape, got {w}x{h}")
                elif exp_orient == "portrait" and w > h:
                    errors.append(f"Orientation mismatch on {p.name}: expected portrait, got {w}x{h}")
                if src_dims and len(src_dims) == 2 and src_dims[1] > 0 and h > 0:
                    sr = src_dims[0] / src_dims[1]
                    rr = w / h
                    if abs(rr - sr) / max(1e-6, sr) > 0.25:
                        warnings.append(f"Aspect ratio drift on {p.name}: source={sr:.2f}, output={rr:.2f} (>25%).")
        per_fig_checks.append(
            {
                "figure_id": fid,
                "role": fig.get("role"),
                "orientation": exp_orient,
                "expected_node_count": exp_nodes,
                "svg_node_count": svg_nc,
            }
        )

    cs_path = _build_contact_sheet(png_files, contact_sheet_out, bg_map) if contact_sheet_out else None

    # Validate result.json
    res_path = output_dir / "result.json"
    if not res_path.is_file():
        errors.append("Missing required /app/output/result.json.")
    else:
        try:
            result_obj = json.loads(res_path.read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in result.json: {exc}")
            result_obj = {}
        if result_obj:
            expected_cid = str(brief.get("case_id") or "").strip()
            if expected_cid and str(result_obj.get("case_id") or "").strip() != expected_cid:
                errors.append(f"case_id mismatch: expected {expected_cid!r}, got {result_obj.get('case_id')!r}")
            for f in ("case_id", "status"):
                if f not in result_obj:
                    errors.append(f"result.json missing unified field: {f}")
            if "evidence" not in result_obj and "sources" not in result_obj:
                errors.append("result.json missing provenance field ('evidence' or 'sources').")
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

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "svg_count": len(svg_files),
        "raster_count": len(png_files),
        "svg_fonts_seen": sorted(all_svg_fonts),
        "per_figure_checks": per_fig_checks,
        "contact_sheet": cs_path,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit G01 series unification outputs and registries (v3).")
    parser.add_argument("--brief", default="/app/work/series_brief.json")
    parser.add_argument("--style", default="/app/output/style_config.json")
    parser.add_argument("--mapping", default="/app/output/asset_mapping.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--report-out", default="/app/work/series_audit.json")
    parser.add_argument("--contact-sheet-out", default="/app/work/series_contact_sheet.png")
    parser.add_argument("--md-report-out", default=None)
    parser.add_argument("--sync-result", action="store_true")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8", errors="replace"))
    style_p, mapping_p, out_dir = Path(args.style), Path(args.mapping), Path(args.output_dir)
    style_cfg = json.loads(style_p.read_text(encoding="utf-8", errors="replace")) if style_p.is_file() else {}
    mapping_cfg = json.loads(mapping_p.read_text(encoding="utf-8", errors="replace")) if mapping_p.is_file() else {}
    cs_out = Path(args.contact_sheet_out) if args.contact_sheet_out else None

    report = audit_series(brief, style_cfg, mapping_cfg, out_dir, contact_sheet_out=cs_out)
    if args.sync_result:
        _sync_result_json(out_dir / "result.json", brief, style_p, mapping_p, report, out_dir)
        report = audit_series(brief, style_cfg, mapping_cfg, out_dir, contact_sheet_out=cs_out)

    Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.md_report_out:
        _write_md_report(Path(args.md_report_out), brief, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
