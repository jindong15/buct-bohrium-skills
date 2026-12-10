#!/usr/bin/env python3
"""
self_test.py — Self-contained verification for plotting-g03-local-edit-version-guard.
Tests a 2-round continuous chain (v0 -> R1 -> R2), SHA-256 lineage, localized diff
metrics, side-by-side comparison PNG, and wrong-base-version error detection.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import inspect_case  # noqa: E402
import build_round_prompt  # noqa: E402
import version_audit  # noqa: E402


def _draw_stage(path: Path, left_gold: bool = False, right_green: bool = False) -> None:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (300, 200), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    # Protected central membrane band
    dr.rectangle([120, 20, 180, 180], fill=(210, 225, 240), outline=(40, 60, 90))
    # Left nanoparticle
    l_col = (218, 165, 32) if left_gold else (100, 120, 150)
    dr.ellipse([30, 65, 95, 130], fill=l_col, outline=(20, 20, 20))
    # Right nanoparticle
    r_col = (46, 160, 67) if right_green else (180, 70, 70)
    dr.ellipse([205, 65, 270, 130], fill=r_col, outline=(20, 20, 20))
    im.save(path)


def test_continuous_version_chain() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp, work, out = td / "input", td / "work", td / "output"
        inp.mkdir()
        work.mkdir()
        out.mkdir()

        v0 = inp / "figure_v0.png"
        _draw_stage(v0, left_gold=False, right_green=False)
        (inp / "task.md").write_text("连续两轮局部修改，R2 必须基于 R1 输出并保留 R1 金壳改动。\n", encoding="utf-8")
        case_data = {
            "case_id": "g03-selftest-02",
            "rounds": [
                {
                    "round_id": "R1",
                    "base_version": "v0",
                    "target_object": "left nanoparticle",
                    "edit_instruction": "recolor core-shell to metallic gold",
                    "protected_regions": ["central membrane", "right nanoparticle", "white background"],
                },
                {
                    "round_id": "R2",
                    "base_version": "R1",
                    "target_object": "right nanoparticle",
                    "edit_instruction": "recolor to emerald green while keeping R1 gold left nanoparticle",
                    "protected_regions": ["central membrane", "R1 gold left nanoparticle", "white background"],
                },
            ],
            "output_contract": {
                "required_files": ["figure_final.png", "comparison_before_after.png"],
                "required_fields": ["final_image", "comparison_image", "version_history"],
            },
        }
        (inp / "case.json").write_text(json.dumps(case_data, ensure_ascii=False, indent=2), encoding="utf-8")

        plan = inspect_case.inspect_case(inp)
        assert plan["execution_order"] == ["R1", "R2"]
        r2_spec = [r for r in plan["rounds"] if r["round_id"] == "R2"][0]
        assert len(r2_spec["inherited_confirmed_edits"]) == 1
        assert r2_spec["inherited_confirmed_edits"][0]["round_id"] == "R1"

        # Simulate R1 and R2 outputs + prompts
        r1_out = work / "figure_R1.png"
        _draw_stage(r1_out, left_gold=True, right_green=False)
        p2 = build_round_prompt.build_prompt(plan, "R2", r1_out)
        assert "KEEP CONFIRMED (R1)" in p2
        assert "actual base image path" in p2.lower()

        r2_out = out / "figure_final.png"
        _draw_stage(r2_out, left_gold=True, right_green=True)
        diff_info = version_audit.compute_diff_and_compare(v0, r2_out, out / "comparison_before_after.png")
        assert diff_info["size_match"] is True
        assert 0.05 < diff_info["changed_pixel_ratio"] < 0.30, f"Unexpected ratio: {diff_info}"
        assert (out / "comparison_before_after.png").is_file()

        good_res = {
            "case_id": "g03-selftest-02",
            "result": {
                "final_image": "figure_final.png",
                "comparison_image": "comparison_before_after.png",
                "version_history": [
                    {"round_id": "R1", "base_version": "v0", "output_file": "work/figure_R1.png", "inherited_edits_preserved": True},
                    {"round_id": "R2", "base_version": "R1", "output_file": "figure_final.png", "inherited_edits_preserved": True},
                ],
            },
            "evidence": ["R2 strictly chained on R1; localized pixel diff restricted to left & right nanoparticles."],
            "status": "success",
            "uncertainties": [],
        }
        (out / "result.json").write_text(json.dumps(good_res, ensure_ascii=False, indent=2), encoding="utf-8")
        rep = version_audit.audit_version_chain(plan, out)
        assert rep["passed"], f"Expected pass, got {rep}"

        # Negative test: wrong base_version regression (R2 pointing back to v0)
        bad_res = json.loads(json.dumps(good_res))
        bad_res["result"]["version_history"][1]["base_version"] = "v0"
        (out / "result.json").write_text(json.dumps(bad_res, ensure_ascii=False, indent=2), encoding="utf-8")
        bad_rep = version_audit.audit_version_chain(plan, out)
        assert not bad_rep["passed"] and any("Wrong base_version" in e for e in bad_rep["errors"])

    print("PASS: plotting-g03-local-edit-version-guard self_test verified multi-round lineage & diff.")


if __name__ == "__main__":
    test_continuous_version_chain()
