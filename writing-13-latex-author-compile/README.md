# LaTeX Authoring & Compilation (`writing-13-latex-author-compile`)

Static `.tex`/`.bib` hygiene auditing, converged multi-pass LaTeX compilation, root-cause `.log` diagnostics, PDF→PNG visual previews, and Harbor contract validation for **Bohrium Playground · Product Arena Writing 13 (LaTeX 写作与编译)**.

## Highlights
- `scripts/latex_build_and_audit.py`: Probes TeX engines & fonts (`--mode probe`), lints environments/labels/citations/packages (`--mode lint`), compiles with full `engine → bibtex/biber → engine → engine` convergence + renders previews (`--mode build`), and validates Harbor `output_contract` (`--mode validate`).
- Zero-dependency self-test: `python3 examples/self_test.py`

## License
MIT License.
