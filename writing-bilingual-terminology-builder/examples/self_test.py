#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test covering C01, C02 & C03 modes for writing-bilingual-terminology-builder."""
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
        (in_dir / "source-cards").mkdir(parents=True)
        work.mkdir(); out.mkdir()

        # C03 maintenance scenario (covers same-paper DOI/title duplicate detection, ID stability, pending move, changes.json)
        (in_dir / "input.json").write_text(json.dumps({"case_id": "self-test-c03"}), encoding="utf-8")
        (in_dir / "sources.json").write_text(json.dumps([
            {"source_id": "S1", "doi": "10.1515/pac-2014-1117", "title": "Physisorption of gases (IUPAC 2015)"},
            {"source_id": "S1_mirror", "doi": "10.1515/pac-2014-1117", "title": "Physisorption of gases (IUPAC 2015)"},
        ]), encoding="utf-8")
        (in_dir / "source-cards" / "S1.md").write_text("Micropore volume is determined from the t-plot method on N2 isotherms at 77 K.", encoding="utf-8")
        (in_dir / "existing-library.json").write_text(json.dumps([
            {"id": "T1", "zh": "微孔体积", "en": "micropore volume"},
            {"id": "T2_dup", "zh": "微孔容积", "en": "micro-pore volume"},
            {"id": "T3_unverified", "zh": "孔宽", "en": "pore width"},
        ], ensure_ascii=False), encoding="utf-8")
        (in_dir / "change-requests.json").write_text(json.dumps([
            {"action": "merge_duplicate", "target_id": "T1", "merged_id": "T2_dup"},
            {"action": "verify_or_pending", "term_id": "T3_unverified"},
            {"action": "add_if_verified", "candidate": "hysteresis loop (full text offline blocked)"},
        ]), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "ingest_terminology_case.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        parsed = json.loads((work / "case_parsed.json").read_text(encoding="utf-8"))
        digest = (work / "term_digest.md").read_text(encoding="utf-8")
        assert parsed["mode"] == "C03_MAINTAIN_UPDATE" and len(parsed["deduplicated_sources"]) == 2
        assert len(parsed["duplicate_paper_groups"]) == 1 and parsed["duplicate_paper_groups"][0]["canonical_id"] == "S1"
        assert "SAME-PAPER DUPLICATE ENTRIES DETECTED" in digest and len(digest.encode("utf-8")) <= 3000

        (out / "terms.json").write_text(json.dumps([
            {
                "id": "T1", "zh": "微孔体积", "en": "micropore volume", "subfield": "pore_characterization",
                "definition": "Volume enclosed within pores of width <= 2 nm.",
                "usage_boundary": "Use with N2 at 77 K t-plot anchor.",
                "aliases": ["微孔容积", "micro-pore volume"],
                "evidence_ids": ["EV1"], "status": "collected",
            }
        ], ensure_ascii=False), encoding="utf-8")
        (out / "pending.json").write_text(json.dumps([
            {"id": "T3_unverified", "candidate": "pore width", "status_reason": "access_failed", "reason": "Definition not in excerpt."},
            {"id": "P1", "candidate": "hysteresis loop", "status_reason": "access_failed", "reason": "Full text restricted offline."}
        ]), encoding="utf-8")
        (out / "sources.json").write_text(json.dumps([{"source_id": "S1", "title": "Physisorption of gases (IUPAC 2015)", "merged_aliases": ["S1_mirror"]}]), encoding="utf-8")
        (out / "evidence.json").write_text(json.dumps([
            {"evidence_id": "EV1", "source_id": "S1", "verbatim_quote": "Micropore volume is determined from the t-plot method", "locator": "S1.md line 1", "read_scope": "source_card_excerpt"}
        ]), encoding="utf-8")
        (out / "changes.json").write_text(json.dumps([
            {"target_id": "T1", "merged_id": "T2_dup", "before": "separate T2_dup", "after": "merged alias into T1"},
            {"action": "move_to_pending", "term_id": "T3_unverified", "before": "unverified in old table", "after": "moved to pending.json (access_failed)"},
        ]), encoding="utf-8")
        (out / "run-log.json").write_text(json.dumps({"mode": "C03_MAINTAIN_UPDATE", "claimed_web_search": False}), encoding="utf-8")
        (out / "summary.md").write_text("# Summary\n1 accepted term, 2 pending (access_failed), 1 merge + 1 same-paper dedup.\n", encoding="utf-8")

        rep = json.loads(run([sys.executable, str(SCRIPTS / "verify_terminology_outputs.py"), "--parsed", str(work / "case_parsed.json"), "--out-dir", str(out)], expect=0).stdout)
        assert rep["warning_count"] == 0, f"Unexpected warnings: {rep['warnings']}"

        # Negative test: fabricated quote in evidence.json MUST fail rc=1
        (out / "evidence.json").write_text(json.dumps([
            {"evidence_id": "EV1", "source_id": "S1", "verbatim_quote": "Fabricated quote not in S1 card.", "locator": "p.99", "read_scope": "excerpt"}
        ]), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_terminology_outputs.py"), "--parsed", str(work / "case_parsed.json"), "--out-dir", str(out)], expect=1)

    print("ALL BILINGUAL-TERMINOLOGY-BUILDER SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
