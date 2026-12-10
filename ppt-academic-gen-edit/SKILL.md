---
name: ppt-academic-gen-edit
description: Evidence-mapped academic presentation generation and surgical deck-editing workflow for Harbor ppt-6ad93034 tasks. Inspects case.json, task.md, environment/resources.yaml, paper/PDF/table sources, template .pptx masters/layouts, and starting decks, generates or edits editable .pptx decks while preserving slide masters and untouched slides, verifies 100% Fig/Table/metric provenance and distinct speaker notes, computes per-slide before/after version diff and rollback records, attempts real PDF/PNG preview rendering, and validates output_contract.
---

# Academic Presentation Generation & Surgical Editing (`ppt-6ad93034`)

Builds new academic slide decks from research papers/materials OR performs surgical multi-turn edits on existing starting `.pptx` decks, keeping **100% verifiable paper/table/figure provenance**, **preserved template masters**, **page-by-page diff/rollback history**, and **distinct spoken speaker notes**.

---

## Core Operating Rules (Non-Negotiable)

1. **Read Actual Sources, Template & Starting Deck First**:
   - Inspect `/input/case.json`, `/input/task.md`, `environment/resources.yaml`, actual paper/PDF/CSV/JSON files, the `.pptx` template masters/layouts, and any starting `.pptx` deck before planning slides. Never infer content from filenames alone.
   - Lock target audience (advisor / reviewer / thesis / peer), talk duration, slide limit, and required `output_contract` fields.
2. **Preserve Masters & Surgical Boundaries**:
   - On template-based generation: write into authentic template layouts/placeholders (`font_family`, theme colors, footers intact).
   - On editing tasks: modify ONLY targeted slides; leave untouched slides verbatim and emit `/app/output/slide_diff.json` (or contract diff path) with per-slide change rationale + rollback reference.
3. **Zero Fabricated Figures, Numbers or Captions**:
   - Every referenced `Figure` / `Table` ID, number, unit, and statistical claim MUST match `source_registry.json`. Never redraw a biological/experimental image from imagination as a substitute for a real paper figure; clearly distinguish source data plots from conceptual schematics.
4. **Distinct Speaker Notes & Readable Density**:
   - Speaker notes (`notesSlide`) MUST provide spoken cues/transitions/Q&A notes, never copy-pasted slide bullets. Keep `<= 4` concise bullets per slide (`<= 18` words each) and body text `>= 14 pt`.
5. **Real Render Preview & Honest Uncertainty**:
   - Attempt actual PDF/PNG slide preview rendering (`soffice` + `pdftoppm`/`pymupdf`) when installed; if unavailable in the runtime container, explicitly record that limitation in `result.json` `uncertainty` without faking visual checks.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_presentation_case.py` | Extracts paper sections, registered Fig/Table IDs & numbers, template `.pptx` layouts/placeholders, starting deck slide snapshot (`before`), `output_contract`, and safe `resources.yaml` tools into `/app/work/source_registry.json` & `/app/work/case_digest.md`. |
| `scripts/edit_and_verify_deck.py` | Generates or surgically edits editable `.pptx` (`python-pptx` when available, valid OOXML fallback otherwise), computes per-slide before/after `slide_diff.json`, blocks fabricated Fig/Table refs, audits bullet density & speaker-note uniqueness, attempts real PDF/PNG rendering, and validates `/app/output/result.json` against `output_contract`. |
| `references/academic-deck-editing-rules.md` | Slide narrative structuring by audience, surgical edit diff/rollback schema, figure sourcing policy, and export QA checklist. |
| `examples/self_test.py` | End-to-end test in `tempfile` covering BOTH fresh generation and surgical editing of a starting `.pptx`, diff/rollback verification, speaker-note uniqueness, and fabricated-Figure rejection. |

---

## 4-Step Execution Workflow

### Step 1 — Inspect Case Inputs, Paper, Template & Starting Deck (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/ppt /app/output
python3 "$SKILL_DIR/scripts/inspect_presentation_case.py" \
  --input-dir /input \
  --out-dir /app/work/ppt
```
Read `/app/work/ppt/case_digest.md` (`<= 3 KB`) and `references/academic-deck-editing-rules.md`.

### Step 2 — Author Structured `slide_plan.json` & Initial `/app/output/result.json`
Create `/app/work/ppt/slide_plan.json` specifying `mode` (`generate` or `edit`), `target_audience`, `slides[]` (with `slide_no`, `action`: `keep`/`edit`/`add`/`remove`, `layout_index`, `claim_title`, `bullets[]`, `figure_table_refs[]`, `speaker_notes`, `paper_anchors[]`, `rollback_note`), and populate `/app/output/result.json` (`case_id`, all `output_contract` fields, `slide_evidence_map`, `slide_diff`, `status`, `sources`, `uncertainty`).

### Step 3 — Build/Edit `.pptx`, Compute Diff, Attempt Preview Render & Audit (1 call)
```bash
python3 "$SKILL_DIR/scripts/edit_and_verify_deck.py" \
  --registry /app/work/ppt/source_registry.json \
  --plan /app/work/ppt/slide_plan.json \
  --out-pptx /app/output/presentation.pptx \
  --diff-out /app/output/slide_diff.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --report-out /app/work/ppt/verify_report.json
```
Check `verify_report.json` AND inspect rendered PNG previews (if `soffice`/`pymupdf` rendered them) visually.

### Step 4 — Resolve Any Verification Errors Before Finalizing
Fix any ungrounded Figure/Table reference, bullet overflow, duplicated speaker note, or missing `output_contract` field until `"passed": true` and `"error_count": 0`.
