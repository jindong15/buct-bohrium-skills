#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-13-latex-author-compile."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import latex_build_and_audit as lba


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
            "case_id": "self-test-w13",
            "output_contract": {"required_fields": ["main_tex", "build_environment", "compilation_log_summary"]},
        }), encoding="utf-8")
        (proj / "refs.bib").write_text("@article{yin2019,\n  author={Ji, C. and Yin, M.},\n  title={Rylenecarboximides},\n  journal={Acc. Chem. Res.},\n  year={2019}\n}\n", encoding="utf-8")
        good_tex = proj / "main.tex"
        good_tex.write_text(
            "\\documentclass{article}\n\\usepackage{amsmath,booktabs}\n\\usepackage{hyperref}\n\\begin{document}\n"
            "\\section{Introduction}\\label{sec:intro}\nAs shown in Section~\\ref{sec:intro} and \\cite{yin2019}, "
            "\\begin{equation}\\label{eq:pce} P = D \\cdot S \\end{equation}\n"
            "Equation~\\eqref{eq:pce} summarizes the flux.\n"
            "\\begin{table}[t]\\centering\\begin{tabular}{lr}\\toprule Name & Value \\\\\\midrule A & 1.0 \\\\\\bottomrule\\end{tabular}\\end{table}\n"
            "\\bibliography{refs}\n\\end{document}\n",
            encoding="utf-8",
        )

        run([sys.executable, str(SCRIPTS / "latex_build_and_audit.py"), "--mode", "probe", "--project-dir", str(proj), "--out", str(work / "probe.json")], expect=0)
        run([sys.executable, str(SCRIPTS / "latex_build_and_audit.py"), "--mode", "lint", "--tex", str(good_tex), "--out", str(work / "lint_ok.json")], expect=0)

        # Negative lint test: missing \label, orphan \cite, missing booktabs, unclosed env -> MUST fail!
        bad_tex = proj / "bad.tex"
        bad_tex.write_text(
            "\\documentclass{article}\n\\begin{document}\n"
            "See \\ref{sec:missing} and \\cite{ghost2099}.\n"
            "\\begin{tabular}{ll}\\toprule A & B \\\\\\end{document}\n",
            encoding="utf-8",
        )
        run([sys.executable, str(SCRIPTS / "latex_build_and_audit.py"), "--mode", "lint", "--tex", str(bad_tex), "--out", str(work / "lint_bad.json")], expect=1)
        bad_rep = json.loads((work / "lint_bad.json").read_text(encoding="utf-8"))
        assert bad_rep["error_count"] >= 3

        # Verify log parser catches file:line error, missing .sty, undefined ref/cite, Overfull hbox
        sample_log = (
            "./main.tex:12: Undefined control sequence.\n"
            "! LaTeX Error: File `nonexistent.sty' not found.\n"
            "LaTeX Warning: Reference `sec:missing' on page 1 undefined on input line 15.\n"
            "LaTeX Warning: Citation `ghost2099' on page 1 undefined on input line 16.\n"
            "Overfull \\hbox (24.5pt too wide) in paragraph at lines 20--24\n"
        )
        diag = lba.parse_latex_log(sample_log)
        assert len(diag["fatal_errors"]) >= 2
        assert "nonexistent.sty" in diag["missing_packages_or_cls"]
        assert "sec:missing" in diag["undefined_references"]
        assert "ghost2099" in diag["undefined_citations"]
        assert len(diag["overfull_boxes"]) == 1

        # Contract validation pass
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w13", "status": "success",
            "main_tex": "main.tex", "build_environment": {"engine": "pdflatex", "passes": 3},
            "compilation_log_summary": diag, "sources": [{"file": "main.tex"}],
            "uncertainty": [], "change_records": [],
        }, indent=2), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "latex_build_and_audit.py"), "--mode", "validate",
             "--tex", str(good_tex), "--result", str(out / "result.json"),
             "--case", str(proj / "case.json"), "--out", str(work / "val.json")], expect=0)

    print("ALL WRITING-13 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
