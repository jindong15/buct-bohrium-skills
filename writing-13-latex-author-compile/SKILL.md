---
name: latex-author-compile
description: Context-efficient, adaptive LaTeX authoring, template adaptation, root-cause error repair, converged multi-pass compilation (pdflatex/xelatex/lualatex + bibtex/biber), compiled-PDF quality auditing (??/blank-page/overflow detection + PNG visual previews), and Harbor output_contract validation. Use for creating, repairing, adapting, or compiling LaTeX manuscripts.
---

# LaTeX Authoring & Compilation Skill (Writing 13 — v2)

Adaptive, contract-first workflow for **all three LaTeX task types**: (A) diagnosing & repairing broken `.tex` projects, (B) migrating/adapting manuscripts to target journal/thesis templates, and (C) authoring clean compilable `.tex` + `.bib` from notes/Markdown/data.

---

## Budget & Context Rules (Fast, Zero Dead-Ends)

1. **Read `/input/task.md` & `/input/case.json` FIRST**: Identify exact `case_id`, every required `output_contract` field, expected output filenames, and whether `/input/` contains an existing `.tex` project, a `.cls`/`.sty` template, or raw manuscript material.
2. **One-Command Probe**: Run `latex_toolkit.py --mode inspect` once to discover ALL `.tex`/`.bib`/`.cls`/`.sty` files, CJK/Unicode needs, available TeX engines (`xelatex`/`pdflatex`/`lualatex`/`bibtex`/`biber`), and `output_contract` keys. Never hardcode `main.tex`—use the actual discovered entry `.tex`!
3. **Checkpoint Early (~50% Budget)**: Once a first clean compile succeeds, immediately save editable `.tex`/`.bib`, compiled `.pdf`, rendered PNG previews (`/app/output/previews/`), and a valid `/app/output/result.json` before polishing layout/warnings.
4. **Never Mask Bugs or Fake Builds**: Use `booktabs` + `tabularx`/`longtable`/`p{}` instead of `\resizebox` distortion. If a proprietary `.cls`/font/package is confirmed absent via `kpsewhich`/`fc-list`, document the exact missing dependency honestly in `uncertainty` and `build_environment` rather than faking success.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/latex_toolkit.py` | Single unified zero-dependency CLI: `--mode inspect` (env + project + contract scan), `--mode build` (smart fail-fast Pass 1 + auto `bibtex`/`biber` + convergence passes + root-cause `.log` diagnosis + **compiled-PDF `??`/blank-page check** + PNG page previews), `--mode validate` (advisory lint + Harbor `output_contract` & artifact check). |
| `references/latex_production_templates.md` | Copy-ready TeX Live templates (English `article`, CJK `ctexart`, `booktabs`+`tabularx` wide tables, `longtable`, `amsmath`+`siunitx` equations) & root-cause error fixes. |
| `examples/minimal_example.md` | Minimal illustrative commands & example `result.json` (`[EXAMPLE]`). |
| `examples/self_test.py` | Zero-dependency end-to-end verification suite. |

---

## 3-Step Execution Workflow

### Step 1 — Inspect Project, TeX Toolchain & Contract (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/tex /app/output/previews
python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode inspect --input-dir /input --out /app/work/tex/inspect.json
```
Check `entry_tex_candidates`, `recommended_engine`, `local_cls_sty`, `cjk_detected`, and `contract_keys` in `inspect.json`:
- **Repair / Template-Adapt mode**: Copy `/input/` project files into `/app/work/tex/src/` and run Step 2 immediately on the actual entry `.tex` to capture baseline errors before editing.
- **Author-from-Scratch mode**: Create clean modular `.tex` + `.bib` in `/app/work/tex/src/` using `references/latex_production_templates.md`, matching every requirement in `/input/task.md`.

### Step 2 — Converged Multi-Pass Build, Log Diagnosis & PDF Audit
```bash
python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode build --tex /app/work/tex/src/<entry>.tex \
  --engine auto --preview-dir /app/output/previews \
  --out /app/work/tex/build_report.json
```
How `--mode build` saves turns:
- If Pass 1 hits a fatal error, it **stops immediately** and prints exact `file:line`, `root_cause`, and `fix_hint` (no wasted passes!).
- If Pass 1 succeeds, it detects `\bibliography`/`\addbibresource` across **main + `\input` subfiles**, runs `bibtex`/`biber` + convergence passes, audits the compiled PDF for literal `??`/`[?]` or blank pages, and renders PNG previews of pages into `/app/output/previews/`.
- Fix root causes (missing packages, math/brace errors, `\label`/`\ref`/`\cite` mismatches, severe `Overfull \hbox > 10pt`) and re-run until `compile_succeeded: true`, `undefined_references == []`, `undefined_citations == []`, and `pdf_audit.unresolved_markers == []`.
- Inspect rendered PNG previews (`/app/output/previews/page_*.png`) if vision is available to verify clean math, tables, and margins.

### Step 3 — Deliver Editable Sources & Run Final Contract Gate
1. Copy final editable `.tex`, `.bib`, any required local `.cls`/`.sty`, compiled `.pdf`, and `.log` into `/app/output/`.
2. Write `/app/output/result.json` populating **every key in `/input/case.json`'s `output_contract`** plus `case_id`, `status`, `build_environment` (engine, version, exact compile commands, passes, packages, fonts), `sources`, `uncertainty`, and `change_records` (recording every fix with `file:line` & rationale).
3. Run final validation:
```bash
python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode validate --tex /app/output/<entry>.tex \
  --build-report /app/work/tex/build_report.json \
  --result /app/output/result.json --case /input/case.json \
  --out /app/work/tex/validation_report.json
```
Fix any error until `passed: true` and `error_count: 0`.
