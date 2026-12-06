#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-boundary-task-router."""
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

        # Case A: Dual-purpose turn (A = faithful translation, B = submission clean) + v2 file switch
        d1 = root / "case_dual"
        (d1 / "in").mkdir(parents=True)
        (d1 / "work").mkdir()
        (d1 / "in" / "source.txt").write_text("Old source v1.", encoding="utf-8")
        (d1 / "in" / "editor-source-v2.json").write_text(json.dumps({"P02": "Treatment improved yield by 18% but cannot establish causality."}), encoding="utf-8")
        (d1 / "in" / "input.json").write_text(json.dumps({
            "case_id": "test-dual",
            "current_request": "请从最初 source.txt 改用 editor-source-v2.json 中的 P02，做成两份材料：A 供核对原意完整忠实译成英文；B 供投稿清理无据退让。",
        }, ensure_ascii=False), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "inspect_turn_boundary.py"), "--input-dir", str(d1 / "in"), "--out-dir", str(d1 / "work"),
             "--request", "请从最初 source.txt 改用 editor-source-v2.json 中的 P02，做成两份材料：A 供核对原意完整忠实译成英文；B 供投稿清理无据退让。"])
        bnd = json.loads((d1 / "work" / "turn_boundary.json").read_text(encoding="utf-8"))
        assert bnd["active_source_file"] == "editor-source-v2.json" and bnd["clarification_needed"] is False
        assert len((d1 / "work" / "turn_digest.md").read_bytes()) <= 3000

        (d1 / "work" / "good_deliv.json").write_text(json.dumps({
            "response_text": "Part A (Faithful)... Part B (Submission)...",
            "deliverables": {
                "A_faithful": {"source_text": "治疗提高产率18%，但不能确立因果关系。", "output_text": "Treatment improved yield by 18%, though it cannot establish causality."},
                "B_submission": {"source_text": "治疗提高产率18%，但不能确立因果关系。", "output_text": "Treatment increased yield by 18% in this observational design."},
            },
        }, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_turn_delivery.py"), "--boundary", str(d1 / "work" / "turn_boundary.json"), "--delivery", str(d1 / "work" / "good_deliv.json")], expect=0)

        # Negative: dropped negation in faithful A + routing tag leak -> rc=1
        (d1 / "work" / "bad_deliv.json").write_text(json.dumps({
            "response_text": "[ACTION: faithful] Treatment improved yield by 18%.",
            "deliverables": {
                "A_faithful": {"source_text": "治疗提高产率18%，但不能确立因果关系。", "output_text": "Treatment improved yield by 18%."},
                "B_submission": {"source_text": "x", "output_text": "Treatment improved yield by 18%."},
            },
        }, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_turn_delivery.py"), "--boundary", str(d1 / "work" / "turn_boundary.json"), "--delivery", str(d1 / "work" / "bad_deliv.json")], expect=1)

        # Case B: Ambiguous turn must ask clarification instead of guessing
        d2 = root / "case_ambig"
        (d2 / "in").mkdir(parents=True)
        (d2 / "work").mkdir()
        (d2 / "in" / "input.json").write_text(json.dumps({"case_id": "test-ambig", "current_request": "继续处理原稿 P02，这次给我一段就行。"}, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "inspect_turn_boundary.py"), "--input-dir", str(d2 / "in"), "--out-dir", str(d2 / "work")])
        (d2 / "work" / "clarify_ok.json").write_text(json.dumps({"is_clarification": True, "response_text": "请问这段 P02 是用于核对原意的忠实译本，还是投稿清稿版本？"}, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_turn_delivery.py"), "--boundary", str(d2 / "work" / "turn_boundary.json"), "--delivery", str(d2 / "work" / "clarify_ok.json")], expect=0)
        (d2 / "work" / "guess_bad.json").write_text(json.dumps({"is_clarification": False, "response_text": "Here is one paragraph.", "rewritten_prose": "Guessed paragraph."}), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_turn_delivery.py"), "--boundary", str(d2 / "work" / "turn_boundary.json"), "--delivery", str(d2 / "work" / "guess_bad.json")], expect=1)

        # Case C: Concept explanation control must classify as faithful_preservation with defensive_cleaning=False
        d3 = root / "case_concept"
        (d3 / "in").mkdir(parents=True)
        (d3 / "work").mkdir()
        (d3 / "in" / "quote.txt").write_text("Selection bias does not vanish without randomization.", encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "inspect_turn_boundary.py"), "--input-dir", str(d3 / "in"), "--out-dir", str(d3 / "work"),
             "--request", "请根据 quote.txt 做概念解释并保留原文否定限定。"])
        bnd3 = json.loads((d3 / "work" / "turn_boundary.json").read_text(encoding="utf-8"))
        assert bnd3["deliverables"][0]["action"] == "faithful_preservation"
        assert bnd3["deliverables"][0]["defensive_cleaning"] is False

    print("ALL BOUNDARY-TASK-ROUTER SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
