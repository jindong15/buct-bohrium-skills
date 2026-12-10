#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-defensive-hedging-cleaner (v4)."""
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

        records = (
            "Non-randomized retrospective cohort (n=120). Treatment reduced systolic BP by 12.4 mmHg (p = 0.004). "
            "No significant difference was observed in diastolic BP (p = 0.41). Limitation: 18-day short follow-up. "
            "Future trials should evaluate long-term outcomes."
        )
        draft = (
            "Treatment reduced systolic BP by 12.4 mmHg (p = 0.004) in this non-randomized retrospective cohort (n=120). "
            "Although these findings cannot guarantee 100% universal applicability across every population, they might merely reflect chance. "
            "Moreover, unmeasured lifestyle confounders may completely invalidate any interpretation. "
            "No significant difference was observed in diastolic BP (p = 0.41), and results remain limited by 18-day short follow-up. "
            "Future trials should evaluate long-term outcomes.\n\n"
            "LOCKED TRANSLATION PARAGRAPH: Do not modify this verbatim reference note."
        )
        (in_dir / "task.md").write_text("Deliver DW02 result.json with evidence.", encoding="utf-8")
        (in_dir / "study_records.txt").write_text(records, encoding="utf-8")
        # Filename contains BOTH 'manuscript' and 'materials' -> must still classify as draft_text!
        (in_dir / "manuscript_materials.md").write_text(draft, encoding="utf-8")
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-dw02-v4",
            "locked_sections": ["LOCKED TRANSLATION PARAGRAPH: Do not modify this verbatim reference note."],
            "output_contract": {"required_fields": ["case_id", "result", "evidence", "status", "uncertainties"]},
        }, ensure_ascii=False), encoding="utf-8")

        # 1. Analyze -> verify task.md read, draft_text non-empty, expanded self-sabotage & lifestyle confounder detected
        run([sys.executable, str(SCRIPTS / "analyze_defensive_hedging.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        digest = (work / "hedging_digest.md").read_text(encoding="utf-8")
        analysis = json.loads((work / "analysis.json").read_text(encoding="utf-8"))
        assert analysis["paragraph_count"] == 2 and "DW02" in analysis["editing_instructions"]
        hits_all = [h["kind"] for c in analysis["candidate_flags"] for h in c["hedging_hits"]]
        assert "stacked_timid_boilerplate" in hits_all and "ungrounded_confounder" in hits_all, hits_all
        assert "non-randomized" in digest and len(digest.encode("utf-8")) <= 3000

        # 2. Direct --revised + --result verification (no --revision bundle needed!), even though strawman "100%" was removed!
        good_text = (
            "In this non-randomized retrospective cohort (n=120), treatment reduced systolic BP by 12.4 mmHg (p = 0.004). "
            "Diastolic BP did not differ between groups (p = 0.41), and interpretation remains bounded by the 18-day short follow-up. "
            "Future trials should evaluate long-term outcomes.\n\n"
            "LOCKED TRANSLATION PARAGRAPH: Do not modify this verbatim reference note."
        )
        rev_md = out / "revised_discussion.md"
        rev_md.write_text(good_text + "\n", encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-dw02-v4",
            "result": {"text": good_text},
            "evidence": [{
                "original_span": "cannot guarantee 100% universal applicability... might merely reflect chance... unmeasured lifestyle confounders",
                "revised_span": "Removed strawman 100% claim, preemptive self-sabotage, and ungrounded lifestyle confounder speculation.",
                "basis_and_boundary": "Absent from study_records; kept non-randomized cohort, null diastolic BP (p=0.41), 18-day follow-up, and future trials suggestion.",
            }],
            "status": "success",
            "uncertainties": [],
        }, ensure_ascii=False), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "verify_revision_boundaries.py"),
             "--analysis", str(work / "analysis.json"), "--revised", str(rev_md),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=0)

        # 3. Direct --result-only verify (with residual preemptive self-sabotage warning check)
        warn_res = work / "warn_result.json"
        warn_res.write_text(json.dumps({
            "case_id": "self-test-dw02-v4",
            "result": {"text": good_text.replace("short follow-up.", "short follow-up, though results might merely reflect chance.")},
            "evidence": [{"note": "partial cleanup"}],
            "status": "success", "uncertainties": [],
        }, ensure_ascii=False), encoding="utf-8")
        rep_w = json.loads(run([sys.executable, str(SCRIPTS / "verify_revision_boundaries.py"),
             "--analysis", str(work / "analysis.json"), "--result", str(warn_res),
             "--case", str(in_dir / "case.json")], expect=0).stdout)
        assert any("self-sabotage" in w for w in rep_w["warnings"]), rep_w["warnings"]

        # 4. Negative test: deleting non-randomized + p = 0.41 -> MUST fail rc=1
        bad_text = "Treatment reduced systolic BP by 12.4 mmHg (p = 0.004)."
        (work / "bad_rev.json").write_text(json.dumps({"revised_text": bad_text, "evidence": [{"change": "too aggressive"}]}), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_revision_boundaries.py"),
             "--analysis", str(work / "analysis.json"), "--revision", str(work / "bad_rev.json"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=1)

    print("ALL DEFENSIVE-HEDGING-CLEANER V4 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
