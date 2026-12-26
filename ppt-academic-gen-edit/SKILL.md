---
name: ppt-academic-gen-edit
description: Evidence-mapped academic presentation generation and true surgical deck-editing workflow for Harbor ppt-6ad93034 (v3). Extracts full paper/PDF/DOCX/CSV sources to extracted_sources/, disambiguates template vs starting decks, inspects OOXML layouts/fonts/colors/baseline issues, generates or surgically edits editable .pptx decks (keep verified untouched, edit, remove in descending order, add) with rollback backups, native tables, aspect-locked multi-figure tiling, Latin+CJK (a:ea) font pairing, WCAG contrast, OOXML overlap/overflow/schematic-as-results auditing, LibreOffice PDF/PNG parity, slide_diff.json, edit_and_render_report.md, and --sync-result.
---

# Academic Presentation Generation & Surgical Editing (`ppt-6ad93034` — v4)

Builds **visually rich, action-titled** editable academic `.pptx` decks from full research materials (with PyMuPDF vector-plot 180 DPI autocrop fallback) OR performs true surgical multi-turn edits (`keep` / `edit` / `remove` / `add`) on existing `.pptx` decks with **verbatim untouched-slide verification**, **rollback backups**, **4 publication visual layouts** (`kpi_strip` / `two_column_cards` / `figure_evidence` / `academic_table` three-line `a:tbl`), **work-only contact sheet QA** (`/app/work/ppt/deck_contact_sheet.png`), **OOXML overlap/overflow/contrast audits**, **schematic-vs-empirical gating**, and **merge-safe `--sync-result`**.

> **Visual Quality Mandate (Generate & Added Slides)**: Use quantified Action Titles (never bare `"Results"`/`"Method"`), cap bullets at `<= 4` concise lines, mix `layout_style` (`kpi_strip`, `two_column_cards`, `figure_evidence`, `academic_table`) across slides `2..N`, and inspect `/app/work/ppt/deck_contact_sheet.png` when LibreOffice renders previews.

---

## Core Operating Rules (Non-Negotiable)

1. **Read Full Real Sources & Disambiguate Decks First**:
   - Run `scripts/inspect_presentation_case.py` on `/input`, then inspect the full extracted source text in `/app/work/ppt/extracted_sources/` (`.pdf` via `pymupdf -> pypdf -> pdftotext` with deduplicated embedded image extraction and encrypted/scanned warnings; `.docx`; `.md/.txt/.tex/.csv/.tsv/.json`).
   - Lock `slide_count_rule` (`exact`/`min`/`max`), `duration_minutes`, `target_audience`, `contract_keys`, and `font_availability.missing`.
2. **No Silent Synthetic Fallback & True Surgical Editing**:
   - When a real `.pptx` template or starting deck exists, preserve its `slide_size`, `slideMaster`, `slideLayouts`, theme colors, and Latin + CJK (`a:ea`) fonts via `python-pptx` (hard error if missing/failing; never silently substitute a blank synthetic deck).
   - In `mode="edit"`: `keep` slides are left verbatim untouched and **verified post-save** (`untouched_verified: true`); `edit` updates only targeted slides (clearing old pictures on that slide before adding replacement visuals); `remove` deletes slides cleanly in descending index order (cleaning dangling `p14:sectionLst`); `add` appends new slides inheriting deck layouts and stripping empty unused placeholders. Always save a rollback snapshot with `--backup-out`.
3. **Zero Fabricated Figures, Units or Schematic-as-Results Misuse**:
   - Every referenced `Figure`/`Table` ID must exist in `source_registry.json`. Slides with `role="results"` (or empirical result titles) that cite **only** schematic figures are hard-blocked.
4. **Typography, Contrast, Notes & Honest Preview Parity**:
   - Auto-fit readable text down to `12 pt` floor, apply WCAG contrast (`>= 3.0` title, `>= 4.5` body/cells), keep `<= 5` bullets per edited/generated slide, write complementary `speaker_notes` (`>= 20` chars, `Jaccard <= 0.85` vs bullets), and attempt real `soffice -> PDF -> PNG` preview rendering (honestly logged if unavailable).

---

## 3-Step Execution Workflow

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/ppt /app/output

# Step 1 — Inspect full sources, templates, starting deck & constraints
python3 "$SKILL_DIR/scripts/inspect_presentation_case.py" \
  --input-dir /input \
  --out-dir /app/work/ppt

# Step 2 — Read extracted_sources/*.txt & case_digest.md, then author /app/work/ppt/slide_plan.json
# (see references/academic-deck-editing-rules.md for schema)

# Step 3 — Build or surgically edit .pptx, save rollback snapshot, audit & sync result.json
python3 "$SKILL_DIR/scripts/edit_and_verify_deck.py" \
  --registry /app/work/ppt/source_registry.json \
  --plan /app/work/ppt/slide_plan.json \
  --out-pptx /app/output/presentation.pptx \
  --diff-out /app/output/slide_diff.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --backup-out /app/work/ppt/rollback_source_snapshot.pptx \
  --report-out /app/work/ppt/verify_report.json \
  --md-report-out /app/output/edit_and_render_report.md \
  --sync-result
```
Confirm `"passed": true` and `"error_count": 0` in `verify_report.json`, and visually inspect rendered PDF/PNG previews when available.

## Resources
- Editing, rollback & schema spec: `references/academic-deck-editing-rules.md`
- Scripts: `scripts/inspect_presentation_case.py`, `scripts/edit_and_verify_deck.py`
- Offline self-test (surgical edit + template generate + 5 negative guards): `examples/self_test.py`
