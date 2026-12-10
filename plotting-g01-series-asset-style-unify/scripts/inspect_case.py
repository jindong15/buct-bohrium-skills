#!/usr/bin/env python3
"""
inspect_case.py — Stdlib-only Harbor parser for plotting-g01-series-asset-style-unify
(challenge-c6011c12). Catalogs series figures, replacement/new figure specs, asset files,
reference style settings, output_contract, and safe environment/resources.yaml info.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


SECRET_KEY_RE = re.compile(r"(api[_-]?key|token|secret|password|credential|auth)", re.I)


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


def _normalize_figures(case_data: Dict[str, Any], input_dir: Path) -> List[Dict[str, Any]]:
    raw = case_data.get("figures") or case_data.get("series_figures") or case_data.get("panels") or []
    out: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for idx, item in enumerate(raw, 1):
            if not isinstance(item, dict):
                continue
            fid = str(item.get("figure_id") or item.get("id") or f"fig{idx:02d}")
            src_rel = str(item.get("source_file") or item.get("input_image") or "")
            src_dims = None
            orient = str(item.get("orientation") or "").lower()
            if src_rel:
                p = input_dir / src_rel
                if p.is_file():
                    src_dims = _img_dims(p)
                    if not orient and src_dims:
                        orient = "landscape" if src_dims[0] >= src_dims[1] else "portrait"
            out.append(
                {
                    "figure_id": fid,
                    "role": str(item.get("role") or ("anchor" if idx == 1 else item.get("action") or "unify")),
                    "source_file": src_rel,
                    "source_dimensions": src_dims,
                    "orientation": orient or "landscape",
                    "node_count": item.get("node_count"),
                    "nodes": item.get("nodes") or [],
                    "objects": item.get("objects") or item.get("required_assets") or [],
                    "output_svg": str(item.get("output_svg") or ""),
                    "output_png": str(item.get("output_png") or item.get("output_file") or ""),
                    "description": str(item.get("description") or item.get("content") or ""),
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
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
            all_images.append(
                {
                    "path": str(p),
                    "rel_path": str(p.relative_to(input_dir)),
                    "sha256": _sha256(p),
                    "dimensions": _img_dims(p),
                }
            )

    return {
        "case_id": case_data.get("case_id") or "",
        "reference_style": case_data.get("style_rules") or case_data.get("reference_style") or case_data.get("style") or {},
        "assets": case_data.get("assets") or case_data.get("asset_mapping") or [],
        "figures": _normalize_figures(case_data, input_dir),
        "output_contract": case_data.get("output_contract") or {},
        "input_files_visual": all_images,
        "resources": _sanitize_resources(res_yaml.read_text(encoding="utf-8", errors="replace")) if res_yaml else {},
        "task_md_excerpt": task_md[:3000],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G01 series unification case safely.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out", default="/app/work/series_brief.json")
    args = parser.parse_args()

    brief = inspect_case(Path(args.input_dir))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote G01 series_brief case_id={brief['case_id']!r} figures={len(brief['figures'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
