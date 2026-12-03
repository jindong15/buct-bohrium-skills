#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for reading-03-literature-translator."""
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
            "case_id": "self-test-r03",
            "output_contract": {"required_fields": ["glossary", "aligned_segments", "bilingual_markdown"]},
        }), encoding="utf-8")
        (in_dir / "paper.json").write_text(json.dumps({
            "paragraphs": [
                {"paragraph_id": "p1", "section": "Abstract", "text": "Photothermal conversion efficiency (PCE) reached 42.5% under 808 nm irradiation [1]."},
                {"paragraph_id": "p2", "section": "Results", "text": "However, PCE did not significantly degrade after 5 cycles, which may suggest high stability [2]."},
            ]
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "segment_and_glossary.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        assert (work / "translation_digest.md").is_file()
        digest = (work / "translation_digest.md").read_text(encoding="utf-8")
        assert "self-test-r03" in digest and len(digest.encode("utf-8")) <= 3000, digest
        gloss = {"entries": [{"source_term": "Photothermal conversion efficiency", "acronym": "PCE", "target_term": "光热转换效率"}]}
        (work / "glossary_locked.json").write_text(json.dumps(gloss, ensure_ascii=False), encoding="utf-8")

        good_trn = {"segments": [
            {"para_id": "p1", "translated_text": "在 808 nm 辐照下，光热转换效率（PCE）达到 42.5% [1]。"},
            {"para_id": "p2", "translated_text": "然而，经过 5 次循环后，光热转换效率（PCE）并未显著衰减，这可能提示其具有高稳定性 [2]。"},
        ]}
        (work / "good.json").write_text(json.dumps(good_trn, ensure_ascii=False), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-r03",
            "status": "success",
            "glossary": gloss["entries"],
            "aligned_segments": good_trn["segments"],
            "bilingual_markdown": "ok",
            "sources": [{"file": "paper.json"}],
            "uncertainty": [],
            "change_records": [{"action": "glossary_lock", "count": 1}],
        }, ensure_ascii=False), encoding="utf-8")

        # Positive pass
        run([sys.executable, str(SCRIPTS / "verify_translation_fidelity.py"),
             "--segments", str(work / "segments.json"), "--translation", str(work / "good.json"),
             "--glossary", str(work / "glossary_locked.json"), "--result", str(out / "result.json"),
             "--case", str(in_dir / "case.json")], expect=0)

        # Negative test: altered number (42.5 -> 45.2) & dropped citation [1] caught!
        bad_trn = {"segments": [
            {"para_id": "p1", "translated_text": "在 808 nm 辐照下，光热转换效率（PCE）达到 45.2%。"},
            {"para_id": "p2", "translated_text": "然而，经过 5 次循环后，效率绝对证明高稳定 [2]。"},
        ]}
        (work / "bad.json").write_text(json.dumps(bad_trn, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_translation_fidelity.py"),
             "--segments", str(work / "segments.json"), "--translation", str(work / "bad.json"),
             "--glossary", str(work / "glossary_locked.json")], expect=1)

    print("ALL READING-03 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
