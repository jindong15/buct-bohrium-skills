#!/usr/bin/env python3
"""Offline comprehensive v3 self-test for ppt-academic-gen-edit (ppt-6ad93034)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import inspect_presentation_case  # noqa: E402
import edit_and_verify_deck  # noqa: E402


def _make_png(path: Path, w: int, h: int, rgb=(35, 110, 180)) -> None:
    from PIL import Image

    Image.new("RGB", (w, h), rgb).save(path)


def _make_docx(path: Path) -> None:
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        '<w:p><w:r><w:t>Scheme 1: Schematic diagram of electrolyzer cell assembly.</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Fig. 2: Five-hour chronoamperometry stability curve at -0.85 V.</w:t></w:r></w:p>'
        '</w:body></w:document>'
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        zf.writestr("word/document.xml", doc_xml)


def _make_starting_deck(path: Path) -> None:
    from pptx import Presentation  # type: ignore

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[0])
    s1.shapes.title.text = "Catalytic CO2 Reduction Overview"
    if len(s1.placeholders) > 1:
        s1.placeholders[1].text = "Baseline Cu catalyst"
    s1.notes_slide.notes_text_frame.text = "Original cover note kept verbatim."

    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Draft Results Placeholder"
    s2.placeholders[1].text = "Pending Table 1 update"
    s2.notes_slide.notes_text_frame.text = "Old draft notes."

    s3 = prs.slides.add_slide(prs.slide_layouts[1])
    s3.shapes.title.text = "Obsolete Slide To Remove"
    s3.placeholders[1].text = "Deprecated preliminary run"
    s3.notes_slide.notes_text_frame.text = "Remove this slide."
    prs.save(str(path))


def _make_template_deck(path: Path) -> None:
    from pptx import Presentation  # type: ignore

    prs = Presentation()
    s0 = prs.slides.add_slide(prs.slide_layouts[0])
    s0.shapes.title.text = "TEMPLATE_SAMPLE_TO_CLEAR"
    prs.save(str(path))


def test_v3_all() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)

        # ---- POSITIVE TEST A: Surgical Edit Mode (keep + edit + remove + add) ----
        inp_e, work_e, out_e = td / "in_e", td / "work_e", td / "out_e"
        inp_e.mkdir(); work_e.mkdir(); out_e.mkdir()
        fig1, fig2 = inp_e / "fig1_fe.png", inp_e / "fig2_stab.png"
        _make_png(fig1, 480, 260, (29, 78, 216))
        _make_png(fig2, 400, 300, (15, 118, 110))
        _make_docx(inp_e / "supp.docx")
        _make_starting_deck(inp_e / "starting_deck.pptx")
        (inp_e / "paper.md").write_text(
            "## Results\nFig. 1: Faradaic efficiency reached 78.4% at -0.85 V vs RHE.\nTable 1: Product selectivity across potentials.\n",
            encoding="utf-8",
        )
        (inp_e / "task.md").write_text("Revise slide 2, remove slide 3, add slide 4 (max 4 slides) for panel review.\n", encoding="utf-8")
        case_e = {"case_id": "ppt-edit-v3", "audience": "panel review", "slide_limit": 4, "output_contract": {"required_fields": ["pptx_file", "slide_evidence_map"]}}
        (inp_e / "case.json").write_text(json.dumps(case_e), encoding="utf-8")

        reg_e = inspect_presentation_case.inspect_case(inp_e, work_e)
        assert reg_e["starting_deck"] and len(reg_e["starting_deck"]["slides"]) == 3
        assert any(ft["norm_id"] == "scheme1" and ft["is_schematic_not_data"] for ft in reg_e["figures_and_tables"])
        assert (work_e / "extracted_sources").is_dir() and any((work_e / "extracted_sources").iterdir())

        plan_e = {
            "mode": "edit",
            "footer_text": "BUCT Electrochemistry Seminar",
            "slides": [
                {"slide_no": 1, "action": "keep", "claim_title": "Catalytic CO2 Reduction Overview", "edit_reason": "Keep cover verbatim"},
                {
                    "slide_no": 2,
                    "action": "edit",
                    "role": "results",
                    "claim_title": "78.4% Faradaic Efficiency Confirmed in Fig. 1",
                    "bullets": ["Peak selectivity at -0.85 V vs RHE", "Verified against Table 1 controls"],
                    "figure_image": str(fig1),
                    "figure_caption": "Fig. 1: CO2R Faradaic efficiency.",
                    "figure_table_refs": ["Fig. 1", "Table 1"],
                    "speaker_notes": "Explain how potentiostatic measurements confirm selectivity stability and lead into five-hour durability.",
                    "edit_reason": "Updated draft placeholder with verified Fig. 1 metrics",
                },
                {"slide_no": 3, "action": "remove", "edit_reason": "Deprecated preliminary run deleted per reviewer request"},
                {
                    "slide_no": 4,
                    "action": "add",
                    "role": "results",
                    "layout_index": 1,
                    "claim_title": "Five-hour stability and Table 1 selectivity summary",
                    "bullets": ["Stable current density over 5 h (Fig. 2)", "Full potential breakdown in Table 1"],
                    "figures": [{"image_path": str(fig2), "caption": "Fig. 2: 5 h stability."}],
                    "table": {"caption": "Table 1: Selectivity.", "headers": ["V vs RHE", "FE (%)"], "rows": [["-0.75", "62.1"], ["-0.85", "78.4"]]},
                    "figure_table_refs": ["Fig. 2", "Table 1"],
                    "speaker_notes": "Note that Table 1 aggregates replicate means and Fig. 2 rules out rapid catalyst restructuring during electrolysis.",
                    "edit_reason": "Added durability & tabular summary slide",
                },
            ],
        }
        reg_path_e, plan_path_e = work_e / "source_registry.json", work_e / "slide_plan.json"
        plan_path_e.write_text(json.dumps(plan_e, ensure_ascii=False, indent=2), encoding="utf-8")
        bak_e, md_e = work_e / "rollback_source_snapshot.pptx", out_e / "edit_and_render_report.md"
        proc_e = subprocess.run([
            sys.executable, str(SCRIPTS / "edit_and_verify_deck.py"),
            "--registry", str(reg_path_e), "--plan", str(plan_path_e),
            "--out-pptx", str(out_e / "presentation.pptx"),
            "--diff-out", str(out_e / "slide_diff.json"),
            "--result", str(out_e / "result.json"),
            "--backup-out", str(bak_e),
            "--report-out", str(work_e / "verify_report.json"),
            "--md-report-out", str(md_e),
            "--sync-result",
        ], capture_output=True, text=True, encoding="utf-8", check=False)
        assert proc_e.returncode == 0, f"Edit mode failed:\n{proc_e.stdout}\n{proc_e.stderr}"
        rep_e = json.loads((work_e / "verify_report.json").read_text(encoding="utf-8"))
        assert rep_e["passed"] and rep_e["slide_count"] == 3 and bak_e.is_file() and md_e.is_file()
        diff_e = json.loads((out_e / "slide_diff.json").read_text(encoding="utf-8"))
        statuses = {d["change_status"] for d in diff_e["slides"]}
        assert statuses == {"unchanged", "modified", "added", "removed"}
        assert next(d for d in diff_e["slides"] if d["slide_no"] == 1)["untouched_verified"] is True

        # ---- POSITIVE TEST B: Template Generate Mode (bilingual 3-slide + tiled figs + table) ----
        inp_g, work_g, out_g = td / "in_g", td / "work_g", td / "out_g"
        inp_g.mkdir(); work_g.mkdir(); out_g.mkdir()
        _make_template_deck(inp_g / "dept_template.pptx")
        (inp_g / "paper.md").write_text("Fig. 1: Kinetics curve.\nFig. 2: Reuse.\nTable 1: Rate constants.\n", encoding="utf-8")
        (inp_g / "case.json").write_text(json.dumps({"case_id": "ppt-gen-v3", "slide_limit": 5, "output_contract": {"required_fields": ["pptx_file"]}}), encoding="utf-8")
        reg_g = inspect_presentation_case.inspect_case(inp_g, work_g)
        plan_g = {
            "mode": "generate",
            "footer_text": "BUCT Research Talk",
            "slides": [
                {"slide_no": 1, "role": "cover", "layout_index": 0, "claim_title": "电催化CO2还原研究汇报", "subtitle": "Selectivity & Stability", "authors": "Demo Author", "speaker_notes": "Introduce scope and roadmap for the three-slide seminar update."},
                {"slide_no": 2, "role": "results", "layout_index": 1, "claim_title": "High selectivity across Figs. 1 and 2", "bullets": ["Peak FE reached 78.4%", "Sustained over five hours"], "figures": [{"image_path": str(fig1), "caption": "Fig. 1"}, {"image_path": str(fig2), "caption": "Fig. 2"}], "figure_table_refs": ["Fig. 1", "Fig. 2"], "speaker_notes": "Compare left and right panels focusing on steady selectivity and minimal current drop."},
                {"slide_no": 3, "role": "results", "layout_index": 1, "claim_title": "Summary rates in Table 1", "table": {"caption": "Table 1", "headers": ["Sample", "FE"], "rows": [["Cu-A", "78.4%"]]}, "figure_table_refs": ["Table 1"], "speaker_notes": "Close by pointing reviewers to Table 1 numerical precision and replicate conditions."},
            ],
        }
        rep_g = edit_and_verify_deck.verify_and_emit(reg_g, plan_g, out_g / "gen.pptx", out_g / "diff.json", out_g / "result.json", sync_result=True)
        assert rep_g["passed"] and rep_g["unused_placeholder_count"] == 0 and rep_g["slide_count"] == 3

        # ---- 5 NEGATIVE GUARDS ----
        good_res = out_e / "result.json"
        # 1. Fabricated Fig. 9
        p_bad = json.loads(json.dumps(plan_e))
        p_bad["slides"][1]["figure_table_refs"].append("Fig. 9")
        r1 = edit_and_verify_deck.verify_and_emit(reg_e, p_bad, work_e / "n1.pptx", work_e / "d1.json", good_res)
        assert not r1["passed"] and any("Fig. 9" in e for e in r1["errors"])

        # 2. Copy-pasted speaker notes
        p_bad2 = json.loads(json.dumps(plan_e))
        p_bad2["slides"][1]["speaker_notes"] = "Peak selectivity at -0.85 V vs RHE Verified against Table 1 controls"
        r2 = edit_and_verify_deck.verify_and_emit(reg_e, p_bad2, work_e / "n2.pptx", work_e / "d2.json", good_res)
        assert not r2["passed"] and any("copy-pasted" in e for e in r2["errors"])

        # 3. Schematic Scheme 1 framed as empirical results
        p_bad3 = json.loads(json.dumps(plan_e))
        p_bad3["slides"][1]["figure_table_refs"] = ["Scheme 1"]
        p_bad3["slides"][1]["bullets"] = ["Conceptual schematic overview"]
        p_bad3["slides"][1]["claim_title"] = "Experimental results confirm design"
        r3 = edit_and_verify_deck.verify_and_emit(reg_e, p_bad3, work_e / "n3.pptx", work_e / "d3.json", good_res)
        assert not r3["passed"] and any("schematic" in e.lower() for e in r3["errors"])

        # 4. slide_limit exceeded (5 > 4)
        p_bad4 = {"mode": "generate", "slides": [{"slide_no": i, "claim_title": f"S{i}", "bullets": ["Point"], "speaker_notes": "Substantive speaker note for negative slide count guard check."} for i in range(1, 6)]}
        r4 = edit_and_verify_deck.verify_and_emit(reg_e, p_bad4, work_e / "n4.pptx", work_e / "d4.json", good_res)
        assert not r4["passed"] and any("slide_limit" in e for e in r4["errors"])

        # 5. Missing output_contract key without --sync-result
        bad_res = work_e / "bad_res.json"
        bad_res.write_text(json.dumps({"case_id": "ppt-edit-v3", "status": "success"}), encoding="utf-8")
        r5 = edit_and_verify_deck.verify_and_emit(reg_e, plan_e, work_e / "n5.pptx", work_e / "d5.json", bad_res, sync_result=False)
        assert not r5["passed"] and any("output_contract" in e for e in r5["errors"])

    print("PASS: ppt-academic-gen-edit v3 self_test (surgical edit + template generate + 5 negative guards)!")


if __name__ == "__main__":
    test_v3_all()
