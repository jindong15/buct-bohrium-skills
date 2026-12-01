#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-13-latex-author-compile (v2)."""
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
        proj, work, out = root / "proj", root / "work", root / "out"
        proj.mkdir(); work.mkdir(); out.mkdir()

        (proj / "case.json").write_text(json.dumps({
            "case_id": "self-test-w13-v2",
            "output_contract": {"required_fields": ["main_tex", "build_environment", "compilation_log_summary"]},
        }), encoding="utf-8")
        # Non-default filename paper.tex (verifies we never assume main.tex!)
        paper_tex = proj / "paper.tex"
        paper_tex.write_text(
            "\\documentclass{article}\n\\usepackage{amsmath,booktabs}\n\\usepackage{hyperref}\n\\begin{document}\n"
            "\\section{Intro}\\label{sec:intro}\nSee Section~\\ref{sec:intro}.\n"
            "\\begin{equation}\\label{eq:1} E = mc^2 \\end{equation}\n\\end{document}\n",
            encoding="utf-8",
        )

        run([sys.executable, str(SCRIPTS / "latex_toolkit.py"), "--mode", "inspect", "--input-dir", str(proj), "--out", str(work / "inspect.json")], expect=0)
        ins = json.loads((work / "inspect.json").read_text(encoding="utf-8"))
        assert "paper.tex" in ins["entry_tex_candidates"]
        assert "main_tex" in ins["contract_keys"]

        # Verify root-cause log parser with concrete fix hints
        sample_log = (
            "./paper.tex:12: Undefined control sequence.\n"
            "! LaTeX Error: File `IEEEtran.cls' not found.\n"
            "LaTeX Warning: Reference `sec:missing' on page 1 undefined on input line 15.\n"
            "LaTeX Warning: Citation `ghost2099' on page 1 undefined on input line 16.\n"
            "Overfull \\hbox (18.2pt too wide) in paragraph at lines 20--24\n"
        )
        diag = lt.parse_latex_log(sample_log)
        assert len(diag["fatal_errors"]) >= 2 and diag["fatal_errors"][0]["fix_hint"]
        assert "IEEEtran.cls" in diag["missing_packages_or_cls"]
        assert "sec:missing" in diag["undefined_references"]
        assert "ghost2099" in diag["undefined_citations"]
        assert len(diag["overfull_boxes_ge_4pt"]) == 1

        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w13-v2", "status": "success",
            "main_tex": "paper.tex", "build_environment": {"engine": "pdflatex", "passes": 2},
            "compilation_log_summary": diag, "sources": [{"file": "paper.tex"}],
            "uncertainty": [], "change_records": [],
        }, indent=2), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "latex_toolkit.py"), "--mode", "validate",
             "--tex", str(paper_tex), "--result", str(out / "result.json"),
             "--case", str(proj / "case.json"), "--out", str(work / "val.json")], expect=0)

        # Negative validation test: unclosed environment caught!
        bad_tex = proj / "bad.tex"
        bad_tex.write_text("\\documentclass{article}\n\\begin{document}\n\\begin{equation} x=1\n\\end{document}\n", encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "latex_toolkit.py"), "--mode", "validate",
             "--tex", str(bad_tex), "--result", str(out / "result.json"),
             "--case", str(proj / "case.json"), "--out", str(work / "val_bad.json")], expect=1)

    print("ALL WRITING-13 V2 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
