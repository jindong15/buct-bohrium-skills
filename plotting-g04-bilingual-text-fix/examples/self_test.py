#!/usr/bin/env python3
"""
self_test.py — Self-contained local verification for plotting-g04-bilingual-text-fix.
Tests bilingual scientific symbol planning, smart wrapping, contract validation,
and intentional failure detection (language violation & missing symbol).
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import inspect_case  # noqa: E402
import build_edit_plan  # noqa: E402
import audit_text_edit  # noqa: E402


def _make_dummy_png(path: Path, width: int = 320, height: int = 240, fill=(248, 250, 252)) -> None:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (width, height), fill)
    dr = ImageDraw.Draw(im)
    dr.rectangle([40, 40, 280, 200], outline=(30, 50, 90), width=2)
    im.save(path)


def test_bilingual_and_negative_gates() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp = td / "input"
        work = td / "work"
        out = td / "output"
        env_dir = td / "environment"
        inp.mkdir()
        work.mkdir()
        out.mkdir()
        env_dir.mkdir()

        _make_dummy_png(inp / "figure_src.png")
        (env_dir / "resources.yaml").write_text("image_edit_model: gemini-3-image\napi_key: REDACTED\n", encoding="utf-8")
        (inp / "task.md").write_text("请完成中英双语科研图标签修正与排版，保持图形不变。\n", encoding="utf-8")
        case_data = {
            "case_id": "g04-selftest-01",
            "language": "bilingual",
            "font_requirements": {"en_font": "Arial", "zh_font": "Noto Sans CJK SC"},
            "label_edits": [
                {
                    "id": "L01",
                    "location": "top panel legend",
                    "source_text": "alpha-Synulcein (12.5 uM)",
                    "en": "α-Synuclein Inhibitor (12.5 μM, 25 mg/kg)",
                    "zh": "α-突触核蛋白抑制剂（12.5 μM，25 mg/kg）",
                },
                {
                    "id": "L02",
                    "location": "x-axis title",
                    "source_text": "Wavenumber (cm-1)",
                    "en": "Wavenumber (cm⁻¹)",
                    "zh": "波数（cm⁻¹）",
                },
            ],
            "output_contract": {
                "required_files": ["figure_bilingual.png"],
                "required_fields": ["output_image", "verified_labels"],
            },
        }
        (inp / "case.json").write_text(json.dumps(case_data, ensure_ascii=False, indent=2), encoding="utf-8")

        brief = inspect_case.inspect_case(inp)
        assert brief["language_mode"] == "bilingual"
        assert brief["resources"]["models"] == ["gemini-3-image"], f"Unexpected resources: {brief['resources']}"
        plan = build_edit_plan.build_plan(brief, wrap_chars=24)
        prompt = build_edit_plan.render_prompt(plan)
        assert "STRICT ENGLISH + CHINESE BILINGUAL" in prompt
        # Verify smart wrap never detached "12.5" from "μM" or "25" from "mg/kg"
        l01_lines = plan["planned_edits"][0]["suggested_lines"]
        for line in l01_lines:
            assert not line.endswith("12.5") and not line.endswith("25"), f"Detached number from unit: {l01_lines}"

        # Simulate generated output image + matching result.json
        _make_dummy_png(out / "figure_bilingual.png")
        good_res = {
            "case_id": "g04-selftest-01",
            "result": {
                "output_image": "figure_bilingual.png",
                "verified_labels": [
                    {"id": "L01", "rendered_text": "α-Synuclein Inhibitor (12.5 μM, 25 mg/kg)\nα-突触核蛋白抑制剂（12.5 μM，25 mg/kg）", "verified": True},
                    {"id": "L02", "rendered_text": "Wavenumber (cm⁻¹)\n波数（cm⁻¹）", "verified": True},
                ],
            },
            "evidence": ["All 2 bilingual labels verified character-by-character including α, μM, cm⁻¹."],
            "status": "success",
            "uncertainties": [],
        }
        (out / "result.json").write_text(json.dumps(good_res, ensure_ascii=False, indent=2), encoding="utf-8")
        report_pass = audit_text_edit.audit_output(brief, plan, out)
        assert report_pass["passed"], f"Expected pass, got {report_pass}"
        assert report_pass["pil_drift"]["unchanged_pixel_ratio"] == 1.0

        # Negative test 1: English-only case where result illegally injects Chinese
        brief_en = dict(brief, language_mode="en")
        plan_en = build_edit_plan.build_plan(brief_en)
        report_lang_fail = audit_text_edit.audit_output(brief_en, plan_en, out)
        assert not report_lang_fail["passed"] and report_lang_fail["error_count"] >= 1

        # Negative test 2: Missing scientific symbol (μ dropped)
        bad_res = json.loads(json.dumps(good_res))
        bad_res["result"]["verified_labels"][0]["rendered_text"] = "α-Synuclein Inhibitor (12.5 uM, 25 mg/kg)\nα-突触核蛋白抑制剂"
        (out / "result.json").write_text(json.dumps(bad_res, ensure_ascii=False, indent=2), encoding="utf-8")
        report_sym_fail = audit_text_edit.audit_output(brief, plan, out)
        assert not report_sym_fail["passed"], "Should fail when μ or target text is dropped"

        # Glossary-trap test: explicit English-only requirement overrides bilingual glossary mention
        (inp / "task.md").write_text("输出语言：英文（English only），附件含中英文对照表供术语核对。\n", encoding="utf-8")
        case_glossary = dict(case_data)
        case_glossary.pop("language", None)
        (inp / "case.json").write_text(json.dumps(case_glossary, ensure_ascii=False, indent=2), encoding="utf-8")
        brief_g = inspect_case.inspect_case(inp)
        assert brief_g["language_mode"] == "en", f"Glossary trap failed: {brief_g['language_mode']}"

    print("PASS: plotting-g04-bilingual-text-fix v4 self_test verified all positive, glossary-trap & negative cases.")


if __name__ == "__main__":
    test_bilingual_and_negative_gates()
