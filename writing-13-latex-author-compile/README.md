# LaTeX Authoring & Compilation (`writing-13-latex-author-compile` v2)

Adaptive, context-efficient LaTeX authoring, template migration, root-cause `.log` diagnosis, converged multi-pass compilation, compiled-PDF `??`/blank-page auditing, and PNG preview rendering for **Bohrium Playground · Product Arena Writing 13 (LaTeX 写作与编译)**.

## Key v2 Improvements
- **Auto-detects actual entry `.tex`** across arbitrary project structures (never hardcodes `main.tex`).
- **Fail-fast Pass 1 with actionable `fix_hint`s** + subfile-aware `bibtex`/`biber` convergence (saves model turns & time budget).
- **Post-build PDF verification** scanning compiled PDF pages for literal `??`/`[?]` markers, blank pages, and rendering PNG previews.
- **Zero-dependency self-test**: `python3 examples/self_test.py`

## License
MIT License.
