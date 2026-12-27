#!/usr/bin/env python3
"""
build_style_registry.py (v3) — Builds data-driven style_config.json,
asset_mapping.json, and multimodal Anchor-First per-figure prompts for
plotting-g01-series-asset-style-unify (challenge-c6011c12 / G01).

Priority merge for Style Bible:
  explicit case.json style_rules > reference_style_image sampled palette > DEFAULT_STYLE_TOKENS
Supports incremental Figure N+1 generation via --add-figure-json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


BUILTIN_ICONS = [
    "circle", "hexagon", "diamond", "pill", "flask", "box", "cell",
    "dna", "molecule", "membrane", "microscope", "catalyst", "battery", "nanoparticle",
]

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
    "allowed_extra_neutral_colors": ["#000000", "#FFFFFF", "#F8FAFC", "#F1F5F9", "#E2E8F0", "#CBD5E1", "#64748B", "#475569", "#334155", "#1E293B"],
    "typography": {
        "font_family": "Arial, Helvetica, Noto Sans CJK SC, sans-serif",
        "title_pt": 15,
        "node_label_pt": 11,
        "caption_pt": 9.5,
        "legend_pt": 9.5,
    },
    "strokes_and_geometry": {
        "node_stroke_width_px": 1.6,
        "arrow_stroke_width_px": 1.8,
        "node_corner_radius_px": 8,
        "icon_finish": "flat-clean scientific vector with uniform crisp outlines and zero 3D photorealism drift",
    },
}


def _infer_icon_shape(obj_name: str, explicit_icon: str = "") -> str:
    if explicit_icon and explicit_icon.lower() in BUILTIN_ICONS:
        return explicit_icon.lower()
    low = obj_name.lower()
    rules = (
        (("catalyst", "catal", "催化"), "catalyst"),
        (("battery", "cell_ev", "anode", "cathode", "电池", "电极"), "battery"),
        (("nano", "particle", "quantum", "dot", "纳米"), "nanoparticle"),
        (("dna", "rna", "gene", "helix", "plasmid", "基因"), "dna"),
        (("cell", "macrophage", "neuron", "bacter", "细胞"), "cell"),
        (("membrane", "bilayer", "lipid", "膜"), "membrane"),
        (("microscop", "scope", "imaging", "显微"), "microscope"),
        (("mol", "ligand", "compound", "drug", "分子", "药物"), "molecule"),
        (("flask", "reactor", "beaker", "solvent", "反应", "烧瓶"), "flask"),
        (("module", "unit", "device", "box", "模块", "装置"), "box"),
        (("stage", "phase", "step", "pill", "步骤"), "pill"),
        (("decision", "gate", "switch", "判别"), "diamond"),
    )
    for kws, icon in rules:
        if any(k in low for k in kws):
            return icon
    return "hexagon"


def _sample_ref_palette(brief: Dict[str, Any]) -> Dict[str, str]:
    sampled: Dict[str, str] = {}
    ref_imgs = brief.get("reference_style_images") or []
    cand_list = list(ref_imgs) if ref_imgs else list(brief.get("source_series_figures") or [])
    for im in cand_list:
        sp = im.get("sampled_palette") or {}
        if sp.get("bg_hex") and "background" not in sampled:
            sampled["background"] = sp["bg_hex"]
        dom = [c for c in (sp.get("dominant_colors") or []) if isinstance(c, str) and c.startswith("#")]
        if dom:
            role_order = ("primary", "secondary", "accent", "warning_inhibition")
            for idx, col in enumerate(dom[:4]):
                rk = role_order[idx]
                if rk not in sampled:
                    sampled[rk] = col
        if "primary" in sampled:
            break
        si = im.get("svg_info") or {}
        svg_cols = [c for c in (si.get("colors") or []) if c.upper() not in ("#FFFFFF", "#000000", "#F8FAFC", "#F1F5F9")]
        if svg_cols:
            for idx, col in enumerate(svg_cols[:3]):
                rk = ("primary", "secondary", "accent")[idx]
                if rk not in sampled:
                    sampled[rk] = col
            break
    return sampled


def _merge_style(ref: Dict[str, Any], sampled: Dict[str, str]) -> Tuple[Dict[str, Any], str]:
    merged = json.loads(json.dumps(DEFAULT_STYLE_TOKENS))
    source_tag = "default_tokens"
    if sampled:
        merged["palette"].update(sampled)
        source_tag = "reference_image_sampled+defaults"
    if isinstance(ref, dict) and ref:
        for sec in ("palette", "typography", "strokes_and_geometry"):
            if isinstance(ref.get(sec), dict):
                merged[sec].update(ref[sec])
        for k, v in ref.items():
            if k not in merged:
                merged[k] = v
        source_tag = "explicit_case_rules+sampled+defaults" if sampled else "explicit_case_rules+defaults"
    return merged, source_tag


def _build_asset_mapping(brief: Dict[str, Any]) -> Dict[str, Any]:
    raw_assets = brief.get("assets") or []
    asset_entries: List[Dict[str, Any]] = []
    seen_names: set = set()
    seen_files: set = set()
    role_cycle = ("primary", "secondary", "accent")

    # Lookup absolute paths for discovered canonical asset files by rel_path or basename
    file_path_by_rel: Dict[str, str] = {}
    file_path_by_name: Dict[str, str] = {}
    for af in brief.get("canonical_asset_files") or []:
        rel = str(af.get("rel_path") or "").replace("\\", "/").lower()
        abs_p = str(af.get("path") or "")
        if rel and abs_p:
            file_path_by_rel[rel] = abs_p
            file_path_by_name[Path(rel).name.lower()] = abs_p

    def _attach_abs_path(entry: Dict[str, Any]) -> None:
        afile = str(entry.get("asset_file") or "").replace("\\", "/").lower()
        if not afile:
            return
        seen_files.add(Path(afile).name.lower())
        if not entry.get("asset_path"):
            resolved = file_path_by_rel.get(afile) or file_path_by_name.get(Path(afile).name.lower())
            if resolved:
                entry["asset_path"] = resolved

    if isinstance(raw_assets, dict):
        for idx, (obj_name, val) in enumerate(raw_assets.items()):
            entry = dict(val) if isinstance(val, dict) else {"asset_file": str(val)}
            entry.setdefault("object_name", obj_name)
            entry.setdefault("icon_shape", _infer_icon_shape(obj_name, str(entry.get("icon_shape") or entry.get("icon") or "")))
            entry.setdefault("color_role", role_cycle[idx % len(role_cycle)])
            _attach_abs_path(entry)
            asset_entries.append(entry)
            seen_names.add(str(entry["object_name"]).lower())
    elif isinstance(raw_assets, list):
        for idx, item in enumerate(raw_assets):
            if not isinstance(item, dict):
                continue
            entry = dict(item)
            oname = str(entry.get("object_name") or entry.get("name") or f"asset_{idx + 1}")
            entry["object_name"] = oname
            entry.setdefault("icon_shape", _infer_icon_shape(oname, str(entry.get("icon_shape") or entry.get("icon") or "")))
            entry.setdefault("color_role", role_cycle[idx % len(role_cycle)])
            _attach_abs_path(entry)
            asset_entries.append(entry)
            seen_names.add(oname.lower())

    # Register any discovered canonical_asset_files not already referenced in case.json
    for af in brief.get("canonical_asset_files") or []:
        rel = str(af.get("rel_path") or "")
        stem = Path(rel).stem
        bname = Path(rel).name.lower()
        if stem.lower() not in seen_names and bname not in seen_files:
            idx = len(asset_entries)
            asset_entries.append(
                {
                    "object_name": stem,
                    "asset_file": rel,
                    "asset_path": af.get("path"),
                    "icon_shape": _infer_icon_shape(stem),
                    "color_role": role_cycle[idx % len(role_cycle)],
                }
            )
            seen_names.add(stem.lower())
            seen_files.add(bname)

    per_figure: Dict[str, Any] = {}
    for fig in brief.get("figures") or []:
        per_figure[fig["figure_id"]] = {
            "role": fig["role"],
            "orientation": fig["orientation"],
            "expected_node_count": fig.get("node_count"),
            "source_file": fig.get("source_file") or "",
            "output_svg": fig.get("output_svg") or "",
            "output_png": fig.get("output_png") or "",
            "objects": fig.get("objects") or [],
        }

    return {
        "case_id": brief.get("case_id") or "",
        "canonical_assets": asset_entries,
        "per_figure_manifest": per_figure,
        "reuse_instructions": (
            "For any newly added or replaced figure (N+1), resolve every object through canonical_assets "
            "(matching asset_file / icon_shape / color_role) and enforce exact required object counts verbatim."
        ),
    }


def _render_figure_prompt(fig: Dict[str, Any], style_cfg: Dict[str, Any], mapping_cfg: Dict[str, Any], anchor_id: str) -> str:
    pal = style_cfg.get("palette") or {}
    typo = style_cfg.get("typography") or {}
    geom = style_cfg.get("strokes_and_geometry") or {}
    is_anchor = fig["figure_id"] == anchor_id

    lines = [
        f"Unify scientific figure `{fig['figure_id']}` (role={fig.get('role', 'unify')}) using the locked Series Style Bible and Asset Mapping.",
        "",
        "[INPUT_IMAGE_ROLES]",
        (
            f"- Image 1 (Source Content): `{fig.get('source_file') or 'NEW_FIGURE_FROM_SPEC'}` — lock scientific pathways, node count, labels, and orientation."
            if is_anchor
            else f"- Image 1 (Anchor Style Reference): confirmed `{anchor_id}` output — copy its EXACT drawing finish, color saturation, line weights, arrow style, background brightness, and font hierarchy."
        ),
    ]
    if not is_anchor and fig.get("source_file"):
        lines.append(f"- Image 2 (Source Content Layout): `{fig['source_file']}` — preserve 100% of original scientific relationships, nodes, and orientation.")
    if mapping_cfg.get("canonical_assets"):
        lines.append("- Images 3..K (Canonical Object Assets): reuse exact silhouettes/icons listed in [ASSIGNED_ASSETS_AND_EXACT_COUNTS] without altering geometry.")

    lines += [
        "",
        "[STYLE_BIBLE_LOCK]",
        f"- Palette: {json.dumps(pal, ensure_ascii=False)}",
        f"- Typography: {json.dumps(typo, ensure_ascii=False)}",
        f"- Geometry/Strokes: {json.dumps(geom, ensure_ascii=False)}",
        f"- Style source: {style_cfg.get('style_source', 'locked')}",
        "- MANDATORY ANCHOR LOCK: match the confirmed Anchor Figure's background hex/brightness, line weights, icon rendering finish, corner radii, and font family verbatim.",
        "",
        "[CONTENT_AND_ORIENTATION_LOCK]",
        f"- Target orientation: {fig.get('orientation', 'landscape')} (MUST NOT flip landscape <-> portrait).",
        f"- Expected node count: {fig.get('node_count') if fig.get('node_count') is not None else 'preserve 100% of original nodes'}.",
        f"- Scientific description: {fig.get('description') or 'Preserve all original scientific pathways, labels, units, and causal arrows unchanged.'}",
        "",
        "[ASSIGNED_ASSETS_AND_EXACT_COUNTS]",
    ]
    if fig.get("objects"):
        for obj in fig["objects"]:
            lines.append(f"- {json.dumps(obj, ensure_ascii=False)}")
    else:
        for asset in mapping_cfg.get("canonical_assets") or []:
            lines.append(f"- {json.dumps(asset, ensure_ascii=False)}")

    lines += [
        "",
        "[NEGATIVE_CONSTRAINTS]",
        "- Do NOT drop, merge, or invent scientific nodes or arrows.",
        "- Do NOT flip canvas orientation (landscape vs portrait).",
        "- Do NOT change background brightness/tint compared to the confirmed Anchor Figure.",
        "- Do NOT introduce garbled labels, mixed font families, or inconsistent icon finishes (e.g., 3D glossy mixed with flat vector).",
        "- Do NOT drift canvas background tint (e.g., pure white turning dark or cream compared to the Anchor Figure).",
        "- Do NOT substitute off-palette chromatic colors for roles already defined in style_config.json.",
    ]
    return "\n".join(lines) + "\n"


def build_registries(brief: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, str]]:
    sampled = _sample_ref_palette(brief)
    style_tokens, source_tag = _merge_style(brief.get("reference_style") or {}, sampled)
    figures = brief.get("figures") or []
    anchor_id = next(
        (f["figure_id"] for f in figures if "anchor" in str(f.get("role", "")).lower()),
        figures[0]["figure_id"] if figures else "fig01",
    )

    style_cfg = {
        "case_id": brief.get("case_id") or "",
        "schema_version": "2.0",
        "style_source": source_tag,
        "anchor_figure_id": anchor_id,
        **style_tokens,
        "reuse_protocol": {
            "pass_1": f"Generate and inspect Anchor Figure ({anchor_id}) first; confirm palette, background tone, line weights, and typography.",
            "pass_2": "Pass [confirmed Anchor + style_config.json + asset_mapping.json + assigned assets] to every remaining/replaced/new figure.",
            "incremental_add": "Use build_style_registry.py --add-figure-json <fig.json> to register and prompt Figure N+1 without changing Anchor style.",
        },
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
    parser = argparse.ArgumentParser(description="Generate reusable style_config.json, asset_mapping.json & prompts (v3).")
    parser.add_argument("--brief", default="/app/work/series_brief.json")
    parser.add_argument("--style-out", default="/app/output/style_config.json")
    parser.add_argument("--mapping-out", default="/app/output/asset_mapping.json")
    parser.add_argument("--prompts-dir", default="/app/work/figure_prompts")
    parser.add_argument("--add-figure-json", default=None, help="Incrementally add/prompt Figure N+1 using existing registries.")
    args = parser.parse_args()

    style_path = Path(args.style_out)
    mapping_path = Path(args.mapping_out)
    pdir = Path(args.prompts_dir)
    pdir.mkdir(parents=True, exist_ok=True)

    if args.add_figure_json:
        style_cfg = json.loads(style_path.read_text(encoding="utf-8", errors="replace"))
        mapping_cfg = json.loads(mapping_path.read_text(encoding="utf-8", errors="replace"))
        new_fig = json.loads(Path(args.add_figure_json).read_text(encoding="utf-8", errors="replace"))
        fid = str(new_fig.get("figure_id") or "fig_new")
        mapping_cfg.setdefault("per_figure_manifest", {})[fid] = {
            "role": new_fig.get("role") or "new",
            "orientation": new_fig.get("orientation") or "landscape",
            "expected_node_count": new_fig.get("node_count"),
            "source_file": new_fig.get("source_file") or "",
            "output_svg": new_fig.get("output_svg") or "",
            "output_png": new_fig.get("output_png") or "",
            "objects": new_fig.get("objects") or [],
        }
        mapping_path.write_text(json.dumps(mapping_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        ptxt = _render_figure_prompt(new_fig, style_cfg, mapping_cfg, style_cfg.get("anchor_figure_id", "fig01"))
        (pdir / f"{fid}_prompt.txt").write_text(ptxt, encoding="utf-8")
        print(f"Incrementally added figure {fid!r} inheriting anchor={style_cfg.get('anchor_figure_id')!r}")
        return 0

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8", errors="replace"))
    style_cfg, mapping_cfg, prompts = build_registries(brief)

    style_path.parent.mkdir(parents=True, exist_ok=True)
    style_path.write_text(json.dumps(style_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    mapping_path.parent.mkdir(parents=True, exist_ok=True)
    mapping_path.write_text(json.dumps(mapping_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for fid, txt in prompts.items():
        (pdir / f"{fid}_prompt.txt").write_text(txt, encoding="utf-8")

    print(
        f"Built G01 v3 style_config & asset_mapping (source={style_cfg['style_source']}, "
        f"anchor={style_cfg['anchor_figure_id']}, figures={len(prompts)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
