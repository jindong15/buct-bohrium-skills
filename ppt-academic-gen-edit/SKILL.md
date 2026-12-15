---
name: ppt-academic-gen-edit
description: Evidence-mapped academic presentation generation and surgical deck-editing workflow for Harbor ppt-6ad93034 (v2). Inspects case.json, task.md, environment/resources.yaml, paper/PDF/table sources (pymupdf/pypdf/pdftotext), standalone figures, template .pptx theme fonts/masters/layouts, and starting decks (including extracted embedded media); generates or surgically edits editable .pptx decks with aspect-ratio-locked image embedding, two-column text+figure layout, preserved untouched slides, per-slide version diff/rollback records, OOXML overflow/aspect/font-floor auditing, real PDF+PNG preview rendering, and output_contract validation.
---

# Academic Presentation Generation & Surgical Editing (`ppt-6ad93034` — v2)

Builds new academic slide decks from research papers/materials OR performs surgical multi-turn edits on existing starting `.pptx` decks, keeping **100% verifiable paper/table/figure provenance**, **preserved template masters**, **aspect-ratio-locked real figures**, **page-by-page diff/rollback history**, **OOXML layout guards**, and **distinct spoken speaker notes**.

---

## Core Operating Rules (Non-Negotiable)

1. **Read Actual Sources, PDF, Media, Template & Starting Deck First**:
   - Inspect `/input/case.json`, `/input/task.md`, `environment/resources.yaml`, actual paper/PDF/CSV/JSON files, standalone images, template `.pptx` theme fonts/masters/layouts, and any starting `.pptx` deck (auto-extracting embedded media to `extracted_media/`) before planning slides.
   - Lock target audience (advisor / reviewer / thesis / peer), talk duration, `slide_limit`, and required `output_contract` fields.
2. **Preserve Masters, Surgical Boundaries & Visual Layout**:
   - On template-based generation: write into authentic template layouts/placeholders (`word_wrap=True`, theme fonts intact, title `>= 24 pt`, body `>= 15 pt`, caption `>= 12 pt`).
   - On editing tasks: modify ONLY targeted slides; leave untouched slides verbatim and emit `/app/output/slide_diff.json` with per-slide change rationale + rollback reference.
   - When pairing bullets with a paper/deck figure (`figure_image` + `figure_caption`), use two-column layout with strictly locked aspect ratio (`<= 5%` distortion) and zero canvas overflow.
3. **Zero Fabricated Figures, Numbers or Captions**:
   - Every referenced `Figure` / `Table` ID, number, unit, and statistical claim MUST match `source_registry.json`. Never redraw an experimental image from imagination as a substitute for a real figure.
4. **Distinct Speaker Notes, Real Preview Render & Honest Uncertainty**:
   - Speaker notes (`notesSlide`) MUST provide spoken cues/transitions/Q&A notes, never copy-pasted slide bullets (`Jaccard <= 0.88`).
   - Attempt actual `soffice -> PDF -> pdftoppm/pymupdf PNG` slide preview rendering when installed; if unavailable in the runtime container, explicitly record that limitation in `result.json` `uncertainty`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_presentation_case.py` | Extracts paper sections (`.pdf` via `pymupdf`/`pypdf`/`pdftotext`, `.md`/`.txt`/`.tex`/`.csv`), registered Fig/Table IDs, standalone & deck-extracted images with dimensions, template `.pptx` theme fonts/layouts, starting deck snapshot (`before`), `output_contract`, and safe `resources.yaml` tools into `/app/work/ppt/source_registry.json` & `case_digest.md`. |
| `scripts/edit_and_verify_deck.py` | Generates or surgically edits editable `.pptx` with aspect-ratio-locked `add_picture`, two-column text+figure layout, `word_wrap`, and `notesSlide`; computes `slide_diff.json`; audits OOXML overflow/font-floor/image-distortion, fabricated Fig/Table refs, bullet density, speaker-note uniqueness, and `result.json`; attempts PDF+PNG preview rendering. |
| `references/academic-deck-editing-rules.md` | Slide narrative structuring by audience, surgical edit diff/rollback schema, figure sourcing policy, and export QA checklist. |
| `examples/self_test.py` | End-to-end test in `tempfile` covering surgical editing of a starting `.pptx` with aspect-locked PNG figure embedding, diff/rollback verification, speaker-note uniqueness, and fabricated-Figure rejection. |

---

## 4-Step Execution Workflow

### Step 1 — Inspect Case Inputs, Paper, Media, Template & Starting Deck (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/ppt /app/output
python3 "$SKILL_DIR/scripts/inspect_presentation_case.py" \
  --input-dir /input \
  --out-dir /app/work/ppt
```
Read `/app/work/ppt/case_digest.md` and `references/academic-deck-editing-rules.md`.

### Step 2 — Author Structured `slide_plan.json` & Initial `/app/output/result.json`
Create `/app/work/ppt/slide_plan.json` specifying `mode` (`generate` or `edit`), `target_audience`, `slides[]` (with `slide_no`, `action`: `keep`/`edit`/`add`/`remove`, `layout_index`, `claim_title`, `bullets[]`, optional `figure_image` + `figure_caption`, `figure_table_refs[]`, `speaker_notes`, `paper_anchors[]`, `rollback_note`), and populate `/app/output/result.json` (`case_id`, all `output_contract` fields, `slide_evidence_map`, `slide_diff`, `status`, `sources`, `uncertainty`).

### Step 3 — Build/Edit `.pptx`, Compute Diff, Render Previews & Audit (1 call)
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
Check `verify_report.json` AND inspect rendered PDF/PNG previews when available.

### Step 4 — Resolve Every Verification Error Before Finalizing
Fix any ungrounded Figure/Table reference, OOXML overflow/distortion, bullet overflow, duplicated speaker note, or missing `output_contract` field until `"passed": true` and `"error_count": 0`.
