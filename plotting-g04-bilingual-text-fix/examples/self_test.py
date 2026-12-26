#!/usr/bin/env python3
"""Offline comprehensive v3 self-test for plotting-g04-bilingual-text-fix (G04)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import inspect_case  # noqa: E402
import build_edit_plan  # noqa: E402
import audit_text_edit  # noqa: E402


def _make_pair_pngs(src: Path, dst: Path) -> None:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (480, 320), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([40, 60, 440, 260], outline=(30, 41, 59), width=3)
    im.save(src)
    im2 = im.copy()
    dr2 = ImageDraw.Draw(im2)
    dr2.rectangle([80, 90, 260, 125], fill=(29, 78, 216))  # simulated localized label edit
    im2.save(dst)


def test_g04_v3() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)

        # ---- TEST 1: EN-only mode with Chinese task.md mentioning bilingual glossary! ----
        in1, work1, out1 = td / "in1", td / "work1", td / "out1"
        in1.mkdir(); work1.mkdir(); out1.mkdir()
        _make_pair_pngs(in1 / "fig_src.png", out1 / "fig_out.png")
        (in1 / "task.md").write_text("请参考给定的中英文对照表修正错字与单位，最终输出必须保持英文版，不要翻译成中文。\n", encoding="utf-8")
        (in1 / "case.json").write_text(json.dumps({
            "case_id": "g04-v3-en-glossary",
            "label_edits": [
                {"id": "L01", "location": "y-axis", "source_text": "Conc (uM)", "target_text": "Concentration (10 μM, 25 °C)"},
                {"id": "L02", "location": "panel a", "source_text": "IR peak", "target_text": "Peak at 1500 cm⁻¹, 320 kg/m³"},
            ],
            "output_contract": {"required_fields": ["verified_labels"]},
        }, ensure_ascii=False), encoding="utf-8")

        brief1 = inspect_case.inspect_case(in1)
        assert brief1["language_mode"] == "en", f"Glossary trap failed! Got {brief1['language_mode']}"
        plan1 = build_edit_plan.build_plan(brief1)
        prompt1 = build_edit_plan.render_prompt(plan1)
        assert "STRICT ENGLISH ONLY" in prompt1 and "1500 cm⁻¹" in prompt1 and "320 kg/m³" in prompt1
        assert "KEEP ALL NON-TARGET CURVES, ARROWS, SHAPES, COLORS, AND BACKGROUND PIXELS 100% IDENTICAL." in prompt1
        res1 = {
            "case_id": "g04-v3-en-glossary",
            "status": "success",
            "custom_note": "preserve-me",
            "evidence": ["Inspected diff_overlay.png and diff_zoom.png."],
            "result": {
                "verified_labels": [
                    {"id": "L01", "rendered_text": "Concentration (10 μM, 25 °C)"},
                    {"id": "L02", "rendered_text": "Peak at 1500 cm⁻¹, 320 kg/m³"},
                ]
            },
        }
        (out1 / "result.json").write_text(json.dumps(res1, ensure_ascii=False), encoding="utf-8")
        (work1 / "brief1.json").write_text(json.dumps(brief1, ensure_ascii=False), encoding="utf-8")
        (work1 / "plan1.json").write_text(json.dumps(plan1, ensure_ascii=False), encoding="utf-8")
        ov1 = work1 / "diff_overlay.png"
        zm1 = work1 / "diff_zoom.png"
        md1 = work1 / "label_verification_report.md"
        proc = subprocess.run([
            sys.executable, str(SCRIPTS / "audit_text_edit.py"),
            "--brief", str(work1 / "brief1.json"), "--plan", str(work1 / "plan1.json"),
            "--output-dir", str(out1), "--report-out", str(work1 / "rep1.json"),
            "--diff-overlay-out", str(ov1), "--zoom-out", str(zm1),
            "--md-report-out", str(md1), "--sync-result",
        ], capture_output=True, text=True, encoding="utf-8", check=False)
        assert proc.returncode == 0, f"EN audit failed:\n{proc.stdout}\n{proc.stderr}"
        assert ov1.is_file() and zm1.is_file() and md1.is_file()
        # Verify /app/output stays clean (no QA images leaked)
        out_pngs = [p.name for p in out1.glob("*.png")]
        assert out_pngs == ["fig_out.png"], f"QA files leaked into output_dir: {out_pngs}"
        # Verify merge-safe sync preserved custom field
        synced = json.loads((out1 / "result.json").read_text(encoding="utf-8"))
        assert synced.get("custom_note") == "preserve-me"

        # ---- TEST 2: ZH-only with long space-less CJK label ----
        in2, out2 = td / "in2", td / "out2"
        in2.mkdir(); out2.mkdir()
        _make_pair_pngs(in2 / "zh_src.png", out2 / "zh_out.png")
        (in2 / "task.md").write_text("输出语言：中文，修正图中长标签并合理换行。\n", encoding="utf-8")
        (in2 / "case.json").write_text(json.dumps({
            "case_id": "g04-v3-zh",
            "label_edits": [{"id": "L01", "source_text": "反应", "target_text": "可见光驱动生物炭催化染料高效降解过程（420 nm）"}],
        }, ensure_ascii=False), encoding="utf-8")
        brief2 = inspect_case.inspect_case(in2)
        assert brief2["language_mode"] == "zh"
        plan2 = build_edit_plan.build_plan(brief2, wrap_chars=22)
        assert len(plan2["planned_edits"][0]["suggested_lines"]) >= 2
        (out2 / "result.json").write_text(json.dumps({
            "case_id": "g04-v3-zh", "status": "success", "evidence": ["checked"],
            "result": {"verified_labels": [{"id": "L01", "rendered_text": "可见光驱动生物炭催化染料高效降解过程（420 nm）"}]},
        }, ensure_ascii=False), encoding="utf-8")
        assert audit_text_edit.audit_output(brief2, plan2, out2)["passed"]

        # ---- TEST 3: Bilingual EN+ZH pairing ----
        in3, out3 = td / "in3", td / "out3"
        in3.mkdir(); out3.mkdir()
        _make_pair_pngs(in3 / "bi_src.png", out3 / "bi_out.png")
        (in3 / "case.json").write_text(json.dumps({
            "case_id": "g04-v3-bi", "language": "bilingual", "bilingual_order": "en_above_zh",
            "label_edits": [{"id": "L01", "source_text": "Catalyst", "en": "N-doped biochar (10 μM)", "zh": "氮掺杂生物炭"}],
        }, ensure_ascii=False), encoding="utf-8")
        brief3 = inspect_case.inspect_case(in3)
        plan3 = build_edit_plan.build_plan(brief3)
        assert plan3["planned_edits"][0]["target_text"] == "N-doped biochar (10 μM)\n氮掺杂生物炭"
        (out3 / "result.json").write_text(json.dumps({
            "case_id": "g04-v3-bi", "status": "success", "sources": ["bi_src.png"],
            "result": {"verified_labels": [{"id": "L01", "rendered_text": "N-doped biochar (10 μM)\n氮掺杂生物炭"}]},
        }, ensure_ascii=False), encoding="utf-8")
        assert audit_text_edit.audit_output(brief3, plan3, out3)["passed"]

        # ---- NON-BLOCKING WARNINGS (must NOT fail exit code!) ----
        res_warn = json.loads(json.dumps(res1))
        res_warn["result"]["verified_labels"][0]["rendered_text"] = "Concentration 浓度 (10 uM, 25 C)"
        (out1 / "result.json").write_text(json.dumps(res_warn, ensure_ascii=False), encoding="utf-8")
        w_rep = audit_text_edit.audit_output(brief1, plan1, out1)
        assert w_rep["passed"], f"Heuristic checks must be non-blocking warnings, got errors: {w_rep['errors']}"
        assert any("Chinese characters" in w for w in w_rep["warnings"])
        assert any("symbol" in w.lower() for w in w_rep["warnings"])

        # ---- FATAL CONTRACT ERRORS (must block!) ----
        # (1) Missing output_contract mandatory field
        (out1 / "result.json").write_text(json.dumps({"case_id": "g04-v3-en-glossary", "status": "success", "result": {}}), encoding="utf-8")
        e1 = audit_text_edit.audit_output(brief1, plan1, out1)
        assert not e1["passed"] and any("output_contract" in e for e in e1["errors"])

        # (2) case_id mismatch
        (out1 / "result.json").write_text(json.dumps({"case_id": "wrong-id", "status": "success", "result": {"verified_labels": []}}), encoding="utf-8")
        e2 = audit_text_edit.audit_output(brief1, plan1, out1)
        assert not e2["passed"] and any("case_id mismatch" in e for e in e2["errors"])

        # (3) Corrupt raster header
        (out1 / "fig_out.png").write_bytes(b"NOT_A_PNG")
        (out1 / "result.json").write_text(json.dumps(res1, ensure_ascii=False), encoding="utf-8")
        e3 = audit_text_edit.audit_output(brief1, plan1, out1)
        assert not e3["passed"] and any("Corrupt" in e for e in e3["errors"])

    print("PASS: plotting-g04-bilingual-text-fix v3 self_test (EN glossary-trap, ZH wrap, bilingual, diff+zoom in work/, non-blocking warnings, 3 fatal guards)!")


if __name__ == "__main__":
    test_g04_v3()
