#!/usr/bin/env python3
"""Offline self-test for ppt-paper-to-slides v4 (4 visual layout styles + template inheritance + merge-safe sync + negative guards)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import extract_paper_storyline as eps  # noqa: E402
import build_and_verify_deck as bvd  # noqa: E402


def _make_sample_png(path: Path, color: tuple[int, int, int] = (0, 114, 178)) -> None:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (600, 380), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([60, 40, 540, 320], outline=(30, 41, 59), width=3)
    dr.line([90, 280, 220, 200, 360, 150, 500, 80], fill=color, width=5)
    im.save(path)


def _make_template_pptx(path: Path) -> None:
    if importlib.util.find_spec("pptx") is None:
        return
    from pptx import Presentation
    from pptx.util import Emu

    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    prs.save(str(path))


def run_tests() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        in_dir, wk_dir, out_dir = td / "in", td / "work", td / "out"
        in_dir.mkdir(); wk_dir.mkdir(); out_dir.mkdir()

        fig_png = in_dir / "fig2_curve.png"
        _make_sample_png(fig_png)
        (in_dir / "paper.md").write_text(
            "# Biochar Catalysis Study\n\n"
            "## Abstract\nN-doped biochar reaches 94.2% dye removal in 30 min (3.2x faster than control).\n\n"
            "## Figures\nFig. 1: Schematic workflow of synthesis pipeline.\n"
            "Fig. 2: Time-resolved dye degradation curves showing 94.2% removal at 30 min.\n"
            "Table 1: Kinetic rate constants across catalysts.\n",
            encoding="utf-8",
        )
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "ppt-v4-test",
            "exact_slides": 5,
            "output_contract": {"required_fields": ["slide_evidence_map"]},
        }), encoding="utf-8")

        has_pptx = importlib.util.find_spec("pptx") is not None
        if has_pptx:
            _make_template_pptx(in_dir / "template.pptx")

        reg = eps.extract_storyline(in_dir, wk_dir)
        assert reg["case_id"] == "ppt-v4-test"
        reg_path = wk_dir / "paper_registry.json"

        plan = {
            "footer_text": "BUCT Research Seminar",
            "slides": [
                {
                    "role": "title",
                    "layout_index": 0,
                    "claim_title": "N-Doped Biochar Cuts Dye Removal Time by 62%",
                    "subtitle": "Academic Presentation v4 Verification",
                    "paper_anchors": ["Title", "Abstract"],
                    "speaker_notes": "Welcome everyone. Today I present our biochar catalysis study focusing on kinetics and stability across five cycles.",
                },
                {
                    "role": "results",
                    "layout_index": 1,
                    "layout_style": "kpi_strip",
                    "claim_title": "Key Metrics Confirm 94.2% Removal in 30 min",
                    "kpis": [
                        {"value": "94.2%", "label": "Removal Efficiency", "anchor": "Fig. 2"},
                        {"value": "3.2×", "label": "Rate Constant", "anchor": "Table 1"},
                        {"value": "5", "label": "Recycle Runs", "anchor": "Sec. 3"},
                    ],
                    "bullets": ["Peak performance achieved under neutral pH without external oxidants (Fig. 2)."],
                    "figure_table_refs": ["Fig. 2", "Table 1"],
                    "paper_anchors": ["Abstract", "Fig. 2"],
                    "speaker_notes": "Transitioning to headline metrics, notice the 3.2x speedup relative to the undoped control catalyst. If asked about pH sensitivity, mention neutral conditions were optimal.",
                },
                {
                    "role": "discussion",
                    "layout_index": 1,
                    "layout_style": "two_column_cards",
                    "claim_title": "Our Design Overcomes Stability Bottlenecks of Prior Art",
                    "left_title": "Prior Catalysts",
                    "left_bullets": ["Severe leaching after two runs", "Required acidic pH 3.0"],
                    "right_title": "Our N-Doped Biochar",
                    "right_bullets": ["Stable >90% activity over 5 cycles", "Operates cleanly at neutral pH"],
                    "paper_anchors": ["Abstract"],
                    "speaker_notes": "Comparing side by side with previous literature, the key advance is retaining stability at neutral pH without heavy metal leaching.",
                },
                {
                    "role": "results",
                    "layout_index": 1,
                    "layout_style": "figure_evidence",
                    "claim_title": "Time-Resolved Curves Verify Rapid First-Order Kinetics",
                    "figure_image": str(fig_png),
                    "figure_caption": "Fig. 2: Time-resolved dye degradation curve (94.2% at 30 min).",
                    "bullets": ["Steep drop occurs within first 15 minutes.", "Plateau reached cleanly at 30 minutes (Fig. 2)."],
                    "figure_table_refs": ["Fig. 2"],
                    "paper_anchors": ["Fig. 2"],
                    "speaker_notes": "Walking through Figure 2 on the left, focus on the initial slope between 0 and 15 minutes which drives the overall kinetic advantage.",
                },
                {
                    "role": "results",
                    "layout_index": 1,
                    "layout_style": "academic_table",
                    "claim_title": "Kinetic Parameters Quantify the 3.2× Rate Advantage",
                    "table": {
                        "headers": ["Catalyst", "k (min⁻¹)", "Removal (%)", "R²"],
                        "rows": [
                            ["Control", "0.029", "41.5", "0.972"],
                            ["N-Biochar", "0.094", "94.2", "0.996"],
                        ],
                        "caption": "Table 1: Pseudo-first-order kinetic fit parameters.",
                    },
                    "bullets": ["Limits: bench-scale batch tests only; continuous-flow scale-up remains future work."],
                    "figure_table_refs": ["Table 1"],
                    "paper_anchors": ["Table 1"],
                    "speaker_notes": "Finally, Table 1 summarizes the fitted kinetic constants and explicitly flags bench-scale batch testing as our main limitation before field trials.",
                },
            ],
        }
        plan_path = wk_dir / "slide_plan.json"
        plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")

        # Seed custom key to verify merge-safe --sync-result!
        res_path = out_dir / "result.json"
        res_path.write_text(json.dumps({"case_id": "ppt-v4-test", "custom_agent_note": "do-not-overwrite"}), encoding="utf-8")
        out_pptx = out_dir / "presentation.pptx"

        rep = bvd.verify_and_build(reg_path, plan_path, out_pptx, res_path, in_dir / "case.json", sync_result=True)
        assert rep["passed"], f"v4 build/audit failed: {rep['errors']}"
        assert rep["slide_count"] == 5
        if has_pptx:
            assert rep["embedded_picture_count"] >= 1 and rep["table_count"] >= 1
        synced = json.loads(res_path.read_text(encoding="utf-8"))
        assert synced.get("custom_agent_note") == "do-not-overwrite", "Merge-safe sync overwrote custom key!"

        # Test vector-figure autocrop helper directly
        vec_page = wk_dir / "vec_page.png"
        vec_crop = wk_dir / "vec_crop.png"
        _make_sample_png(vec_page, color=(213, 94, 0))
        cm = eps._autocrop_vector_figure_region(vec_page, vec_crop)
        assert cm is not None and vec_crop.is_file()

        # Negative guard: schematic-only on results slide MUST be blocked
        bad_plan = json.loads(json.dumps(plan))
        bad_plan["slides"][3]["figure_table_refs"] = ["Fig. 1"]
        bad_plan["slides"][3]["figure_image"] = None
        bad_plan["slides"][3]["figure_caption"] = ""
        bad_plan["slides"][3]["bullets"] = ["Schematic shows synthesis flow (Fig. 1)."]
        bad_plan["slides"][3]["paper_anchors"] = ["Fig. 1"]
        bad_plan_p = wk_dir / "bad_plan.json"
        bad_plan_p.write_text(json.dumps(bad_plan, ensure_ascii=False), encoding="utf-8")
        rep_bad = bvd.verify_and_build(reg_path, bad_plan_p, out_dir / "bad.pptx", None, in_dir / "case.json")
        assert not rep_bad["passed"] and any("schematic" in e.lower() for e in rep_bad["errors"]), rep_bad["errors"]

    print(f"PASS: ppt-paper-to-slides v4 self_test (has_pptx={has_pptx}, 4 visual layouts, vector autocrop, merge-safe sync, schematic guard)!")


if __name__ == "__main__":
    run_tests()
