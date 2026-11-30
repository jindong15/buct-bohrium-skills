---
name: latex-author-compile
description: Reproducible LaTeX authoring, static .tex/.bib hygiene auditing, root-cause compiler log diagnosis, multi-pass converged compilation (pdflatex/xelatex/lualatex + bibtex/biber), Overfull hbox & undefined-ref detection, rendered PDF-to-PNG visual preview generation, and Harbor output_contract validation. Use whenever creating, repairing, adapting templates, or compiling LaTeX manuscripts.
---

# LaTeX Authoring & Compilation Skill (Writing 13)

Delivers **clean, editable, reproducibly compilable `.tex` manuscripts** backed by static `.tex`/`.bib` linting, multi-pass compilation convergence, root-cause `.log` diagnosis, Overfull-box & undefined-reference auditing, and rendered PDF/PNG previews for visual inspection.

---

## Core Operating Rules (Non-Negotiable)

1. **Probe TeX Environment & Project Structure First**: Read `/input/task.md` and `/input/case.json`, then run `scripts/latex_build_and_audit.py --mode probe` to inspect installed TeX engines (`xelatex`, `pdflatex`, `lualatex`, `bibtex`, `biber`), fonts, `.cls`/`.sty` availability, and auto-detect CJK/Unicode needs.
2. **Deliver Clean Editable `.tex` Source (Not Just PDF)**: Always place the clean, maintainable `.tex` (and `.bib` / helper files) under `/app/output/` alongside the compiled `.pdf`, compilation log, and rendered page PNG previews (`/app/output/previews/page_*.png`).
3. **Never Mask Layout Bugs with Ugly Hacks**: Use `booktabs` (`\toprule`, `\midrule`, `\bottomrule`), `tabularx`/`p{...}`/longtable for wide or multi-page tables instead of shrinking tables with `\resizebox{\textwidth}{!}`. Fix root causes of `Overfull \hbox` clipping, undefined `\ref`/`\cite`, and package load-order conflicts (e.g., load `hyperref` last, except `cleveref`).
4. **Multi-Pass Convergence & Root-Cause Log Diagnosis**: Never stop at a single pass or the first cascading TeX error. Run full `engine -> bibtex/biber -> engine -> engine` convergence until zero fatal errors and zero undefined references/citations remain.
5. **Honest Missing-Dependency Reporting**: If a required proprietary `.cls`, TeX package, or system font is genuinely absent from the container (`kpsewhich` / `fc-list` confirms missing), NEVER fake compilation success—document the exact missing dependency, minimal workaround (if requested), and exact build command in `uncertainty` and `build_environment`.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/latex_build_and_audit.py` | `--mode probe` checks TeX engines/fonts/project files; `--mode lint` checks balanced environments, `\label`/`\ref`, `\cite`↔`.bib`, `hyperref` order, `booktabs`, and `\resizebox` hacks; `--mode build` executes converged multi-pass compilation, parses `.log` root-cause errors/Overfull boxes/undefined refs, renders PDF→PNG previews, and validates `/app/output/result.json`. | Stdlib + installed TeX tools & optional `pymupdf`/`pdftoppm` |
| `references/latex_error_playbook_and_hygiene.md` | Root-cause error taxonomy, package ordering rules, math/table hygiene checklist, and reproducible build record schema. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative LaTeX project, commands, and clearly labeled example output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test verifying static linting (catching unbalanced envs, missing `\label`, orphan `\cite`, `hyperref` order), log error parsing, and contract validation. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Probe TeX Toolchain & Lint Existing Project (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/tex /app/output/previews
python3 "$SKILL_DIR/scripts/latex_build_and_audit.py" \
  --mode probe \
  --project-dir /input \
  --out /app/work/tex/env_probe.json
```
Copy editable sources into `/app/work/tex/src/`, run static lint to spot structural issues before compiling:
```bash
python3 "$SKILL_DIR/scripts/latex_build_and_audit.py" \
  --mode lint \
  --tex /app/work/tex/src/main.tex \
  --out /app/work/tex/lint_report.json
```

### Step 2 — Edit `.tex` / `.bib` Cleanly & Run Converged Multi-Pass Build
```bash
python3 "$SKILL_DIR/scripts/latex_build_and_audit.py" \
  --mode build \
  --tex /app/work/tex/src/main.tex \
  --engine auto \
  --preview-dir /app/output/previews \
  --out /app/work/tex/build_report.json
```
Inspect `/app/work/tex/build_report.json` (`errors[]`, `undefined_refs[]`, `undefined_citations[]`, `overfull_boxes[]`, `rendered_previews[]`):
- Fix root causes in `.tex`/`.bib` and rebuild until `compile_succeeded: true`, `undefined_refs == []`, `undefined_citations == []`, and severe `Overfull \hbox` (`> 10pt`) are eliminated.
- Visually inspect `/app/output/previews/page_*.png` when vision is available to confirm clean equations, tables, and margins.

### Step 3 — Copy Final Editable Sources, Assemble `result.json` & Validate Contract
Copy final `.tex`, `.bib`, `.pdf`, and compilation log into `/app/output/`, write `/app/output/result.json` with all `output_contract` fields + `case_id` + `build_environment` (TeX distro, engine, passes, packages, fonts) + `status`, `sources`, `uncertainty`, and `change_records`, then validate:
```bash
python3 "$SKILL_DIR/scripts/latex_build_and_audit.py" \
  --mode validate \
  --tex /app/output/main.tex \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/tex/final_validation.json
```
Fix any reported issue until `passed: true` and `error_count: 0`.
