---
name: ppt-paper-to-slides
description: Converts real academic papers (PDF with filtered PyMuPDF vector-plot 180 DPI autocrop fallback, DOCX, Markdown, JSON, TeX, CSV) plus optional .pptx templates and figures into claim-driven, template-inheriting editable .pptx slide decks with full-source extraction, verbatim Figure/Table registry verification, schematic-vs-empirical gating, theme-contrast-safe academic 3-line native tables, aspect-locked multi-figure tiling, Latin+CJK font pairing, WCAG contrast, OOXML overlap/overflow/inheritance auditing, non-repetitive speaker notes, LibreOffice PDF/PNG + work-only deck_contact_sheet.png QA, and evidence_and_render_report.md.
---

# Academic Paper-to-Slides Conversion (`ppt-paper-to-slides` v5)

Transform real research manuscripts into audience-calibrated, claim-driven, editable `.pptx` presentations where every claim, metric, figure, and table citation is traceable to actual source anchors and every slide inherits template masters and passes OOXML geometry, contrast, typography, and render-parity checks.

## Hard Guardrails
1. **Read Full Real Sources & Inspect Template First**: Always run `scripts/extract_paper_storyline.py` on `/input`, then inspect the full extracted source files in `/app/work/ppt/extracted_sources/` (do not rely solely on truncated previews). Supports `.pdf` (`pymupdf -> pypdf -> pdftotext`, with deduplicated embedded image extraction and honest encrypted/scanned warnings), `.docx`, `.md`, `.txt`, `.tex`, `.csv`, `.tsv`, `.json`, standalone `.png/.jpg/.jpeg`, and `.pptx` templates.
2. **Claim-First Restructuring & Attribution Hygiene**: Reorganize paper prose into one primary claim per slide (`title_abstract -> problem_gap -> method -> results -> discussion_limitations -> conclusion`) calibrated to `target_audience`, `slide_count_rule`, and `duration_minutes`. Explicitly distinguish the paper's own contributions from cited prior work; never fabricate metrics, sample sizes, or Figure/Table IDs not in `paper_registry.json`.
3. **Never Frame Schematics as Empirical Evidence**: Respect `is_schematic_not_data` tags in `paper_registry.json` (caption-prioritized detection + OR-merge across sightings). Slides with `role="results"` (or empirical result titles) that cite **only** schematic figures and zero empirical figures/tables are hard-blocked.
4. **Template Fidelity Without Silent Fallback**: When a real `.pptx` template is present, preserve its `slide_size`, `slideMaster`, `slideLayouts`, theme colors, and Latin + CJK (`a:ea`) fonts via `python-pptx` (clearing leftover sample slides and dangling `p14:sectionLst` references, removing empty unused placeholders). Never silently fall back to a blank synthetic OOXML deck if a template exists.
5. **Clean Academic Layout, Contrast & Complementary Notes**:
   - Auto-fit text down to `12 pt` floor (never crush `< 12 pt`), apply WCAG contrast (`>= 3.0` title, `>= 4.5` body/cells), keep `<= 5` concise bullets per content slide, embed multi-figure lists with aspect-ratio lock (`<= 5%` distortion), and render tables as native editable PowerPoint tables (`a:tbl`).
   - Author complementary `speaker_notes` (`>= 20` chars; transitions, spoken emphasis, conditions/limits, Q&A backup) — verbatim copy-paste (`Jaccard > 0.85`) is hard-blocked.
6. **Honest Render Parity & Harbor Contract**: Attempt LibreOffice PDF + PNG preview rendering (`soffice -> pdftoppm/fitz`), verify `pdf_page_count == slide_count`, record `pdf_fonts` and `blank_pages`, and log honestly (never fabricate previews) if `soffice` or theme fonts are missing locally. Sync verified audit metrics into `/app/output/result.json` with `--sync-result`.

## Mandatory 3-Step Execution Workflow

### Step 1: Extract Full Sources, Storyline Buckets, Verbatim Fig/Table Registry & Template Spec
```bash
python3 /skills/weekly-skill/scripts/extract_paper_storyline.py \
  --input-dir /input \
  --out-dir /app/work/ppt
```
Pass `--template <path_or_name>` when multiple `.pptx` files exist and disambiguation needs an explicit hint. Outputs `/app/work/ppt/paper_registry.json`, `/app/work/ppt/storyline_digest.md`, full text under `/app/work/ppt/extracted_sources/`, and extracted PDF/deck figures under `/app/work/ppt/extracted_media/`.

### Step 2: Read Full Extracted Sources & Author `/app/work/ppt/slide_plan.json`
Read the files listed in `storyline_digest.md` (`extracted_sources/*.txt`) and `paper_registry.json` (`figures_and_tables`, `constraints`, `template.layouts`). Author `/app/work/ppt/slide_plan.json` following the schema in `references/academic_ppt_spec.md`, citing ONLY verified `paper_anchors` and registered `figure_table_refs`.

### Step 3: Build Editable `.pptx`, Audit OOXML/Provenance, Render Previews & Sync Result
```bash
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
Exit code `0` confirms: real template inheritance (zero silent synthetic fallback), zero unused empty placeholders, consistent title font/position across slides `2..N`, zero canvas overflow, zero vertical text-box overflow, zero 2D shape overlap, zero crushed fonts (`< 12 pt`), zero image distortion (`> 5%`), zero fabricated Fig/Table IDs, zero schematic-as-results misuse, valid complementary speaker notes, `slide_count_rule` compliance, and full Harbor `output_contract` compliance.

## Exception Handling
- **Encrypted / scanned PDF**: Logged honestly in `warnings` and `source_records`; mark partial limits in `result.json` `uncertainty` without fabricating unread text.
- **Missing local theme fonts / LibreOffice**: Recorded in `font_availability.missing` and `render_verification`; never fake PNG/PDF previews.
- **Insufficient template placeholders**: Automatically falls back to aligned text/visual boxes inside the slide safe zone while still inheriting template master, fonts, and colors.

- **Claim-First Narrative & Visual QA**: Write quantified Action Titles (`<= 4` concise bullets/slide), cite `[Fig. X / Table Y / Sec. Z]` provenance, never bypass native template placeholders with hardcoded light-gray cards, and visually inspect `/app/work/ppt/deck_contact_sheet.png` (+ 1 targeted repair pass if any clipping, overlap, or contrast defect appears).

## Resources
- Narrative arc, `slide_plan.json` schema, typography & exception spec: `references/academic_ppt_spec.md`
- Scripts: `scripts/extract_paper_storyline.py`, `scripts/build_and_verify_deck.py`
- End-to-end offline self-test: `examples/self_test.py`
