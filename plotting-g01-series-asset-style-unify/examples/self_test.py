#!/usr/bin/env python3
"""
self_test.py — Self-contained verification for plotting-g01-series-asset-style-unify.
Tests a 3-figure series (anchor landscape + existing landscape + newly added portrait)
with SVG + PNG outputs, reusable registries, and mismatch error detection.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import inspect_case  # noqa: E402
import build_style_registry  # noqa: E402
import render_series_svg  # noqa: E402
import audit_series  # noqa: E402


def _make_png(path: Path, w: int, h: int) -> None:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([16, 16, w - 16, h - 16], outline=(30, 41, 59), width=2)
    im.save(path)


def _make_svg(path: Path, w: int, h: int, color: str = "#1D4ED8", font: str = "Arial, sans-serif") -> None:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
        f'  <rect x="0" y="0" width="{w}" height="{h}" fill="#FFFFFF"/>\n'
        f'  <rect x="40" y="40" width="120" height="50" rx="8" fill="#F8FAFC" stroke="{color}" stroke-width="1.6"/>\n'
        f'  <text x="100" y="70" text-anchor="middle" font-family="{font}" font-size="11" fill="#1E293B">Catalyst</text>\n'
        f'</svg>\n'
    )
    path.write_text(svg, encoding="utf-8")


def test_series_unification() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp, out = td / "input", td / "output"
        inp.mkdir()
        out.mkdir()

        _make_png(inp / "fig1.png", 800, 500)
        _make_png(inp / "fig2.png", 800, 500)
        (inp / "task.md").write_text("统一 fig1、fig2 风格，并按同样风格新增 fig3 竖版概览图。\n", encoding="utf-8")
        case_data = {
            "case_id": "g01-selftest-04",
            "style_rules": {
                "palette": {"primary": "#1D4ED8", "secondary": "#0F766E", "neutral_stroke": "#1E293B", "background": "#FFFFFF"},
                "typography": {"font_family": "Arial, sans-serif", "title_pt": 14},
            },
            "assets": [
                {"object_name": "Catalyst", "asset_file": "assets/cat_icon.svg"},
                {"object_name": "Reactor", "asset_file": "assets/reactor_icon.svg"},
            ],
            "figures": [
                {"figure_id": "fig1", "role": "anchor", "source_file": "fig1.png", "node_count": 4, "output_svg": "fig1.svg", "output_png": "fig1.png"},
                {"figure_id": "fig2", "role": "unify", "source_file": "fig2.png", "node_count": 5, "output_svg": "fig2.svg", "output_png": "fig2.png"},
                {"figure_id": "fig3", "role": "new", "orientation": "portrait", "node_count": 3, "output_svg": "fig3.svg", "output_png": "fig3.png"},
            ],
            "output_contract": {
                "required_files": ["fig1.svg", "fig1.png", "fig2.svg", "fig2.png", "fig3.svg", "fig3.png", "style_config.json", "asset_mapping.json"],
                "required_fields": ["series_figures", "style_config_path", "asset_mapping_path"],
            },
        }
        (inp / "case.json").write_text(json.dumps(case_data, ensure_ascii=False, indent=2), encoding="utf-8")

        brief = inspect_case.inspect_case(inp)
        assert len(brief["figures"]) == 3
        style_cfg, mapping_cfg, prompts = build_style_registry.build_registries(brief)
        assert style_cfg["anchor_figure_id"] == "fig1"
        assert "fig3" in prompts and "Anchor Figure (fig1)" in prompts["fig3"]

        (out / "style_config.json").write_text(json.dumps(style_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "asset_mapping.json").write_text(json.dumps(mapping_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        # Render modular <defs> SVGs via render_series_svg.py + matching PNG previews
        series_spec = {
            "figures": [
                {
                    "figure_id": "fig1",
                    "title": "Synthesis Overview",
                    "orientation": "landscape",
                    "output_svg": "fig1.svg",
                    "nodes": [{"id": "N1", "label": "Catalyst", "icon": "hexagon", "count": 2}, {"id": "N2", "label": "Reactor", "icon": "flask"}],
                    "edges": [{"source": "N1", "target": "N2"}],
                },
                {
                    "figure_id": "fig2",
                    "title": "Kinetic Mechanism",
                    "orientation": "landscape",
                    "output_svg": "fig2.svg",
                    "nodes": [{"id": "N1", "label": "Feed", "icon": "circle"}, {"id": "N2", "label": "Product", "icon": "diamond"}],
                    "edges": [{"source": "N1", "target": "N2"}],
                },
                {
                    "figure_id": "fig3",
                    "title": "Portrait Summary",
                    "orientation": "portrait",
                    "output_svg": "fig3.svg",
                    "nodes": [{"id": "N1", "label": "Stage 1", "icon": "pill"}, {"id": "N2", "label": "Stage 2", "icon": "box"}],
                    "edges": [{"source": "N1", "target": "N2"}],
                },
            ]
        }
        rrep = render_series_svg.render_series(series_spec, style_cfg, out)
        assert rrep["count"] == 3
        for fid, w, h in (("fig1", 800, 500), ("fig2", 800, 500), ("fig3", 500, 760)):
            _make_png(out / f"{fid}.png", w, h)

        good_res = {
            "case_id": "g01-selftest-04",
            "result": {
                "series_figures": ["fig1.svg", "fig2.svg", "fig3.svg"],
                "style_config_path": "style_config.json",
                "asset_mapping_path": "asset_mapping.json",
            },
            "evidence": ["Anchor-first style applied uniformly across 3 figures; SVG+PNG + reusable registries validated."],
            "status": "success",
            "uncertainties": [],
        }
        (out / "result.json").write_text(json.dumps(good_res, ensure_ascii=False, indent=2), encoding="utf-8")
        rep = audit_series.audit_series(brief, style_cfg, mapping_cfg, out)
        assert rep["passed"], f"Expected pass, got {rep}"

        # Negative test: font drift + wrong orientation on fig3
        _make_svg(out / "fig3.svg", 760, 500, color="#1D4ED8", font="Times New Roman")
        _make_png(out / "fig3.png", 760, 500)
        bad_rep = audit_series.audit_series(brief, style_cfg, mapping_cfg, out)
        assert not bad_rep["passed"]
        assert any("Font mismatch" in e for e in bad_rep["errors"])
        assert any("Orientation mismatch" in e for e in bad_rep["errors"])

    print("PASS: plotting-g01-series-asset-style-unify self_test verified style registry, SVG+PNG coherence & orientation.")


if __name__ == "__main__":
    test_series_unification()
