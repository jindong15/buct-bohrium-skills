# LaTeX Error Taxonomy, Hygiene Checklist & Reproducible Build Spec

## 1. Root-Cause Error Playbook
- **Missing `.sty`/`.cls` (`File 'X.sty' not found`)**: Confirm with `kpsewhich X.sty`; if absent in container, replace with standard TeX Live equivalent or report missing dependency honestly.
- **Undefined control sequence**: Missing package (e.g., `\toprule` needs `booktabs`, `\text{}` needs `amsmath`, `\includegraphics` needs `graphicx`).
- **Undefined reference/citation (`??`)**: Requires full multi-pass convergence (`engine -> bibtex/biber -> engine -> engine`) and exact key match against `\label{}` / `.bib`.
- **Overfull `\hbox` (`> 10pt`)**: Replace rigid wide tabulars with `tabularx` / `p{width}` / `siunitx` column formatting instead of `\resizebox` distortion.
- **CJK / Unicode errors under `pdflatex`**: Switch engine to `xelatex` + `ctex`/`xeCJK` and record installed CJK fonts via `fc-list :lang=zh`.

## 2. Package Load-Order Best Practices
1. Font & encoding (`fontspec`/`ctex` on XeLaTeX; `inputenc`/`fontenc` on pdfLaTeX)
2. Math (`amsmath`, `amssymb`, `mathtools`, `siunitx`)
3. Graphics & tables (`graphicx`, `booktabs`, `tabularx`, `multirow`, `longtable`)
4. Citations (`natbib` or `biblatex`)
5. Cross-refs LAST (`hyperref`, followed only by `cleveref` if used)
