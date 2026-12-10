#!/usr/bin/env python3
"""
build_style_registry.py — Builds reusable style_config.json, asset_mapping.json,
and Anchor-First locked per-figure prompts for plotting-g01-series-asset-style-unify
(challenge-c6011c12).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple


DEFAULT_STYLE_TOKENS: Dict[str, Any] = {
    "palette": {
        "primary": "#1D4ED8",
        "secondary": "#0F766E",
        "accent": "#D97706",
        "warning_inhibition": "#B91C1C",
        "neutral_stroke": "#1E293B",
        "panel_fill": "#F8FAFC",
        "background": "#FFFFFF",
    },
    "typography": {
        "font_family": "Arial, Helvetica, Noto Sans CJK SC, sans-serif",
        "title_pt": 14,
        "node_label_pt": 11,
        "caption_pt": 9.5,
    },
    "strokes_and_geometry": {
        "node_stroke_width_px": 1.6,
        "arrow_stroke_width_px": 1.8,
        "node_corner_radius_px": 8,
        "icon_finish": "flat-clean scientific vector with subtle uniform shading",
    },
}


def _merge_style(ref: Dict[str, Any]) -> Dict[str, Any]:
    merged = json.loads(json.dumps(DEFAULT_STYLE_TOKENS))
    if isinstance(ref, dict):
        for sec in ("palette", "typography", "strokes_and_geometry"):
            if isinstance(ref.get(sec), dict):
                merged[sec].update(ref[sec])
        for k, v in ref.items():
            if k not in merged:
                merged[k] = v
    return merged


def _build_asset_mapping(brief: Dict[str, Any]) -> Dict[str, Any]:
    raw_assets = brief.get("assets") or []
    asset_entries: List[Dict[str, Any]] = []
    if isinstance(raw_assets, dict):
        for obj_name, val in raw_assets.items():
            if isinstance(val, dict):
                entry = dict(val)
                entry.setdefault("object_name", obj_name)
                asset_entries.append(entry)
            else:
                asset_entries.append({"object_name": obj_name, "asset_file": str(val)})
    elif isinstance(raw_assets, list):
        for item in raw_assets:
            if isinstance(item, dict):
                asset_entries.append(dict(item))

    per_figure: Dict[str, Any] = {}
    for fig in brief.get("figures") or []:
        per_figure[fig["figure_id"]] = {
            "role": fig["role"],
            "orientation": fig["orientation"],
            "expected_node_count": fig.get("node_count"),
            "objects": fig.get("objects") or [],
        }

    return {
        "case_id": brief.get("case_id") or "",
        "canonical_assets": asset_entries,
        "per_figure_manifest": per_figure,
        "reuse_instructions": "For any newly added or replaced figure, resolve each object through canonical_assets and enforce exact object counts.",
    }


def _render_figure_prompt(fig: Dict[str, Any], style_cfg: Dict[str, Any], mapping_cfg: Dict[str, Any], anchor_id: str) -> str:
    pal = style_cfg.get("palette") or {}
    typo = style_cfg.get("typography") or {}
    geom = style_cfg.get("strokes_and_geometry") or {}
    is_anchor = fig["figure_id"] == anchor_id

    lines = [
        f"Unify scientific figure {fig['figure_id']} (role={fig['role']}) strictly following the Series Style Bible and Asset Mapping.",
        "",
        "[STYLE_BIBLE_LOCK]",
        f"- Palette: {json.dumps(pal, ensure_ascii=False)}",
        f"- Typography: {json.dumps(typo, ensure_ascii=False)}",
        f"- Geometry/Strokes: {json.dumps(geom, ensure_ascii=False)}",
        "- Anchor reference rule: "
        + (
            "THIS IS THE SERIES ANCHOR FIGURE; set the exact canonical visual baseline."
            if is_anchor
            else f"Match confirmed Anchor Figure ({anchor_id}) identically in icon drawing style, palette saturation, line weight, arrow style, and font hierarchy."
        ),
        "",
        "[CONTENT_AND_ORIENTATION_LOCK]",
        f"- Target orientation: {fig.get('orientation', 'landscape')} (MUST match original aspect direction).",
        f"- Expected node count: {fig.get('node_count') if fig.get('node_count') is not None else 'preserve 100% of original nodes'}.",
        f"- Scientific content: {fig.get('description') or 'Preserve all original scientific pathways, labels, and relationships unchanged.'}",
        "",
        "[ASSIGNED_ASSETS_AND_COUNTS]",
    ]
    if fig.get("objects"):
        for obj in fig["objects"]:
            lines.append(f"- {json.dumps(obj, ensure_ascii=False)}")
    else:
        lines.append(f"- Canonical registry: {json.dumps(mapping_cfg['canonical_assets'], ensure_ascii=False)}")
    return "\n".join(lines) + "\n"


def build_registries(brief: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, str]]:
    style_tokens = _merge_style(brief.get("reference_style") or {})
    figures = brief.get("figures") or []
    anchor_id = next((f["figure_id"] for f in figures if "anchor" in str(f.get("role", "")).lower()), figures[0]["figure_id"] if figures else "fig01")

    style_cfg = {
        "case_id": brief.get("case_id") or "",
        "schema_version": "1.0",
        "anchor_figure_id": anchor_id,
        **style_tokens,
        "reusable_prompt_header": (
            f"Palette={json.dumps(style_tokens['palette'], ensure_ascii=False)}; "
            f"Font={style_tokens['typography'].get('font_family')}; "
            f"Stroke={style_tokens['strokes_and_geometry'].get('node_stroke_width_px')}px"
        ),
    }
    mapping_cfg = _build_asset_mapping(brief)

    prompts: Dict[str, str] = {}
    for fig in figures:
        prompts[fig["figure_id"]] = _render_figure_prompt(fig, style_cfg, mapping_cfg, anchor_id)
    return style_cfg, mapping_cfg, prompts


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate reusable style_config.json, asset_mapping.json & figure prompts.")
    parser.add_argument("--brief", default="/app/work/series_brief.json")
    parser.add_argument("--style-out", default="/app/output/style_config.json")
    parser.add_argument("--mapping-out", default="/app/output/asset_mapping.json")
    parser.add_argument("--prompts-dir", default="/app/work/figure_prompts")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8", errors="replace"))
    style_cfg, mapping_cfg, prompts = build_registries(brief)

    Path(args.style_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.style_out).write_text(json.dumps(style_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path(args.mapping_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.mapping_out).write_text(json.dumps(mapping_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    pdir = Path(args.prompts_dir)
    pdir.mkdir(parents=True, exist_ok=True)
    for fid, txt in prompts.items():
        (pdir / f"{fid}_prompt.txt").write_text(txt, encoding="utf-8")

    print(f"Built G01 style_config & asset_mapping (anchor={style_cfg['anchor_figure_id']}, figures={len(prompts)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
