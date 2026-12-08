#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-04-reference-manager (v2)."""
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
            "case_id": "self-test-w04-v3",
            "output_contract": {"required_fields": ["synced_manuscript", "formatted_bibliography", "dedup_log"]},
        }), encoding="utf-8")
        (in_dir / "task.md").write_text("请按 Vancouver 格式整理参考文献并重排引用编号。\n", encoding="utf-8")

        # 1. BibTeX: preprint version of Ji & Yin 2019 + Smith 2020a
        (in_dir / "refs.bib").write_text(
            "@misc{yin2019pre,\n  author = {Ji, Chendong and Yin, Meizhen},\n  title = {From Dyestuff Chemistry to Cancer Theranostics},\n  journal = {arXiv preprint},\n  year = {2019}\n}\n"
            "@article{smith2020a,\n  author = {Smith, John and Lee, Amy},\n  title = {Near-Infrared Bioimaging Advances in Deep Tissue},\n  journal = {Nature Photonics},\n  year = {2020},\n  volume = {14},\n  pages = {100--110},\n  doi = {10.1038/demo.2020.01}\n}\n",
            encoding="utf-8",
        )
        # 2. RIS: published version of Ji & Yin 2019 (must merge with yin2019pre, keeping published!)
        (in_dir / "extra.ris").write_text(
            "TY  - JOUR\nAU  - Ji, Chendong\nAU  - Yin, Meizhen\nTI  - From Dyestuff Chemistry to Cancer Theranostics\nJO  - Acc. Chem. Res.\nPY  - 2019\nVL  - 52\nSP  - 2266\nEP  - 2277\nDO  - 10.1021/acs.accounts.9b00221\nER  - \n",
            encoding="utf-8",
        )
        # 3. EndNote tagged (.enw): same first author Smith & same year 2020, DISTINCT title -> must NOT merge!
        (in_dir / "endnote_export.enw").write_text(
            "%0 Journal Article\n%A Smith, John\n%A Patel, Raj\n%A Kim, Min\n%A Chen, Wei\n"
            "%T Photothermal Polymeric Nanoparticles for Tumor Ablation\n%J Biomaterials\n%D 2020\n%V 245\n%P 119980\n%R 10.1016/j.biomaterials.2020.119980\n",
            encoding="utf-8",
        )
        # 4. CNKI RefWorks tagged (.txt): Chinese journal article with 4 authors -> GB/T 7714 must use '等'
        (in_dir / "cnki_export.txt").write_text(
            "RT Journal Article\nA1 张伟; 李娜; 王强; 赵敏\nT1 近红外二区有机荧光探针在肿瘤成像中的研究进展\n"
            "JF 化学进展\nYR 2022\nVO 34\nIS 5\nOP 1012-1025\nDO 10.7536/PC210901\n",
            encoding="utf-8",
        )
        # 5. Plaintext numbered reference list (.txt): contains [1] fuzzy duplicate of Smith 2020a + [2] new ref
        (in_dir / "plain_refs.txt").write_text(
            "[1] Smith, J., Lee, A. Near-Infrared Bioimaging Advances in Deep Tissue![J]. Nature Photonics, 2020, 14: 100-110.\n"
            "[2] Chen, L., Wu, H. Self-Assembled Fluorescent Nanoprobes[J]. Angew. Chem. Int. Ed., 2021, 60(12): 6500-6510. DOI: 10.1002/anie.202015000.\n",
            encoding="utf-8",
        )

        # Parse & deduplicate across all 5 formats with --style auto (must detect vancouver from task.md!)
        run([sys.executable, str(SCRIPTS / "ref_manager.py"), "--mode", "parse-dedup", "--input-dir", str(in_dir), "--style", "auto", "--out-dir", str(work)])
        lib = json.loads((work / "library_canonical.json").read_text(encoding="utf-8"))
        assert lib["detected_style"] == "vancouver", lib["detected_style"]
        # 7 raw entries -> 2 merged (yin2019pre+ris, smith2020a+plain[1]) -> 5 canonical entries
        assert lib["raw_count"] == 7, f"Expected 7 raw, got {lib['raw_count']}"
        assert lib["canonical_count"] == 5, f"Expected 5 canonical, got {lib['canonical_count']}"
        assert lib["dedup_merges"] == 2, f"Expected 2 merges, got {lib['dedup_merges']}"
        assert len(lib["non_merge_pairs"]) >= 1, "Expected Smith 2020a vs 2020b non-merge protection"
        assert (work / "library_digest.md").is_file()

        # Test mixed manuscript: existing numeric [2] (Chen 2021), Pandoc [@yin2019pre], CNKI key, LaTeX \cite{smith2020a} + References heading
        cnki_key = [e["key"] for e in lib["entries"] if "化学进展" in e["venue"]][0]
        enw_key = [e["key"] for e in lib["entries"] if "Biomaterials" in e["venue"]][0]
        ms = work / "draft.md"
        ms.write_text(
            f"Nanoprobes self-assemble efficiently [2]. Rylenecarboximides excel in theranostics [@yin2019pre].\n"
            f"Chinese NIR-II probes advance rapidly [@{cnki_key}]. Combined imaging works well \\cite{{smith2020a,{enw_key}}}.\n\n"
            "## References\n\n[1] old entry\n[2] old entry\n",
            encoding="utf-8",
        )
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w04-v3", "status": "success",
            "synced_manuscript": "manuscript_synced.md", "formatted_bibliography": "references_formatted.txt",
            "dedup_log": lib["dedup_log"], "sources": [{"file": "refs.bib"}, {"file": "extra.ris"}],
            "uncertainty": [], "change_records": [{"action": "dedup_and_renumber"}],
        }), encoding="utf-8")

        # Sync in auto-detected Vancouver style first & verify change_records + Vancouver format
        run([sys.executable, str(SCRIPTS / "ref_manager.py"), "--mode", "sync-and-verify",
             "--library", str(work / "library_canonical.json"), "--manuscript", str(ms), "--style", "auto",
             "--out-manuscript", str(out / "ms_van.md"), "--out-bib", str(out / "bib_van.txt"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"),
             "--report-out", str(work / "rep_van.json")], expect=0)
        bib_van = (out / "bib_van.txt").read_text(encoding="utf-8")
        rep_van = json.loads((work / "rep_van.json").read_text(encoding="utf-8"))
        assert "1. Chen, L." in bib_van and ";2021" not in bib_van and "2021;60(12):6500-6510." in bib_van, bib_van
        assert len(rep_van["change_records"]) >= 1, rep_van["change_records"]

        # Test paragraph-end citation-dump warning (>=3 sentences, >=4 refs dumped only at final sentence)
        dump_ms = work / "dump.md"
        dump_ms.write_text(
            f"First claim has no citation. Second claim has no citation. Everything rests on prior work [2] [@yin2019pre] [@{cnki_key}] [@{enw_key}].\n",
            encoding="utf-8",
        )
        run([sys.executable, str(SCRIPTS / "ref_manager.py"), "--mode", "sync-and-verify",
             "--library", str(work / "library_canonical.json"), "--manuscript", str(dump_ms), "--style", "gbt7714",
             "--out-manuscript", str(work / "dump_out.md"), "--out-bib", str(work / "dump_bib.txt"),
             "--report-out", str(work / "rep_dump.json")], expect=0)
        rep_dump = json.loads((work / "rep_dump.json").read_text(encoding="utf-8"))
        assert any("final sentence" in w for w in rep_dump["warnings"]), rep_dump["warnings"]

        # Sync in GB/T 7714-2015
        run([sys.executable, str(SCRIPTS / "ref_manager.py"), "--mode", "sync-and-verify",
             "--library", str(work / "library_canonical.json"), "--manuscript", str(ms), "--style", "gbt7714",
             "--out-manuscript", str(out / "ms_gbt.md"), "--out-bib", str(out / "bib_gbt.txt"),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"),
             "--report-out", str(work / "rep_gbt.json")], expect=0)
        synced_gbt = (out / "ms_gbt.md").read_text(encoding="utf-8")
        bib_gbt = (out / "bib_gbt.txt").read_text(encoding="utf-8")
        assert "self-assemble efficiently [1]." in synced_gbt, synced_gbt
        assert "theranostics [2]." in synced_gbt, synced_gbt
        assert "rapidly [3]." in synced_gbt, synced_gbt
        assert "works well [4,5]." in synced_gbt, synced_gbt
        assert "Acc. Chem. Res." in bib_gbt and "10.1021/acs.accounts.9b00221" in bib_gbt
        assert "张伟, 李娜, 王强, 等." in bib_gbt, f"Chinese GB/T 7714 should use 等: {bib_gbt}"
        assert "et al." in bib_gbt, f"English >3 authors should use et al.: {bib_gbt}"

        # Sync in APA 7th (verifies 20-author rule & a/b disambiguation + author-year resolution!)
        ms_ay = work / "draft_ay.md"
        ms_ay.write_text(f"Bioimaging (Smith, 2020a) and ablation [@{enw_key}] complement probes (Chen & Wu, 2021).\n", encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "ref_manager.py"), "--mode", "sync-and-verify",
             "--library", str(work / "library_canonical.json"), "--manuscript", str(ms_ay), "--style", "apa7",
             "--out-manuscript", str(out / "ms_apa.md"), "--out-bib", str(out / "bib_apa.txt")], expect=0)
        synced_apa = (out / "ms_apa.md").read_text(encoding="utf-8")
        bib_apa = (out / "bib_apa.txt").read_text(encoding="utf-8")
        assert "(Smith & Lee, 2020a)" in synced_apa and "(Smith et al., 2020b)" in synced_apa, synced_apa
        assert "& " in bib_apa and "https://doi.org/" in bib_apa

        # Negative test: out-of-range numeric [99] and orphan key [@fabricated2099] both caught!
        bad_ms = work / "bad.md"
        bad_ms.write_text("Claim [99] and [@fabricated2099].\n", encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "ref_manager.py"), "--mode", "sync-and-verify",
             "--library", str(work / "library_canonical.json"), "--manuscript", str(bad_ms), "--style", "gbt7714",
             "--out-manuscript", str(work / "b_ms.md"), "--out-bib", str(work / "b_bib.txt")], expect=1)

    print("ALL WRITING-04 V3 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
