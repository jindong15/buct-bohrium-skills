#!/usr/bin/env python3
"""Zero-dependency self-test for writing-12-bilingual-writing."""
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
            "case_id": "self-test-w12",
            "output_contract": {"required_fields": ["aligned_segments", "glossary", "bilingual_markdown"]},
        }), encoding="utf-8")
        # Bilingual test corpus: ZH->EN paragraph with 万 unit + hedge
        (in_dir / "draft.md").write_text(
            "## Method\n\n我们测试了纳米颗粒的光热转换效率（PCE），在2万次循环后未发现明显衰减（Fig. 1），结果提示其可能适用于长期治疗 [1]。\n",
            encoding="utf-8",
        )

        run([sys.executable, str(SCRIPTS / "bilingual_toolkit.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out-dir", str(work)])
        assert (work / "inspect_digest.md").is_file()
        segs = json.loads((work / "segments.json").read_text(encoding="utf-8"))
        assert len(segs["segments"]) == 2

        glossary = [{"source_term": "光热转换效率", "target_term": "photothermal conversion efficiency", "acronym": "PCE"}]
        (work / "gloss.json").write_text(json.dumps(glossary, ensure_ascii=False, indent=2), encoding="utf-8")

        good_trn = {
            "segments": [
                {"para_id": "P0001", "translated_text": "## Method"},
                {"para_id": "P0002", "translated_text": "We evaluated the photothermal conversion efficiency (PCE) of the nanoparticles and observed no significant degradation after 20,000 cycles (Fig. 1), suggesting potential suitability for long-term therapy [1]."},
            ]
        }
        (work / "trn_ok.json").write_text(json.dumps(good_trn, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w12", "status": "success",
            "aligned_segments": good_trn["segments"], "glossary": glossary,
            "bilingual_markdown": "bilingual_manuscript.md",
            "sources": [{"file": "draft.md"}], "uncertainty": [], "change_records": [{"direction": "zh2en"}],
        }), encoding="utf-8")

        run([
            sys.executable, str(SCRIPTS / "bilingual_toolkit.py"),
            "--mode", "verify",
            "--segments", str(work / "segments.json"),
            "--translation", str(work / "trn_ok.json"),
            "--glossary", str(work / "gloss.json"),
            "--result", str(out / "result.json"),
            "--case", str(in_dir / "case.json"),
            "--export-md", str(out / "bilingual_manuscript.md"),
            "--out", str(work / "rep_ok.json"),
        ], expect=0)
        assert (out / "bilingual_manuscript.md").is_file()

        # Negative test: hedge distortion (提示 -> conclusively proves) + dropped citation
        bad_trn = json.loads(json.dumps(good_trn))
        bad_trn["segments"][1]["translated_text"] = "We evaluated photothermal conversion efficiency (PCE) after 20,000 cycles (Fig. 1), which conclusively proves suitability."
        (work / "trn_bad.json").write_text(json.dumps(bad_trn, ensure_ascii=False, indent=2), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "bilingual_toolkit.py"),
            "--mode", "verify",
            "--segments", str(work / "segments.json"),
            "--translation", str(work / "trn_bad.json"),
            "--glossary", str(work / "gloss.json"),
            "--out", str(work / "rep_bad.json"),
        ], expect=1)

    print("ALL WRITING-12 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
