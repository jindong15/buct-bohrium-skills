#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-defensive-hedging-cleaner."""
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
            "Although these findings might seem applicable to all situations universally, extreme caution is required. "
            "Moreover, other unmeasured confounders and unknown confounding factors may completely invalidate any interpretation. "
            "No significant difference was observed in diastolic BP (p = 0.41), and results remain limited by 18-day short follow-up. "
            "Future trials should evaluate long-term outcomes.\n\n"
            "LOCKED TRANSLATION PARAGRAPH: Do not modify this verbatim reference note."
        )
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-dw02",
            "study_records": records,
            "draft": draft,
            "locked_sections": ["LOCKED TRANSLATION PARAGRAPH: Do not modify this verbatim reference note."],
            "output_contract": {"required_fields": ["case_id", "result", "evidence", "status", "uncertainties"]},
        }, ensure_ascii=False), encoding="utf-8")

        # 1. Analyze
        run([sys.executable, str(SCRIPTS / "analyze_defensive_hedging.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        digest = (work / "hedging_digest.md").read_text(encoding="utf-8")
        analysis = json.loads((work / "analysis.json").read_text(encoding="utf-8"))
        assert "non-randomized" in digest and "No significant difference" in digest and len(digest.encode("utf-8")) <= 3000
        assert "case.json" in (analysis.get("source_hashes") or {})
        assert analysis["protected_invariants"].get("author_future_suggestions")

        # 2. Good surgical revision (uses equivalent phrasing "did not differ" for negative result, keeps all boundaries & locked paragraph)
        good_text = (
            "In this non-randomized retrospective cohort (n=120), treatment reduced systolic BP by 12.4 mmHg (p = 0.004). "
            "Diastolic BP did not differ between groups (p = 0.41), and interpretation remains bounded by the 18-day short follow-up. "
            "Future trials should evaluate long-term outcomes.\n\n"
            "LOCKED TRANSLATION PARAGRAPH: Do not modify this verbatim reference note."
        )
        good_bundle = {
            "revised_text": good_text,
            "evidence": [{
                "original_span": "Although these findings might seem applicable to all situations universally... unmeasured confounders...",
                "revised_span": "Removed strawman universal claim and ungrounded confounder speculation.",
                "basis_and_boundary": "Absent from study_records; preserved non-randomized cohort, null diastolic BP, 18-day follow-up, and future trials suggestion.",
            }],
            "status": "success",
            "uncertainties": [],
        }
        (work / "good_rev.json").write_text(json.dumps(good_bundle, ensure_ascii=False), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-dw02",
            "result": {"text": good_text},
            "evidence": good_bundle["evidence"],
            "status": "success",
            "uncertainties": [],
        }, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_revision_boundaries.py"),
             "--analysis", str(work / "analysis.json"), "--revision", str(work / "good_rev.json"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=0)

        # 3. Clean no-op preservation
        noop_bundle = {"revised_text": draft, "no_op_justified": True, "evidence": [], "status": "success", "uncertainties": []}
        (work / "noop.json").write_text(json.dumps(noop_bundle, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_revision_boundaries.py"),
             "--analysis", str(work / "analysis.json"), "--revision", str(work / "noop.json"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=0)

        # 4. Bad revision deleting non-randomized + negative result -> MUST fail rc=1
        bad_text = "Treatment reduced systolic BP by 12.4 mmHg (p = 0.004)."
        (work / "bad_rev.json").write_text(json.dumps({"revised_text": bad_text, "evidence": [{"change": "too aggressive"}]}), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_revision_boundaries.py"),
             "--analysis", str(work / "analysis.json"), "--revision", str(work / "bad_rev.json"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=1)

    print("ALL DEFENSIVE-HEDGING-CLEANER SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
