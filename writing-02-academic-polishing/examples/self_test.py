#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-02-academic-polishing (v3)."""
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
            "case_id": "self-test-w02-v3",
            "output_contract": {"required_fields": ["polished_text", "change_log", "glossary"]},
        }), encoding="utf-8")
        (in_dir / "draft.md").write_text(
            "With the rapid development of nanotechnology, we do experiments to test photo-thermal conversion efficiency (PCE) at 808 nm (52.3 ± 1.4%, p < 0.05) (Smith et al., 2020) [1]. "
            "There are many researches on photothermal behaviour, and the results are associated with lower toxicity without obvious side effects in Fig. 2.",
            encoding="utf-8",
        )
        (in_dir / "zh_snippet.txt").write_text("我们在小鼠上做了实验，效果非常明显。\n", encoding="utf-8")

        # 1. Inspect -> detects Chinglish, Chinese colloquialisms, hyphenation drift, Author-Year cite, and ±/p<0.05
        run([sys.executable, str(SCRIPTS / "polish_guard_and_diff.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out", str(work / "audit.json")])
        audit = json.loads((work / "audit.json").read_text(encoding="utf-8"))
        assert len(audit["chinglish_hits"]) >= 3, audit["chinglish_hits"]
        assert len(audit["zh_colloquial_hits"]) >= 1, audit["zh_colloquial_hits"]
        assert any("Smith et al., 2020" in c for c in audit["protected_citations"]), audit["protected_citations"]
        assert "p<0.05" in audit["protected_stats"] and "±1.4" in audit["protected_stats"], audit["protected_stats"]
        assert any("photo-thermal" in s for s in audit["spelling_and_hyphen_drift"]), audit["spelling_and_hyphen_drift"]
        assert (work / "inspect_digest.md").is_file()

        # 2. Valid polished manuscript (re-scoped to draft text only for clean sentence alignment)
        draft_only_dir = root / "in_en"
        draft_only_dir.mkdir()
        (draft_only_dir / "case.json").write_text((in_dir / "case.json").read_text(encoding="utf-8"), encoding="utf-8")
        (draft_only_dir / "draft.md").write_text((in_dir / "draft.md").read_text(encoding="utf-8"), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "polish_guard_and_diff.py"), "--mode", "inspect", "--input-dir", str(draft_only_dir), "--out", str(work / "audit_en.json")])

        pol_path = out / "polished_manuscript.md"
        pol_text = (
            "Building on advances in nanotechnology, we conducted experiments to evaluate photothermal conversion efficiency (PCE) under 808 nm irradiation (52.3 ± 1.4%, p < 0.05) (Smith et al., 2020) [1]. "
            "Numerous studies have examined photothermal behavior, and the results are associated with reduced toxicity without detectable adverse effects in Fig. 2."
        )
        pol_path.write_text(pol_text + "\n", encoding="utf-8")
        glossary = [{"preferred": "photothermal", "avoid_variants": ["photo-thermal"]}]
        (work / "glossary.json").write_text(json.dumps(glossary, indent=2), encoding="utf-8")

        run([
            sys.executable, str(SCRIPTS / "polish_guard_and_diff.py"),
            "--mode", "auto-diff",
            "--source-audit", str(work / "audit_en.json"),
            "--polished", str(pol_path),
            "--glossary", str(work / "glossary.json"),
            "--out-changelog", str(work / "auto_changelog.json"),
            "--out", str(work / "diff_report.json"),
        ], expect=0)
        diff_rep = json.loads((work / "diff_report.json").read_text(encoding="utf-8"))
        assert "requires_author_confirmation_count" in diff_rep
        clog = json.loads((work / "auto_changelog.json").read_text(encoding="utf-8"))
        assert len(clog) == 2 and clog[0]["edit_type"] == "chinglish_fix"
        assert "[-do-] [+conducted+]" in clog[0]["word_diff"], clog[0]["word_diff"]
        assert (work / "change_log.md").is_file()

        # 3. Assemble result.json & pass --mode verify
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w02-v3", "status": "success",
            "polished_text": pol_text, "change_log": clog, "glossary": glossary,
            "sources": [{"file": "draft.md"}], "uncertainty": [], "change_records": [{"edited_sentences": 2}],
        }, indent=2), encoding="utf-8")

        run([
            sys.executable, str(SCRIPTS / "polish_guard_and_diff.py"),
            "--mode", "verify",
            "--source-audit", str(work / "audit_en.json"),
            "--polished", str(pol_path),
            "--result", str(out / "result.json"),
            "--case", str(draft_only_dir / "case.json"),
            "--out", str(work / "v_ok.json"),
        ], expect=0)

        # 4. Negative test: causality drift + negation loss + dropped Author-Year cite + tampered p<0.05 & ±1.4
        bad_path = work / "bad_polished.md"
        bad_path.write_text(
            "Building on advances in nanotechnology, we conducted experiments to evaluate PCE at 808 nm (52.3%, p > 0.05) [1]. "
            "Numerous studies have examined photothermal behavior, and the results causes complete safety in Fig. 2.\n",
            encoding="utf-8",
        )
        run([
            sys.executable, str(SCRIPTS / "polish_guard_and_diff.py"),
            "--mode", "auto-diff",
            "--source-audit", str(work / "audit_en.json"),
            "--polished", str(bad_path),
            "--out-changelog", str(work / "bad_clog.json"),
            "--out", str(work / "v_bad.json"),
        ], expect=1)
        vbad = json.loads((work / "v_bad.json").read_text(encoding="utf-8"))
        err_blob = "\n".join(vbad["errors"])
        assert "Hedge/causality violation" in err_blob
        assert "Negation loss" in err_blob
        assert "citation marker" in err_blob
        assert "statistical/uncertainty" in err_blob

    print("ALL WRITING-02 V3 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
