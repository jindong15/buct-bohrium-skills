#!/usr/bin/env python3
"""
inspect_case.py (v3) — Rich Harbor parser for plotting-g01-series-asset-style-unify
(challenge-c6011c12 / G01).

Capabilities:
  - Parses case.json/input.json, task.md, and auxiliary .md/.txt/.json spec files.
  - Auto-discovers & classifies visual assets into canonical_asset_files,
    reference_style_images, and source_series_figures.
  - Parses .svg files for dimensions, orientation, text labels, hex colors, fonts & node count.
  - Samples raster .png/.jpg/.jpeg border background RGB/hex & top 5 dominant chromatic
    colors (when PIL is installed) so build_style_registry.py inherits real reference colors.
  - Broadly normalizes existing/replaced/newly-added figures (or synthesizes entries from
    discovered source figures + task.md mentions).
  - Extracts output_contract keys & required output files from case.json and task.md.
  - Reads sanitized environment/resources.yaml without exposing secrets.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


SECRET_KEY_RE = re.compile(r"(api[_-]?key|token|secret|password|credential|auth)", re.I)
HEX_COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}\b")
OUTPUT_FILE_RE = re.compile(r"(/app/output/[A-Za-z0-9_.\-/]+\.(?:svg|png|jpg|jpeg|json|md|pdf))", re.I)
FIG_NAME_RE = re.compile(r"\b(fig(?:ure)?[_-]?\d+[a-z]?\.(?:png|svg|jpg|jpeg))\b", re.I)

ASSET_DIR_HINTS = {"assets", "asset", "icons", "icon", "elements", "sprites", "素材", "图标"}
ASSET_NAME_RE = re.compile(r"(?:^|[_\-/])(asset|icon|symbol|sprite|element|logo|素材|图标)", re.I)
REF_NAME_RE = re.compile(r"(?:^|[_\-/])(ref(?:erence)?|style|anchor|template|baseline|参考|样式|锚点)", re.I)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{max(0, min(255, int(rgb[0]))):02X}{max(0, min(255, int(rgb[1]))):02X}{max(0, min(255, int(rgb[2]))):02X}"


def _is_neutral_rgb(rgb: Tuple[int, int, int]) -> bool:
    return (max(rgb) - min(rgb)) <= 22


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


def _sample_raster_palette(path: Path) -> Dict[str, Any]:
    out: Dict[str, Any] = {"bg_hex": None, "bg_rgb": None, "dominant_colors": []}
    if importlib.util.find_spec("PIL") is None:
        return out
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
        if samples:
            bg_rgb = (
                int(round(sum(c[0] for c in samples) / len(samples))),
                int(round(sum(c[1] for c in samples) / len(samples))),
                int(round(sum(c[2] for c in samples) / len(samples))),
            )
            out["bg_rgb"] = list(bg_rgb)
            out["bg_hex"] = _rgb_to_hex(bg_rgb)
        else:
            bg_rgb = (255, 255, 255)

        small = im.copy()
        small.thumbnail((160, 160))
        counts: Dict[Tuple[int, int, int], int] = {}
        for r, g, b in small.getdata():
            if _is_neutral_rgb((r, g, b)):
                continue
            dist_bg = abs(r - bg_rgb[0]) + abs(g - bg_rgb[1]) + abs(b - bg_rgb[2])
            if dist_bg < 45:
                continue
            qr, qg, qb = (r // 16) * 16 + 8, (g // 16) * 16 + 8, (b // 16) * 16 + 8
            key = (min(255, qr), min(255, qg), min(255, qb))
            counts[key] = counts.get(key, 0) + 1
        top = sorted(counts.items(), key=lambda kv: -kv[1])[:5]
        out["dominant_colors"] = [_rgb_to_hex(k) for k, _ in top]
    except Exception:
        pass
    return out


def _inspect_svg(path: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "dimensions": None,
        "orientation": "landscape",
        "texts": [],
        "colors": [],
        "fonts": [],
        "shape_count": 0,
        "series_node_count": 0,
    }
    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
        root = ET.fromstring(txt)
        w_raw = str(root.attrib.get("width") or "").replace("px", "").strip()
        h_raw = str(root.attrib.get("height") or "").replace("px", "").strip()
        dims: Optional[Tuple[int, int]] = None
        try:
            if w_raw and h_raw:
                dims = (int(float(w_raw)), int(float(h_raw)))
        except ValueError:
            dims = None
        if dims is None and root.attrib.get("viewBox"):
            parts = re.split(r"[\s,]+", root.attrib["viewBox"].strip())
            if len(parts) == 4:
                try:
                    dims = (int(float(parts[2])), int(float(parts[3])))
                except ValueError:
                    dims = None
        if dims:
            info["dimensions"] = list(dims)
            info["orientation"] = "landscape" if dims[0] >= dims[1] else "portrait"

        fonts: Set[str] = set()
        texts: List[str] = []
        shapes = 0
        snodes = 0
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            if tag == "g" and "series-node" in (elem.attrib.get("class") or "").split():
                snodes += 1
            if tag in ("rect", "circle", "ellipse", "polygon", "path"):
                shapes += 1
            if tag in ("text", "tspan") and elem.text and elem.text.strip():
                tval = elem.text.strip()
                if tval not in texts:
                    texts.append(tval)
            ff = elem.attrib.get("font-family")
            if ff:
                fonts.add(ff.split(",")[0].strip().strip("\"'"))
        info["texts"] = texts[:40]
        info["fonts"] = sorted(fonts)
        info["colors"] = sorted({c.upper() for c in HEX_COLOR_RE.findall(txt)})[:20]
        info["shape_count"] = shapes
        info["series_node_count"] = snodes
    except Exception as exc:
        info["error"] = str(exc)
    return info


def _sanitize_resources(raw: str) -> Dict[str, Any]:
    models: List[str] = []
    tools: List[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or ":" not in s:
            continue
        k, v = s.split(":", 1)
        if SECRET_KEY_RE.search(k):
            continue
        val = v.strip().strip("\"'")
        if not val:
            continue
        if "model" in k.lower():
            models.append(val)
        elif any(t in k.lower() for t in ("tool", "cmd", "provider", "script")):
            tools.append(f"{k.strip()}: {val}")
    return {"models": list(dict.fromkeys(models)), "tools": list(dict.fromkeys(tools))}


def _find_resources_yaml(input_dir: Path) -> Optional[Path]:
    for p in (
        input_dir.parent / "environment" / "resources.yaml",
        input_dir / "environment" / "resources.yaml",
        input_dir / "resources.yaml",
        Path("/environment/resources.yaml"),
    ):
        if p.is_file():
            return p
    return None


def _extract_contract_info(case_data: Dict[str, Any], task_md: str) -> Tuple[List[str], List[str]]:
    keys: Set[str] = set()
    req_files: List[str] = []
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "mandatory_fields", "required"):
            if isinstance(oc.get(k), list):
                for x in oc[k]:
                    keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
        for k in ("required_files", "files"):
            if isinstance(oc.get(k), list):
                for x in oc[k]:
                    fp = x["path"] if isinstance(x, dict) and "path" in x else str(x)
                    if fp and fp not in req_files:
                        req_files.append(fp)
    elif isinstance(oc, list):
        for x in oc:
            keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))

    for m in OUTPUT_FILE_RE.finditer(task_md):
        fp = m.group(1)
        if fp not in req_files:
            req_files.append(fp)
    return sorted(keys), req_files


def _referenced_paths_in_obj(obj: Any) -> Set[str]:
    found: Set[str] = set()
    if isinstance(obj, str):
        if any(obj.lower().endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".webp", ".svg")):
            found.add(Path(obj).name.lower())
    elif isinstance(obj, dict):
        for v in obj.values():
            found |= _referenced_paths_in_obj(v)
    elif isinstance(obj, list):
        for it in obj:
            found |= _referenced_paths_in_obj(it)
    return found


def _classify_visual_files(
    all_images: List[Dict[str, Any]], case_data: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    asset_refs = _referenced_paths_in_obj(case_data.get("assets") or case_data.get("asset_mapping") or [])
    ref_refs = _referenced_paths_in_obj(case_data.get("reference_style") or case_data.get("style_rules") or case_data.get("style") or {})
    canonical_assets: List[Dict[str, Any]] = []
    ref_images: List[Dict[str, Any]] = []
    source_figs: List[Dict[str, Any]] = []

    for im in all_images:
        rel_p = Path(im["rel_path"])
        name_low = rel_p.name.lower()
        parts_low = {pt.lower() for pt in rel_p.parts[:-1]}
        if name_low in asset_refs or (parts_low & ASSET_DIR_HINTS) or ASSET_NAME_RE.search(im["rel_path"]):
            canonical_assets.append(im)
        elif name_low in ref_refs or REF_NAME_RE.search(im["rel_path"]):
            ref_images.append(im)
        else:
            source_figs.append(im)
    return canonical_assets, ref_images, source_figs


def _normalize_figures(
    case_data: Dict[str, Any], input_dir: Path, source_figs: List[Dict[str, Any]], task_md: str
) -> List[Dict[str, Any]]:
    raw_entries: List[Tuple[str, Dict[str, Any]]] = []
    for key, default_role in (
        ("figures", ""),
        ("series_figures", ""),
        ("panels", ""),
        ("target_figures", ""),
        ("existing_figures", "unify"),
        ("replaced_figures", "replace"),
        ("new_figures", "new"),
        ("added_figures", "new"),
    ):
        val = case_data.get(key)
        if isinstance(val, list):
            for it in val:
                if isinstance(it, dict):
                    raw_entries.append((default_role, it))

    out: List[Dict[str, Any]] = []
    for idx, (def_role, item) in enumerate(raw_entries, 1):
        fid = str(item.get("figure_id") or item.get("id") or f"fig{idx:02d}")
        src_rel = str(item.get("source_file") or item.get("input_image") or "")
        src_dims = None
        orient = str(item.get("orientation") or "").lower()
        node_count = item.get("node_count")
        if src_rel:
            p = input_dir / src_rel
            if p.is_file():
                if p.suffix.lower() == ".svg":
                    si = _inspect_svg(p)
                    src_dims = tuple(si["dimensions"]) if si.get("dimensions") else None
                    if not orient:
                        orient = si.get("orientation") or ""
                    if node_count is None and si.get("series_node_count"):
                        node_count = si["series_node_count"]
                else:
                    src_dims = _img_dims(p)
                    if not orient and src_dims:
                        orient = "landscape" if src_dims[0] >= src_dims[1] else "portrait"
        role = str(item.get("role") or def_role or ("anchor" if idx == 1 else item.get("action") or "unify"))
        out.append(
            {
                "figure_id": fid,
                "role": role,
                "source_file": src_rel,
                "source_dimensions": list(src_dims) if src_dims else None,
                "orientation": orient or "landscape",
                "node_count": node_count,
                "nodes": item.get("nodes") or [],
                "objects": item.get("objects") or item.get("required_assets") or [],
                "output_svg": str(item.get("output_svg") or ""),
                "output_png": str(item.get("output_png") or item.get("output_file") or ""),
                "description": str(item.get("description") or item.get("content") or ""),
            }
        )

    if not out:
        seen_ids: Set[str] = set()
        for idx, sf in enumerate(source_figs, 1):
            fid = Path(sf["rel_path"]).stem
            if fid in seen_ids:
                fid = f"{fid}_{idx}"
            seen_ids.add(fid)
            dims = sf.get("dimensions")
            orient = sf.get("orientation") or ("landscape" if (not dims or dims[0] >= dims[1]) else "portrait")
            out.append(
                {
                    "figure_id": fid,
                    "role": "anchor" if idx == 1 else "unify",
                    "source_file": sf["rel_path"],
                    "source_dimensions": dims,
                    "orientation": orient,
                    "node_count": sf.get("svg_info", {}).get("series_node_count") or None,
                    "nodes": [],
                    "objects": [],
                    "output_svg": f"{fid}.svg" if sf["rel_path"].lower().endswith(".svg") else "",
                    "output_png": f"{fid}.png",
                    "description": "",
                }
            )
        for m in FIG_NAME_RE.finditer(task_md):
            fn = m.group(1)
            fid = Path(fn).stem
            if fid not in seen_ids:
                seen_ids.add(fid)
                out.append(
                    {
                        "figure_id": fid,
                        "role": "new",
                        "source_file": "",
                        "source_dimensions": None,
                        "orientation": "landscape",
                        "node_count": None,
                        "nodes": [],
                        "objects": [],
                        "output_svg": fn if fn.lower().endswith(".svg") else "",
                        "output_png": fn if fn.lower().endswith((".png", ".jpg", ".jpeg")) else "",
                        "description": f"Synthesized from task.md mention: {fn}",
                    }
                )
    return out


def inspect_case(input_dir: Path, case_path: Optional[Path] = None, task_path: Optional[Path] = None) -> Dict[str, Any]:
    case_file = case_path or (input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json")
    task_file = task_path or (input_dir / "task.md")
    case_data = json.loads(case_file.read_text(encoding="utf-8", errors="replace")) if case_file.is_file() else {}
    task_md = task_file.read_text(encoding="utf-8", errors="replace") if task_file.is_file() else ""
    res_yaml = _find_resources_yaml(input_dir)

    all_images: List[Dict[str, Any]] = []
    aux_texts: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        sfx = p.suffix.lower()
        rel = str(p.relative_to(input_dir))
        if sfx in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
            entry: Dict[str, Any] = {
                "path": str(p.resolve()),
                "rel_path": rel,
                "sha256": _sha256(p),
                "dimensions": None,
                "orientation": None,
            }
            if sfx == ".svg":
                si = _inspect_svg(p)
                entry["dimensions"] = si.get("dimensions")
                entry["orientation"] = si.get("orientation")
                entry["svg_info"] = si
            else:
                dims = _img_dims(p)
                entry["dimensions"] = list(dims) if dims else None
                if dims:
                    entry["orientation"] = "landscape" if dims[0] >= dims[1] else "portrait"
                if sfx in {".png", ".jpg", ".jpeg"}:
                    entry["sampled_palette"] = _sample_raster_palette(p)
            all_images.append(entry)
        elif sfx in {".md", ".txt", ".json"} and p.name.lower() not in {"case.json", "input.json", "task.md"}:
            txt = p.read_text(encoding="utf-8", errors="replace")
            aux_texts.append({"rel_path": rel, "char_count": len(txt), "preview": txt[:1500]})

    canonical_asset_files, reference_style_images, source_series_figures = _classify_visual_files(all_images, case_data)
    figures = _normalize_figures(case_data, input_dir, source_series_figures, task_md)
    contract_keys, required_output_files = _extract_contract_info(case_data, task_md)

    return {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "reference_style": case_data.get("style_rules") or case_data.get("reference_style") or case_data.get("style") or {},
        "assets": case_data.get("assets") or case_data.get("asset_mapping") or [],
        "figures": figures,
        "canonical_asset_files": canonical_asset_files,
        "reference_style_images": reference_style_images,
        "source_series_figures": source_series_figures,
        "aux_spec_files": aux_texts,
        "output_contract": case_data.get("output_contract") or {},
        "contract_keys": contract_keys,
        "required_output_files": required_output_files,
        "input_files_visual": all_images,
        "resources": _sanitize_resources(res_yaml.read_text(encoding="utf-8", errors="replace")) if res_yaml else {},
        "task_md_excerpt": task_md[:3500],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G01 series unification case safely (v3).")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out", default="/app/work/series_brief.json")
    args = parser.parse_args()

    brief = inspect_case(Path(args.input_dir))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Wrote G01 v3 series_brief case_id={brief['case_id']!r} figures={len(brief['figures'])} "
        f"assets={len(brief['canonical_asset_files'])} refs={len(brief['reference_style_images'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
