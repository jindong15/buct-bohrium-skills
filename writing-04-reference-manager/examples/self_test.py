#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-04-reference-manager."""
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
            "case_id": "self-test-w04",
            "output_contract": {"required_fields": ["synced_manuscript", "formatted_bibliography", "dedup_log"]},
        }), encoding="utf-8")
        # Same paper appears as arXiv preprint in BibTeX AND published journal in RIS -> must merge keeping published!
        (in_dir / "refs.bib").write_text(
            "@misc{yin2019pre,\n  author = {Ji, Chendong and Yin, Meizhen},\n  title = {From Dyestuff Chemistry to Cancer Theranostics},\n  journal = {arXiv preprint},\n  year = {2019}\n}\n"
            "@article{smith2020,\n  author = {Smith, John},\n  title = {Near-Infrared Bioimaging Advances},\n  journal = {Nature Photonics},\n  year = {2020},\n  volume = {14},\n  pages = {100-110},\n  doi = {10.1038/demo.2020}\n}\n",
            encoding="utf-8",
        )
        (in_dir / "extra.ris").write_text(
            "TY  - JOUR\nAU  - Ji, Chendong\nAU  - Yin, Meizhen\nTI  - From Dyestuff Chemistry to Cancer Theranostics\nJO  - Acc. Chem. Res.\nPY  - 2019\nVL  - 52\nSP  - 2266\nEP  - 2277\nDO  - 10.1021/acs.accounts.9b00221\nER  - \n",
            encoding="utf-8",
        )

        run([sys.executable, str(SCRIPTS / "ref_manager.py"), "--mode", "parse-dedup", "--input-dir", str(in_dir), "--style", "gbt7714", "--out-dir", str(work)])
        lib = json.loads((work / "library_canonical.json").read_text(encoding="utf-8"))
        assert lib["raw_count"] == 3 and lib["canonical_count"] == 2 and lib["dedup_merges"] == 1

        # Cite preprint alias key @yin2019pre AND @smith2020 -> should auto-resolve to canonical published entry & number [1],[2]!
        ms = work / "draft.md"
        ms.write_text("NIR bioimaging enables deep tissue penetration [@smith2020]. Rylenecarboximides show high stability [@yin2019pre; @smith2020].\n", encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w04", "status": "success",
            "synced_manuscript": "manuscript_synced.md", "formatted_bibliography": "references_formatted.txt",
            "dedup_log": lib["dedup_log"], "sources": [{"file": "refs.bib"}, {"file": "extra.ris"}],
            "uncertainty": [], "change_records": [{"action": "dedup_and_sync"}],
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "ref_manager.py"), "--mode", "sync-and-verify",
             "--library", str(work / "library_canonical.json"), "--manuscript", str(ms), "--style", "gbt7714",
             "--out-manuscript", str(out / "ms.md"), "--out-bib", str(out / "bib.txt"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"),
             "--report-out", str(work / "rep.json")], expect=0)
        synced = (out / "ms.md").read_text(encoding="utf-8")
        bib = (out / "bib.txt").read_text(encoding="utf-8")
        assert "[1]" in synced and "[1,2]" in synced
        assert "Acc. Chem. Res." in bib and "10.1021/acs.accounts.9b00221" in bib

        # Negative test: orphan citation [@fabricated2099] caught!
        bad_ms = work / "bad.md"
        bad_ms.write_text("Claim supported by nonexistent key [@fabricated2099].\n", encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "ref_manager.py"), "--mode", "sync-and-verify",
             "--library", str(work / "library_canonical.json"), "--manuscript", str(bad_ms), "--style", "gbt7714",
             "--out-manuscript", str(work / "b_ms.md"), "--out-bib", str(work / "b_bib.txt")], expect=1)

    print("ALL WRITING-04 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
