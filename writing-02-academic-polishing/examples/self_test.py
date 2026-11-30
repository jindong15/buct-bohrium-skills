#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-02-academic-polishing."""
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
            "case_id": "self-test-w02",
            "output_contract": {"required_fields": ["polished_text", "change_log", "glossary"]},
        }), encoding="utf-8")
        (in_dir / "draft.md").write_text(
            "In this paper, we do experiments to test photothermal conversion efficiency (PCE) at 808 nm [1]. "
            "The results may suggest that PDI-1 did not show obvious toxicity in Fig. 2.",
            encoding="utf-8",
        )

        run([sys.executable, str(SCRIPTS / "polish_guard_and_diff.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out", str(work / "audit.json")])

        good = {
            "polished_text": "In this study, we conducted experiments to evaluate the photothermal conversion efficiency (PCE) under 808 nm irradiation [1]. The results suggest that PDI-1 did not exhibit detectable toxicity in Fig. 2.",
            "glossary": [{"preferred": "photothermal conversion efficiency (PCE)", "avoid_variants": ["photo-thermal efficiency"]}],
            "change_log": [
                {"sentence_id": "S001", "original": "In this paper, we do experiments to test photothermal conversion efficiency (PCE) at 808 nm [1].", "revised": "In this study, we conducted experiments to evaluate the photothermal conversion efficiency (PCE) under 808 nm irradiation [1].", "edit_type": "collocation", "rationale": "Replace informal 'do experiments to test' with standard academic collocation 'conducted experiments to evaluate'."},
                {"sentence_id": "S002", "original": "The results may suggest that PDI-1 did not show obvious toxicity in Fig. 2.", "revised": "The results suggest that PDI-1 did not exhibit detectable toxicity in Fig. 2.", "edit_type": "register", "rationale": "Formalize 'show obvious toxicity' while preserving hedged claim and negation."},
            ],
        }
        (work / "good.json").write_text(json.dumps(good, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w02", "status": "success", **good,
            "sources": [{"file": "draft.md"}], "uncertainty": [], "change_records": [{"edited_sentences": 2}],
        }, indent=2), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "polish_guard_and_diff.py"), "--mode", "verify",
             "--source-audit", str(work / "audit.json"), "--bundle", str(work / "good.json"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"), "--out", str(work / "v_ok.json")], expect=0)

        # Negative test: hedge strengthened ('may suggest' -> 'conclusively demonstrates') & dropped negation caught!
        bad = json.loads(json.dumps(good))
        bad["change_log"][1]["revised"] = "The results conclusively demonstrates that PDI-1 exhibits complete safety in Fig. 2."
        (work / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "polish_guard_and_diff.py"), "--mode", "verify",
             "--source-audit", str(work / "audit.json"), "--bundle", str(work / "bad.json"),
             "--out", str(work / "v_bad.json")], expect=1)

    print("ALL WRITING-02 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
