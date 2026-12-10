#!/usr/bin/env python3
"""
self_test.py — Self-contained verification for plotting-g02-diagram-arrow-relayout.
Tests a 6-node horizontal-to-vertical reflow with 1 reversed-arrow fix, 1 inhibition
edge (-|), and 1 dashed feedback cycle, plus wrong-orientation detection.
"""

from __future__ import annotations

import json
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import inspect_case  # noqa: E402
import plan_topology  # noqa: E402
import validate_output  # noqa: E402


def _make_png(path: Path, w: int, h: int) -> None:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([20, 20, w - 20, h - 20], outline=(30, 41, 59), width=2)
    im.save(path)


def test_arrow_fix_and_vertical_reflow() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp, out = td / "input", td / "output"
        inp.mkdir()
        out.mkdir()

        _make_png(inp / "diagram_horizontal.png", 960, 540)
        (inp / "task.md").write_text("将横向通路图重排为竖版，修正 E02 箭头方向，保留全部 6 个节点。\n", encoding="utf-8")
        case_data = {
            "case_id": "g02-selftest-03",
            "target_layout": "vertical",
            "nodes": [
                {"id": "Ligand", "label": "Extracellular Ligand"},
                {"id": "Receptor", "label": "Membrane Receptor"},
                {"id": "KinaseA", "label": "Kinase A"},
                {"id": "InhibitorX", "label": "Inhibitor X"},
                {"id": "TF", "label": "Transcription Factor"},
                {"id": "TargetGene", "label": "Target Gene"},
            ],
            "edges": [
                {"id": "E01", "source": "Ligand", "target": "Receptor", "type": "activation"},
                {"id": "E02", "source": "Receptor", "target": "KinaseA", "type": "activation", "is_correction": True, "fix_note": "Reverse from KinaseA->Receptor to Receptor->KinaseA"},
                {"id": "E03", "source": "InhibitorX", "target": "KinaseA", "type": "inhibition"},
                {"id": "E04", "source": "KinaseA", "target": "TF", "type": "activation"},
                {"id": "E05", "source": "TF", "target": "TargetGene", "type": "activation"},
                {"id": "E06", "source": "TargetGene", "target": "InhibitorX", "type": "feedback", "style": "dashed", "label": "negative feedback"},
            ],
            "output_contract": {
                "required_files": ["diagram_vertical.png"],
                "required_fields": ["output_diagram", "verified_edges"],
            },
        }
        (inp / "case.json").write_text(json.dumps(case_data, ensure_ascii=False, indent=2), encoding="utf-8")

        brief = inspect_case.inspect_case(inp)
        assert brief["target_orientation"] == "vertical"
        svg_txt, checklist, prompt_txt = plan_topology.build_topology_artifacts(brief)
        root = ET.fromstring(svg_txt)
        assert root.tag.endswith("svg")
        assert checklist["edge_count"] == 6 and checklist["node_count"] == 6
        assert any(e["id"] == "E06" and e["routing_lane"] == "outer_feedback_lane" for e in checklist["edges"])
        assert "Reverse from KinaseA->Receptor" in prompt_txt

        # Valid portrait output image + full verified_edges
        _make_png(out / "diagram_vertical.png", 600, 880)
        good_res = {
            "case_id": "g02-selftest-03",
            "result": {
                "output_diagram": "diagram_vertical.png",
                "verified_edges": [{"id": e["id"], "from": e["from"], "to": e["to"], "verified": True} for e in checklist["edges"]],
            },
            "evidence": ["All 6 nodes preserved in 5-layer portrait layout; E02 reversed to Receptor->KinaseA; E06 routed in outer lane."],
            "status": "success",
            "uncertainties": [],
        }
        (out / "result.json").write_text(json.dumps(good_res, ensure_ascii=False, indent=2), encoding="utf-8")
        rep = validate_output.validate_output(brief, checklist, out)
        assert rep["passed"], f"Expected pass, got {rep}"

        # Negative test: accidentally outputs horizontal image on vertical case
        _make_png(out / "diagram_vertical.png", 900, 520)
        bad_rep = validate_output.validate_output(brief, checklist, out)
        assert not bad_rep["passed"] and any("Orientation mismatch" in e for e in bad_rep["errors"])

    print("PASS: plotting-g02-diagram-arrow-relayout self_test verified reflow, cycle routing & orientation check.")


if __name__ == "__main__":
    test_arrow_fix_and_vertical_reflow()
