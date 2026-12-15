#!/usr/bin/env python3
"""
self_test.py — Self-contained verification for ppt-academic-gen-edit (ppt-6ad93034).
Tests starting-deck surgical editing, slide_diff generation, fabricated-Figure blocking,
duplicate speaker-note rejection, and output_contract validation.
"""

from __future__ import annotations

import json
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import inspect_presentation_case  # noqa: E402
import edit_and_verify_deck  # noqa: E402


def test_surgical_edit_and_guards() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp, work, out = td / "input", td / "work", td / "output"
        inp.mkdir()
        work.mkdir()
        out.mkdir()

        # Create a starting OOXML .pptx deck
        edit_and_verify_deck._write_ooxml_pptx(
            [
                {"claim_title": "Catalytic CO2 Reduction Overview", "bullets": ["Baseline Cu catalyst"], "speaker_notes": "Introduce scope."},
                {"claim_title": "Draft Results Placeholder", "bullets": ["Pending Table 1 update"], "speaker_notes": "Old draft notes."},
            ],
            inp / "starting_deck.pptx",
        )
        from PIL import Image
        fig_path = inp / "fig1_co2.png"
        Image.new("RGB", (480, 240), (35, 110, 180)).save(fig_path)
        (inp / "paper.md").write_text(
            "## Results\nAs shown in Fig. 1 and Table 1, Faradaic efficiency reached 78.4% at -0.85 V vs RHE.\n",
            encoding="utf-8",
        )
        (inp / "task.md").write_text("Revise slide 2 with verified metrics from Fig. 1 and Table 1; keep slide 1 untouched.\n", encoding="utf-8")
        case_data = {
            "case_id": "ppt-gen-edit-test",
            "audience": "panel review",
            "slide_limit": 5,
            "output_contract": {"required_fields": ["pptx_file", "slide_evidence_map"]},
        }
        (inp / "case.json").write_text(json.dumps(case_data), encoding="utf-8")

        reg = inspect_presentation_case.inspect_case(inp, work)
        assert "Fig. 1" in reg["registered_figures"] and "Table 1" in reg["registered_tables"]
        assert reg["starting_deck"] and len(reg["starting_deck"]["slides"]) == 2

        good_plan = {
            "mode": "edit",
            "slides": [
                {
                    "slide_no": 1,
                    "action": "keep",
                    "claim_title": "Catalytic CO2 Reduction Overview",
                    "bullets": ["Baseline Cu catalyst"],
                    "speaker_notes": "Open by framing selectivity vs overpotential challenge in CO2 electrolysis.",
                    "figure_table_refs": [],
                },
                {
                    "slide_no": 2,
                    "action": "edit",
                    "claim_title": "78.4% Faradaic Efficiency Confirmed in Fig. 1 & Table 1",
                    "bullets": ["Peak selectivity measured at -0.85 V vs RHE", "Metric provenance: Fig. 1 and Table 1"],
                    "speaker_notes": "Walk reviewers through current density stability before comparing control catalysts.",
                    "figure_table_refs": ["Fig. 1", "Table 1"],
                    "figure_image": str(fig_path),
                    "figure_caption": "Fig. 1: CO2R Faradaic efficiency vs potential.",
                    "edit_reason": "Replaced placeholder with verified Table 1/Fig. 1 values",
                },
            ],
        }
        res_good = {
            "case_id": "ppt-gen-edit-test",
            "result": {"pptx_file": "presentation.pptx", "slide_evidence_map": [{"slide_no": 2, "refs": ["Fig. 1", "Table 1"]}]},
            "status": "partial",
            "sources": ["paper.md", "starting_deck.pptx"],
            "uncertainty": ["LibreOffice headless preview logged only when soffice exists"],
        }
        (out / "result.json").write_text(json.dumps(res_good, ensure_ascii=False, indent=2), encoding="utf-8")

        rep = edit_and_verify_deck.verify_and_emit(reg, good_plan, out / "presentation.pptx", out / "slide_diff.json", out / "result.json")
        assert rep["passed"], f"Expected pass, got {rep}"
        with zipfile.ZipFile(out / "presentation.pptx", "r") as zf:
            assert "ppt/slides/slide2.xml" in zf.namelist()
        diff_data = json.loads((out / "slide_diff.json").read_text(encoding="utf-8"))
        assert diff_data["slides"][0]["change_status"] == "unchanged"
        assert diff_data["slides"][1]["change_status"] == "modified"

        # Negative 1: Fabricated Figure ref (Fig. 9)
        bad_fig_plan = json.loads(json.dumps(good_plan))
        bad_fig_plan["slides"][1]["figure_table_refs"].append("Fig. 9")
        rep_bad_fig = edit_and_verify_deck.verify_and_emit(reg, bad_fig_plan, out / "presentation.pptx", out / "slide_diff.json", out / "result.json")
        assert not rep_bad_fig["passed"] and any("Fig. 9" in e for e in rep_bad_fig["errors"])

        # Negative 2: Speaker notes copy-pasted from bullets
        bad_note_plan = json.loads(json.dumps(good_plan))
        bad_note_plan["slides"][1]["speaker_notes"] = "Peak selectivity measured at -0.85 V vs RHE. Metric provenance: Fig. 1 and Table 1."
        rep_bad_note = edit_and_verify_deck.verify_and_emit(reg, bad_note_plan, out / "presentation.pptx", out / "slide_diff.json", out / "result.json")
        assert not rep_bad_note["passed"] and any("copy-pasted" in e for e in rep_bad_note["errors"])

    print("PASS: ppt-academic-gen-edit self_test verified surgical diff, provenance & note uniqueness.")


if __name__ == "__main__":
    test_surgical_edit_and_guards()
