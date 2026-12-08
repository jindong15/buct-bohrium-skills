#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-13-latex-author-compile (v3)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import latex_toolkit as lt


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\n{p.stdout}\n{p.stderr}")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        proj, edited, work, out = root / "proj", root / "edited", root / "work", root / "out"
        proj.mkdir(); edited.mkdir(); work.mkdir(); out.mkdir()

        (proj / "case.json").write_text(json.dumps({
            "case_id": "self-test-w13-v3",
            "output_contract": {"required_fields": ["main_tex", "build_environment", "compilation_log_summary"]},
        }), encoding="utf-8")

        # Subfile with duplicate label, dangling ref, missing bib key, and missing figure
        (proj / "sec1.tex").write_text(
            "\\section{Intro}\\label{sec:intro}\n"
            "\\subsection{Dup}\\label{sec:intro}\n"
            "See Section~\\ref{sec:missing} and \\cite{smith2020,ghost2099}.\n"
            "\\includegraphics{figs/missing_plot}\n",
            encoding="utf-8",
        )
        (proj / "refs.bib").write_text(
            "@article{smith2020,\n  title={Valid},\n  author={Smith, A.},\n  year={2020}\n}\n"
            "@article{unused2019,\n  title={Unused},\n  author={Doe, B.},\n  year={2019}\n}\n",
            encoding="utf-8",
        )
        # Non-default entry filename paper.tex with hyperref loaded before amsmath
        paper_tex = proj / "paper.tex"
        paper_tex.write_text(
            "\\documentclass{article}\n"
            "\\usepackage{hyperref}\n"
            "\\usepackage{amsmath,booktabs}\n"
            "\\begin{document}\n"
            "\\input{sec1}\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n",
            encoding="utf-8",
        )

        # 1. Test inspect + static audit + compact agent_digest.md (<= 3 KB)
        digest_p = work / "agent_digest.md"
        run([
            sys.executable, str(SCRIPTS / "latex_toolkit.py"),
            "--mode", "inspect", "--input-dir", str(proj),
            "--digest-out", str(digest_p),
            "--out", str(work / "inspect.json"),
        ], expect=0)
        ins = json.loads((work / "inspect.json").read_text(encoding="utf-8"))
        assert "paper.tex" in ins["entry_tex_candidates"]
        assert "main_tex" in ins["contract_keys"]
        sa = ins["static_audit"]
        assert any("amsmath" in h for h in sa["package_hazards"]), sa["package_hazards"]
        assert "sec:intro" in sa["xref_audit"]["duplicate_labels"]
        assert "sec:missing" in sa["xref_audit"]["dangling_refs"]
        assert "ghost2099" in sa["xref_audit"]["missing_bib_keys"]
        assert "unused2019" in sa["xref_audit"]["unused_bib_keys"]
        assert any(a["kind"] == "figure" and a["target"] == "figs/missing_plot" for a in sa["missing_assets"])
        assert digest_p.is_file() and len(digest_p.read_bytes()) <= 3000

        # 2. Test cascade log parser, rerun_needed, and .log package version extraction
        sample_log = (
            "Document Class: article 2022/07/02 v1.4n Standard LaTeX document class\n"
            "Package: amsmath 2022/04/08 v2.17n AMS math features\n"
            "./paper.tex:12: Undefined control sequence.\n"
            "./paper.tex:18: Undefined control sequence.\n"
            "! LaTeX Error: File `IEEEtran.cls' not found.\n"
            "LaTeX Warning: Reference `sec:missing' on page 1 undefined on input line 15.\n"
            "LaTeX Warning: Citation `ghost2099' on page 1 undefined on input line 16.\n"
            "LaTeX Warning: Label(s) may have changed. Rerun to get cross-references right.\n"
            "Overfull \\hbox (18.2pt too wide) in paragraph at lines 20--24\n"
        )
        diag = lt.parse_latex_log(sample_log)
        assert len(diag["fatal_errors"]) == 3
        assert len(diag["primary_root_causes"]) == 2  # cascade deduplicated!
        assert diag["rerun_needed"] is True
        assert any("amsmath" in p for p in diag["loaded_packages_and_classes"])
        assert "IEEEtran.cls" in diag["missing_packages_or_cls"]
        assert "sec:missing" in diag["undefined_references"]
        assert "ghost2099" in diag["undefined_citations"]
        assert len(diag["overfull_boxes_ge_4pt"]) == 1

        # 3. Test .blg parser (BibTeX + Biber lines)
        sample_blg = (
            "Warning--I didn't find a database entry for \"ghost2099\"\n"
            "Repeated entry---line 42 of file refs.bib : @article{dup2021\n"
            "WARN - I didn't find a database entry for 'biber_ghost'\n"
            "ERROR - Cannot find 'missing.bib'!\n"
        )
        blg = lt.parse_blg_log(sample_blg)
        assert "ghost2099" in blg["missing_entries"]
        assert "biber_ghost" in blg["missing_entries"]
        assert len(blg["bib_warnings"]) >= 2
        assert len(blg["bib_errors"]) == 1

        # 4. Test --mode diff provenance generation
        clean_paper = edited / "paper.tex"
        clean_paper.write_text(
            "\\documentclass{article}\n"
            "\\usepackage{amsmath,booktabs}\n"
            "\\usepackage{hyperref}\n"
            "\\begin{document}\n"
            "\\section{Intro}\\label{sec:intro}\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        (edited / "refs.bib").write_text((proj / "refs.bib").read_text(encoding="utf-8"), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "latex_toolkit.py"),
            "--mode", "diff", "--orig-dir", str(proj), "--new-dir", str(edited),
            "--out", str(work / "diff.json"),
        ], expect=0)
        diff_rep = json.loads((work / "diff.json").read_text(encoding="utf-8"))
        assert diff_rep["changed_file_count"] >= 2
        assert any(r["file"] == "paper.tex" and r["status"] == "modified" and r["hunks"] for r in diff_rep["change_records"])

        # 5. Test --mode validate (pass + negative checks)
        build_ok = work / "build_ok.json"
        build_ok.write_text(json.dumps({"compile_succeeded": True, "log_diagnostics": {}, "pdf_audit": {}}), encoding="utf-8")
        build_fail = work / "build_fail.json"
        build_fail.write_text(json.dumps({"compile_succeeded": False, "log_diagnostics": {}, "pdf_audit": {}}), encoding="utf-8")

        valid_res = {
            "case_id": "self-test-w13-v3",
            "status": "success",
            "main_tex": "paper.tex",
            "build_environment": {"engine": "pdflatex", "passes": 3, "reproduce_commands": ["pdflatex paper.tex"]},
            "compilation_log_summary": diag,
            "sources": [{"file": "paper.tex"}],
            "uncertainty": [],
            "change_records": diff_rep["change_records"],
        }
        (out / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "latex_toolkit.py"), "--mode", "validate",
            "--tex", str(clean_paper), "--build-report", str(build_ok),
            "--result", str(out / "result.json"), "--case", str(proj / "case.json"),
            "--out", str(work / "val_ok.json"),
        ], expect=0)

        # 5a. Negative: dishonest status='success' when compile_succeeded=False
        run([
            sys.executable, str(SCRIPTS / "latex_toolkit.py"), "--mode", "validate",
            "--tex", str(clean_paper), "--build-report", str(build_fail),
            "--result", str(out / "result.json"), "--case", str(proj / "case.json"),
            "--out", str(work / "val_dishonest.json"),
        ], expect=1)

        # 5b. Negative: missing output_contract field
        bad_res = dict(valid_res)
        bad_res.pop("compilation_log_summary")
        (out / "bad_result.json").write_text(json.dumps(bad_res, indent=2), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "latex_toolkit.py"), "--mode", "validate",
            "--tex", str(clean_paper), "--build-report", str(build_ok),
            "--result", str(out / "bad_result.json"), "--case", str(proj / "case.json"),
            "--out", str(work / "val_missing_contract.json"),
        ], expect=1)

        # 5c. Negative: unclosed \begin{equation}
        bad_tex = proj / "bad.tex"
        bad_tex.write_text("\\documentclass{article}\n\\begin{document}\n\\begin{equation} x=1\n\\end{document}\n", encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "latex_toolkit.py"), "--mode", "validate",
            "--tex", str(bad_tex), "--build-report", str(build_ok),
            "--result", str(out / "result.json"), "--case", str(proj / "case.json"),
            "--out", str(work / "val_bad_tex.json"),
        ], expect=1)

    print("ALL WRITING-13 V3 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
