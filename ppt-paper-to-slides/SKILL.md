---
name: ppt-paper-to-slides
description: Converts real academic papers (PDF, DOCX, Markdown, JSON, TeX, CSV) plus optional .pptx templates and figures into visually diverse, claim-driven, template-inheriting editable .pptx decks (v4). Features full-source extraction, PyMuPDF vector-plot page-crop fallback, 4 publication visual layouts (kpi_strip, two_column_cards, figure_evidence, academic_table three-line a:tbl), Latin+CJK font pairing, WCAG contrast, schematic-vs-empirical hard gating, OOXML overlap/overflow/inheritance auditing, /app/work/ppt/deck_contact_sheet.png thumbnail QA, and merge-safe --sync-result.
---

# Academic Paper-to-Slides Conversion (`ppt-paper-to-slides` v4)

Transform real research manuscripts into audience-calibrated, **visually rich, action-titled** editable `.pptx` presentations where every claim, metric, figure, and table citation traces verbatim to real source anchors and every slide inherits template masters with zero overlaps, zero distortion, and verified render parity.

## Non-Negotiable Rules
1. **Read Full Sources & Extract Real Paper Figures First**: Parse PDF/DOCX/MD/TeX/JSON/CSV into `/app/work/ppt/extracted_sources/`. For vector PDF plots without bitmap xrefs, `extract_paper_storyline.py` auto-renders figure pages at 180 DPI and crops high-ink figure regions to `/app/work/ppt/extracted_media/`.
2. **Action Titles & Visual Variety (No Bullet Walls!)**: Write quantified takeaway titles (never bare `"Results"`/`"Method"`). Cap bullets at `<= 4` short phrases (`<= 18` words each). Mix all 4 layout primitives in `slide_plan.json`:
   - `kpi_strip` (2–4 rounded metric cards + anchor labels)
   - `two_column_cards` (symmetric *Prior Work vs. Ours* / *Limits vs. Next Steps* cards)
   - `figure_evidence` (58% / 40% golden-split real figure + takeaways)
   - `academic_table` (native editable three-line `a:tbl` with numeric right-align)
3. **Evidence & Schematic Hygiene**: Distinguish the paper's contributions from prior work; always include a **Limitations & Future Work** slide. Never cite only schematic figures on `role="results"` slides (hard-blocked).
4. **True Template Inheritance & Typography**: Preserve real template `slide_size`, `slideMaster`, `slideLayouts`, theme colors, and Latin+CJK (`a:ea`) fonts (`>= 12 pt` hard floor, WCAG contrast, zero empty placeholders, zero silent synthetic fallback).
5. **Complementary Speaker Notes & Honest Render QA**: Author spoken notes (`[Transition]`, `[Visual Walkthrough]`, `[Q&A Backup]`, Jaccard `<= 0.85`). Inspect `/app/work/ppt/deck_contact_sheet.png` when LibreOffice renders previews, and fix any crowded slide in 1 quick pass. `--sync-result` is **merge-safe** and never overwrites custom keys in `result.json`.

## 3-Step Execution Workflow

```bash
# Step 1: Extract full sources, verbatim Fig/Table registry, PDF figures (bitmap + vector crop) & template spec
python3 /skills/weekly-skill/scripts/extract_paper_storyline.py \
  --input-dir /input \
  --out-dir /app/work/ppt
```
Read `/app/work/ppt/storyline_digest.md`, `/app/work/ppt/extracted_sources/*`, and `references/academic_ppt_spec.md`. Author `/app/work/ppt/slide_plan.json` using Action Titles, mixed `layout_style` primitives, real `extracted_media/` figures, and verified `paper_anchors` / `figure_table_refs`.

```bash
# Step 2 & 3: Build editable .pptx, audit OOXML/provenance, render PDF/PNG + work contact sheet & merge-safe sync
python3 /skills/weekly-skill/scripts/build_and_verify_deck.py \
  --registry /app/work/ppt/paper_registry.json \
  --plan /app/work/ppt/slide_plan.json \
  --out-pptx /app/output/presentation.pptx \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-report /app/work/ppt/verify_report.json \
  --md-report-out /app/output/evidence_and_render_report.md \
  --sync-result
```
Confirm exit code `0`, `"passed": true`, and `"error_count": 0`. If LibreOffice is installed, visually inspect `/app/work/ppt/deck_contact_sheet.png` before finalizing. If `soffice` or theme fonts are missing, log honestly in `uncertainty` without fabricating previews.

## Resources
- Visual layout primitives & speaker-notes spec: `references/academic_ppt_spec.md`
- Scripts: `scripts/extract_paper_storyline.py`, `scripts/build_and_verify_deck.py`
- Offline self-test: `examples/self_test.py`
