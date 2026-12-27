#!/usr/bin/env python3
"""Offline comprehensive v3 self-test for plotting-g01-series-asset-style-unify."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import inspect_case  # noqa: E402
import build_style_registry  # noqa: E402
import render_series_svg  # noqa: E402
import audit_series  # noqa: E402


def _make_png(path: Path, w: int, h: int, bg=(255, 255, 255), accent=(29, 78, 216)) -> None:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (w, h), bg)
    dr = ImageDraw.Draw(im)
    dr.rectangle([20, 20, w - 20, h - 20], outline=accent, width=4)
    dr.ellipse([w // 3, h // 3, (2 * w) // 3, (2 * h) // 3], fill=accent)
    im.save(path)


def _make_external_asset_svg(path: Path) -> None:
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">\n'
        '  <script>alert("strip me")</script>\n'
        '  <polygon points="20,4 36,34 4,34" fill="#0F766E" stroke="#1E293B" stroke-width="2"/>\n'
        '  <circle cx="20" cy="24" r="5" fill="#FFFFFF"/>\n'
        '</svg>\n',
        encoding="utf-8",
    )


def _write_svg(path: Path, w: int, h: int, color: str = "#1D4ED8", font: str = "Arial, sans-serif", nodes: int = 3) -> None:
    gs = []
    for i in range(nodes):
        x = 40 + i * 180
        gs.append(
            f'  <g class="series-node" data-node-id="N{i+1}" data-asset="cat" data-count="1" data-x="{x}" data-y="100" data-w="140" data-h="70">'
            f'<rect x="{x}" y="100" width="140" height="70" rx="8" fill="#F8FAFC" stroke="{color}" stroke-width="1.6"/>'
            f'<text x="{x+70}" y="140" text-anchor="middle" font-family="{font}" font-size="11" fill="#1E293B">Node {i+1}</text></g>'
        )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
        f'  <defs><marker id="m" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6"><path d="M0 0 L10 5 L0 10 z" fill="#1E293B"/></marker></defs>\n'
        f'  <rect x="0" y="0" width="{w}" height="{h}" fill="#FFFFFF"/>\n'
        + "\n".join(gs) + "\n</svg>\n"
    )
    path.write_text(svg, encoding="utf-8")


def test_series_unification_v3() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp, out, work = td / "input", td / "output", td / "work"
        (inp / "assets").mkdir(parents=True)
        out.mkdir()
        work.mkdir()

        # Real reference style image + source figures + external SVG asset
        _make_png(inp / "ref_style.png", 800, 500, bg=(255, 255, 255), accent=(29, 78, 216))
        _make_png(inp / "fig1.png", 800, 500, bg=(255, 255, 255), accent=(29, 78, 216))
        _make_png(inp / "fig2.png", 800, 500, bg=(255, 255, 255), accent=(15, 118, 110))
        ext_svg = inp / "assets" / "catalyst_icon.svg"
        _make_external_asset_svg(ext_svg)

        (inp / "task.md").write_text("统一 fig1(6节点横图)与 fig2(4节点横图)风格，新增 fig3(3节点双语竖图)，并输出 style_config.json 与 asset_mapping.json。\n", encoding="utf-8")
        case_data = {
            "case_id": "g01-selftest-v3",
            "assets": [
                {"object_name": "Catalyst", "asset_file": "assets/catalyst_icon.svg"},
                {"object_name": "Reactor", "icon_shape": "flask", "color_role": "secondary"},
            ],
            "figures": [
                {"figure_id": "fig1", "role": "anchor", "source_file": "fig1.png", "node_count": 6, "output_svg": "fig1.svg", "output_png": "fig1.png"},
                {"figure_id": "fig2", "role": "unify", "source_file": "fig2.png", "node_count": 4, "output_svg": "fig2.svg", "output_png": "fig2.png"},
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
        assert len(brief["canonical_asset_files"]) == 1
        assert len(brief["reference_style_images"]) == 1
        assert brief["reference_style_images"][0]["sampled_palette"]["bg_hex"] == "#FFFFFF"

        style_cfg, mapping_cfg, prompts = build_style_registry.build_registries(brief)
        assert style_cfg["anchor_figure_id"] == "fig1"
        assert "reference_image_sampled" in style_cfg["style_source"]
        assert "[INPUT_IMAGE_ROLES]" in prompts["fig2"] and "[NEGATIVE_CONSTRAINTS]" in prompts["fig3"]

        style_path, mapping_path = out / "style_config.json", out / "asset_mapping.json"
        style_path.write_text(json.dumps(style_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        mapping_path.write_text(json.dumps(mapping_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        # 3-figure rich SVG spec (6-node auto multi-row + visual count=3 + external SVG + inhibition edge + zone + bilingual portrait)
        series_spec = {
            "figures": [
                {
                    "figure_id": "fig1",
                    "panel_label": "a",
                    "title": "Six-Step Catalytic Workflow (Auto Multi-Row)",
                    "orientation": "landscape",
                    "output_svg": "fig1.svg",
                    "show_legend": True,
                    "zones": [{"label": "Reaction Zone", "node_ids": ["N1", "N2", "N3"], "color_role": "primary"}],
                    "nodes": [
                        {"id": "N1", "label": "Feedstock Prep", "asset": "Catalyst", "count": 3, "color_role": "primary"},
                        {"id": "N2", "label": "Thermal Activation", "asset": "Reactor", "count": 2},
                        {"id": "N3", "label": "Surface Oxidation", "icon": "nanoparticle"},
                        {"id": "N4", "label": "Inhibitor Control", "icon": "molecule", "color_role": "warning_inhibition"},
                        {"id": "N5", "label": "Membrane Sep", "icon": "membrane"},
                        {"id": "N6", "label": "Product Assay", "icon": "microscope", "count": 8},
                    ],
                    "edges": [
                        {"source": "N1", "target": "N2", "kind": "activation", "label": "heat"},
                        {"source": "N2", "target": "N3", "kind": "activation"},
                        {"source": "N4", "target": "N3", "kind": "inhibition", "style": "dashed", "label": "blocks"},
                        {"source": "N3", "target": "N5", "kind": "bidirectional"},
                        {"source": "N5", "target": "N6", "kind": "activation"},
                        {"source": "N6", "target": "N1", "kind": "activation", "style": "dashed", "label": "recycle"},
                    ],
                },
                {
                    "figure_id": "fig2",
                    "panel_label": "b",
                    "title": "Kinetic Mechanism Comparison",
                    "orientation": "landscape",
                    "output_svg": "fig2.svg",
                    "nodes": [
                        {"id": "N1", "label": "Substrate", "icon": "circle"},
                        {"id": "N2", "label": "Catalyst", "asset": "Catalyst", "count": 2},
                        {"id": "N3", "label": "Intermediate", "icon": "diamond"},
                        {"id": "N4", "label": "Product", "icon": "pill"},
                    ],
                    "edges": [
                        {"source": "N1", "target": "N2"},
                        {"source": "N2", "target": "N3"},
                        {"source": "N3", "target": "N4"},
                    ],
                },
                {
                    "figure_id": "fig3",
                    "panel_label": "c",
                    "title": "竖版总结流程 / Portrait Summary",
                    "orientation": "portrait",
                    "output_svg": "fig3.svg",
                    "nodes": [
                        {"id": "N1", "label": "阶段一：催化剂表征与纳米分散", "asset": "Catalyst"},
                        {"id": "N2", "label": "阶段二：反应器内稳定运行验证", "asset": "Reactor"},
                        {"id": "N3", "label": "阶段三：产物选择性评估与循环", "icon": "battery"},
                    ],
                    "edges": [
                        {"source": "N1", "target": "N2"},
                        {"source": "N2", "target": "N3"},
                    ],
                },
            ]
        }
        rrep = render_series_svg.render_series(series_spec, style_cfg, out, mapping_cfg=mapping_cfg)
        assert rrep["count"] == 3
        fig1_xml = (out / "fig1.svg").read_text(encoding="utf-8")
        assert "<script>" not in fig1_xml and "ext-asset-catalyst_icon" in fig1_xml and "series-inhibit" in fig1_xml
        assert "×8" in fig1_xml
        ET.fromstring(fig1_xml)

        for fid, w, h, acc in (("fig1", 800, 500, (29, 78, 216)), ("fig2", 800, 500, (29, 78, 216)), ("fig3", 500, 760, (29, 78, 216))):
            _make_png(out / f"{fid}.png", w, h, bg=(255, 255, 255), accent=acc)

        # CLI audit with --sync-result, --contact-sheet-out & --md-report-out
        brief_path = work / "series_brief.json"
        brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
        cs_path = work / "series_contact_sheet.png"
        md_path = out / "series_consistency_report.md"
        rep_path = work / "series_audit.json"
        proc = subprocess.run([
            sys.executable, str(SCRIPTS / "audit_series.py"),
            "--brief", str(brief_path),
            "--style", str(style_path),
            "--mapping", str(mapping_path),
            "--output-dir", str(out),
            "--report-out", str(rep_path),
            "--contact-sheet-out", str(cs_path),
            "--md-report-out", str(md_path),
            "--sync-result",
        ], capture_output=True, text=True, encoding="utf-8", check=False)
        assert proc.returncode == 0, f"Positive audit failed:\n{proc.stdout}\n{proc.stderr}"
        rep = json.loads(rep_path.read_text(encoding="utf-8"))
        assert rep["passed"] is True and rep["error_count"] == 0
        assert cs_path.is_file() and md_path.is_file() and (out / "result.json").is_file()

        # 5 negative guards
        # (1) Font drift + (2) Orientation flip
        _write_svg(out / "fig3.svg", 760, 500, color="#1D4ED8", font="Times New Roman", nodes=3)
        _make_png(out / "fig3.png", 760, 500, bg=(255, 255, 255))
        b1 = audit_series.audit_series(brief, style_cfg, mapping_cfg, out)
        assert not b1["passed"]
        assert any("Font mismatch" in e for e in b1["errors"])
        assert any("Orientation mismatch" in e for e in b1["errors"])

        # (3) Off-palette chromatic drift + (4) Node count mismatch (expected 3, got 2)
        _write_svg(out / "fig3.svg", 500, 760, color="#FF00AA", font="Arial, sans-serif", nodes=2)
        _make_png(out / "fig3.png", 500, 760, bg=(255, 255, 255))
        b2 = audit_series.audit_series(brief, style_cfg, mapping_cfg, out)
        assert not b2["passed"]
        assert any("Palette mismatch" in e or "Palette drift" in e for e in b2["errors"])
        assert any("Node count mismatch" in e for e in b2["errors"])

        # (5) Severe raster background drift (dark vs white, RGB delta > 75)
        _write_svg(out / "fig3.svg", 500, 760, color="#1D4ED8", font="Arial, sans-serif", nodes=3)
        _make_png(out / "fig3.png", 500, 760, bg=(20, 20, 25), accent=(29, 78, 216))
        b3 = audit_series.audit_series(brief, style_cfg, mapping_cfg, out)
        assert not b3["passed"]
        assert any("Severe raster background drift" in e for e in b3["errors"])

        # (6) Accidental orientation flip vs anchor (fig1 is landscape 800x500; fig3 becomes portrait 500x760 without explicit orientation)
        brief_no_orient = json.loads(json.dumps(brief))
        brief_no_orient["figures"][2].pop("orientation", None)
        _make_png(out / "fig3.png", 500, 760, bg=(255, 255, 255), accent=(29, 78, 216))
        b4 = audit_series.audit_series(brief_no_orient, style_cfg, mapping_cfg, out)
        assert not b4["passed"]
        assert any("orientation flip" in e.lower() for e in b4["errors"])

    print("PASS: plotting-g01-series-asset-style-unify v5 self_test (3-figure SVG/PNG + contact sheet + 6 negative guards)!")


if __name__ == "__main__":
    test_series_unification_v3()
