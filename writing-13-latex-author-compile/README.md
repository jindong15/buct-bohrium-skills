# LaTeX Authoring & Compilation (`writing-13-latex-author-compile` v3)

Adaptive, context-efficient LaTeX authoring, template migration, static pre-compile audit, cascade root-cause `.log`/`.blg` diagnosis, converged multi-pass compilation, compiled-PDF `??`/blank-page auditing, unified-diff change provenance, and PNG preview rendering for **Bohrium Playground · Product Arena Writing 13 (LaTeX 写作与编译)**.

## Key v3 Improvements
- **Static pre-compile audit (`--mode inspect`)**: Auto-detects actual entry `.tex`, expands `\input`/`\include` trees, checks `kpsewhich` package availability, flags package load-order conflicts (`hyperref`, `cleveref`, `subfig`/`subcaption`, `inputenc`), detects duplicate `\label`s, dangling `\ref`s, missing `.bib` keys, and missing figure/include assets, and emits a compact `<= 3 KB` `agent_digest.md`.
- **Fail-fast Pass 1 + cascade deduplication + `.blg` & 4-pass convergence (`--mode build`)**: Extracts deduplicated `primary_root_causes`, parses BibTeX/Biber `.blg` diagnostics, iterates up to 4 passes until `rerun_needed` clears, captures `.log` package-version provenance and exact `reproduce_commands`, and audits PDF text (`??`/`[?]`, blank pages) via PyMuPDF or Poppler (`pdftotext`/`pdfinfo`/`pdftoppm`).
- **Deterministic diff provenance (`--mode diff`)**: Generates exact `file:line` `change_records` from unified diffs.
- **Contract & honesty gate (`--mode validate`)**: Verifies balanced environments across subfiles, `output_contract` coverage, and enforces honest `status="partial"` reporting when compilation fails.
- **Zero-dependency self-test**: `python3 examples/self_test.py`

## Repository Structure
- `SKILL.md` — Agent execution workflow (v3)
- `SUBMISSION.md` — Contest submission summary
- `scripts/latex_toolkit.py` — Unified zero-dependency CLI (`inspect` / `build` / `diff` / `validate`)
- `references/latex_production_templates.md` — Clean TeX Live preamble & table/math templates
- `references/error_repair_playbook.md` — Root-cause repair & template migration playbook
- `examples/minimal_example.md` — Illustrative 4-step workflow & output JSON example
- `examples/self_test.py` — Offline zero-dependency test suite

## License
MIT License.
