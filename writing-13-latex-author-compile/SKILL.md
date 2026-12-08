---
name: latex-author-compile
description: Context-efficient, adaptive LaTeX authoring, template migration, static xref/bib/package-order pre-audit, cascade root-cause .log and .blg diagnosis, converged multi-pass compilation (pdflatex/xelatex/lualatex + bibtex/biber), compiled-PDF quality auditing (??/blank-page detection + PNG previews), unified-diff change provenance, and Harbor output_contract validation. Use for creating, repairing, adapting, or compiling LaTeX manuscripts.
---

# LaTeX Authoring & Compilation Skill (Writing 13 — v3)

Adaptive, contract-first workflow for **all three LaTeX task types**: (A) diagnosing & repairing broken `.tex` projects, (B) migrating/adapting manuscripts to target journal/conference/thesis templates, and (C) authoring clean compilable `.tex` + `.bib` from notes, Markdown, or data.

---

## Core Operating Rules (Budget, Accuracy & Honesty)

1. **Read `/input/task.md`, `/input/case.json`, and `agent_digest.md` FIRST**: Identify exact `case_id`, every required `output_contract` key, expected output filenames, and whether `/input/` provides an existing `.tex` project, a `.cls`/`.sty` template, or raw manuscript material.
2. **One-Command Static Pre-Audit**: Run `latex_toolkit.py --mode inspect --digest-out /app/work/tex/agent_digest.md` once to discover ALL `.tex`/`.bib`/`.cls`/`.sty` files, CJK/Unicode engine needs (`xelatex` vs `pdflatex`), missing packages (`kpsewhich`), package load-order hazards, duplicate `\label`s, dangling `\ref`s, missing `.bib` keys, and missing figure/include assets before touching code. Never hardcode `main.tex`.
3. **Fix Root Causes, Not Cascades**: Always resolve the earliest `primary_root_causes` from Pass 1 first. Never mask wide tables with `\resizebox` distortion—use `booktabs` + `tabularx`/`longtable`/`p{}` columns (see `references/latex_production_templates.md` & `references/error_repair_playbook.md`).
4. **Never Fake Builds or Fabrication**: If `kpsewhich`/`fc-list` confirms a proprietary `.cls`/font/package is missing and no authorized fallback satisfies the contract, compile what is structurally valid, set `status: "partial"`, and document the exact missing dependency in `uncertainty` and `build_environment`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/latex_toolkit.py` | Unified zero-dependency CLI (`inspect` + static audit & `agent_digest.md`; `build` + fail-fast Pass 1, `.blg` parser, 4-pass convergence, cascade dedup, Poppler/PyMuPDF `??`/blank audit, PNG previews & `.log` provenance; `diff` unified `file:line` provenance; `validate` contract + honesty gate). |
| `references/latex_production_templates.md` | Copy-ready TeX Live templates (`article`, `ctexart`, `tabularx`, `longtable`, `amsmath`+`siunitx`). |
| `references/error_repair_playbook.md` | Playbook for package load order, math/units, wide/multi-page tables, BibTeX/Biber, template migration & cascade triage. |
| `examples/minimal_example.md` | Minimal 4-step invocation & `[ILLUSTRATIVE EXAMPLE]` `result.json`. |
| `examples/self_test.py` | Zero-dependency end-to-end verification suite. |

---

## 4-Step Execution Workflow

### Step 1 — Inspect & Static Pre-Audit (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/tex/src /app/output/previews
python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode inspect --input-dir /input \
  --digest-out /app/work/tex/agent_digest.md \
  --out /app/work/tex/inspect.json
```
Read `/app/work/tex/agent_digest.md`:
- **Repair / Template-Adapt**: Copy `/input/` sources into `/app/work/tex/src/` and fix static hazards (`missing_assets`, `package_hazards`, `duplicate_labels`, `dangling_refs`, `missing_bib_keys`) or immediately run Step 2 on the discovered entry `.tex`.
- **Author-from-Scratch**: Write modular `.tex` + `.bib` into `/app/work/tex/src/` using `references/latex_production_templates.md`, satisfying every requirement in `/input/task.md`.

### Step 2 — Converged Multi-Pass Build, Log/BLG Diagnosis & PDF Audit
```bash
python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode build --tex /app/work/tex/src/<entry>.tex \
  --engine auto --preview-dir /app/output/previews \
  --out /app/work/tex/build_report.json
```
- Fail-fast Pass 1 stops immediately on fatal errors and reports cascade-deduplicated `primary_root_causes` (`file:line` + `fix_hint`).
- When Pass 1 emits PDF/AUX, `--mode build` automatically runs `bibtex`/`biber` (parsing `.blg` into `bib_diagnostics`), iterates up to Pass 4 until `rerun_needed` converges, audits compiled PDF text (`??`, `[?]`, blank pages via PyMuPDF or `pdftotext`), renders PNG previews, and records `reproduce_commands` + `loaded_packages_and_classes`.
- Iterate until `compile_succeeded: true`, `undefined_references == []`, `undefined_citations == []`, and `pdf_audit.unresolved_markers == []` (and inspect `/app/output/previews/page_*.png` when vision is available).

### Step 3 — Provenance Diff & Editable Delivery
1. Copy final editable `.tex`, `.bib`, required local `.cls`/`.sty`, compiled `.pdf`, and `.log` into `/app/output/`.
2. Generate exact `file:line` diff provenance between `/input` and `/app/output` (skip or adjust if authored from scratch):
```bash
python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode diff --orig-dir /input --new-dir /app/output \
  --out /app/work/tex/diff_report.json
```
3. Write `/app/output/result.json` populating **every key in `/input/case.json`'s `output_contract`** plus `case_id`, honest `status` (`"success"` or `"partial"`), `build_environment` (copied from `build_report.json`: `engine`, `engine_version`, `passes`, `reproduce_commands`, `loaded_packages_and_classes`), `sources`, `change_records` (from `diff_report.json`), and `uncertainty`.

### Step 4 — Final Contract & Honesty Validation
```bash
python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode validate --tex /app/output/<entry>.tex \
  --build-report /app/work/tex/build_report.json \
  --result /app/output/result.json --case /input/case.json \
  --out /app/work/tex/validation_report.json
```
Must achieve `passed: true` and `error_count: 0` (including balanced `\begin`/`\end` across `\input` subfiles and consistency between `status` and `compile_succeeded`).
