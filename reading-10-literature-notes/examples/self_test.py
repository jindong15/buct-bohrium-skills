#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for reading-10-literature-notes."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\n{p.stdout}\n{p.stderr}")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, work, out = root / "in", root / "work", root / "out"
        in_dir.mkdir(); work.mkdir(); out.mkdir()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-r10",
            "output_contract": {"required_fields": ["paper_card", "section_summaries", "knowledge_points"]},
        }), encoding="utf-8")
        (in_dir / "paper.json").write_text(json.dumps({
            "sections": [
                {"title": "1. Introduction", "paragraphs": [{"paragraph_id": "p1", "text": "Photobleaching limits organic dyes in tumor photoacoustic imaging (PAI)."}]},
                {"title": "2. Methods", "paragraphs": [{"paragraph_id": "p2", "text": "We synthesize quaterrylenediimide (QDI) nanoparticles tested at 808 nm on BALB/c nude mice (n=5)."}]},
                {"title": "3. Results", "paragraphs": [{"paragraph_id": "p3", "text": "QDI achieved 52.3% photothermal conversion efficiency; long-term biodistribution beyond 30 days was not evaluated."}]},
            ]
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "index_paper_structure.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])

        notes = {
            "paper_card": {
                "research_question": {"summary": "Overcome photobleaching in tumor PAI.", "evidence": [{"paragraph_id": "p1", "quote": "Photobleaching limits organic dyes in tumor photoacoustic imaging (PAI)."}]},
                "data_and_materials": {"summary": "BALB/c nude mice (n=5), QDI nanoparticles.", "evidence": [{"paragraph_id": "p2", "quote": "quaterrylenediimide (QDI) nanoparticles tested at 808 nm on BALB/c nude mice (n=5)"}]},
                "method_and_conditions": {"summary": "808 nm irradiation of QDI nanoparticles.", "evidence": [{"paragraph_id": "p2", "quote": "tested at 808 nm on BALB/c nude mice"}]},
                "key_findings": {"summary": "52.3% photothermal conversion efficiency.", "evidence": [{"paragraph_id": "p3", "quote": "QDI achieved 52.3% photothermal conversion efficiency"}]},
                "limitations_and_preconditions": {"summary": "Biodistribution >30 days not evaluated.", "evidence": [{"paragraph_id": "p3", "quote": "long-term biodistribution beyond 30 days was not evaluated"}]},
                "verification_boundary": {"machine_verifiable": ["52.3%", "808 nm", "n=5"], "human_confirmation_required": ["clinical translation readiness"], "unreported": ["control group size"]},
            },
            "section_summaries": [
                {"heading": "1. Introduction", "purpose": "Motivate photostable dyes.", "key_points": ["Photobleaching limits organic dyes in PAI."], "transition_to_next": "Leads to QDI synthesis.", "evidence": [{"paragraph_id": "p1", "quote": "Photobleaching limits organic dyes"}]},
                {"heading": "2. Methods", "purpose": "Describe QDI synthesis & in vivo test.", "key_points": ["Tested at 808 nm in BALB/c mice (n=5)."], "transition_to_next": "Evaluated in Results.", "evidence": [{"paragraph_id": "p2", "quote": "tested at 808 nm on BALB/c nude mice"}]},
                {"heading": "3. Results", "purpose": "Report efficiency & limitation.", "key_points": ["52.3% PCE; >30d biodistribution unreported."], "evidence": [{"paragraph_id": "p3", "quote": "QDI achieved 52.3% photothermal conversion efficiency"}]},
            ],
            "knowledge_points": [
                {"canonical_term": "Quaterrylenediimide (QDI)", "aliases": ["QDI"], "category": "Material", "statement": "Achieved 52.3% PCE under 808 nm.", "preconditions": "808 nm, BALB/c mice (n=5)", "evidence": [{"paragraph_id": "p3", "quote": "QDI achieved 52.3% photothermal conversion efficiency"}]},
            ],
        }
        (work / "notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-r10", "status": "success", **notes,
            "sources": [{"file": "paper.json"}], "uncertainty": ["control group size unreported"], "change_records": [],
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "verify_notes_grounding.py"),
             "--index", str(work / "paper_index.json"), "--notes", str(work / "notes.json"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"),
             "--export-md", str(out / "structured_notes.md")], expect=0)
        assert (out / "structured_notes.md").is_file()

        # Negative test: fabricated quote caught
        bad = json.loads(json.dumps(notes))
        bad["knowledge_points"][0]["evidence"][0]["quote"] = "QDI achieved 99.9% efficiency in humans"
        (work / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_notes_grounding.py"),
             "--index", str(work / "paper_index.json"), "--notes", str(work / "bad.json")], expect=1)

    print("ALL READING-10 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
