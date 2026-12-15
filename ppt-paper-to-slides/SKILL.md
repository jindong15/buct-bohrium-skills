---
name: ppt-paper-to-slides
description: Converts academic papers (PDF, Markdown, JSON) plus optional .pptx templates and paper figures into claim-driven, evidence-grounded editable .pptx slide decks with verbatim Figure/Table registry verification, aspect-ratio-locked two-column figure layout, OOXML overflow/font-floor/distortion auditing, non-repetitive speaker notes, and PDF/PNG preview rendering.
---

# Academic Paper-to-Slides Conversion (`ppt-paper-to-slides` v2)

Transform real research manuscripts into concise, audience-calibrated, editable `.pptx` presentations where every claim, number, figure, and table citation is verified against the actual source paper and every slide passes OOXML geometry and readability checks.

## Hard Guardrails
1. **Read the Real Paper & Template First**: Always run `scripts/extract_paper_storyline.py` on `/input` (multi-engine PDF: `pymupdf -> pypdf -> pdftotext`, Markdown, JSON, raster images, `.pptx` templates). Never fabricate metrics, sample sizes, or Figure/Table numbers not registered in `paper_registry.json`.
2. **Never Frame Schematics as Empirical Results**: Respect `is_schematic_not_data` tags in `paper_registry.json`; do not describe conceptual workflow diagrams as quantitative evidence.
3. **Enforce Clean Academic Slide Layout**:
   - Use claim-driven titles (`24–28 pt`), concise bullets (`<= 5` per slide, `15–18 pt`, `word_wrap=True`), and `12 pt` captions.
   - When embedding a real paper figure (`figure_image`), use automatic two-column text+figure layout with aspect-ratio-locked fitting (`<= 5%` distortion) and zero canvas overflow.
   - Write genuinely complementary `speaker_notes` (talking points, transitions, Q&A anticipations) — never copy-paste bullets (`Jaccard > 0.88` is blocked).
4. **Render Real Previews & Validate Harbor Contract**: Attempt LibreOffice PDF + PNG preview export (`soffice -> pdftoppm/fitz`), log honestly if LibreOffice is unavailable, and verify `/app/output/result.json` contains `case_id`, `status`, `sources`, `uncertainty`, and all `output_contract` fields.

## Mandatory 3-Step Execution Workflow

### Step 1: Extract Paper Storyline, Verbatim Figure/Table Registry & Template Spec
```bash
python3 /skills/weekly-skill/scripts/extract_paper_storyline.py \
  --input-dir /input \
  --out-dir /app/work/ppt
```
Produces `/app/work/ppt/paper_registry.json` (sections, anchors `B001..`, registered Fig/Table IDs, image assets, template layouts & theme fonts) and `/app/work/ppt/storyline_digest.md`.

### Step 2: Author `/app/work/ppt/slide_plan.json` & `/app/output/result.json`
Construct a structured slide plan citing ONLY verified `paper_anchors` and registered `figure_table_refs` (plus optional `figure_image` and `figure_caption` for two-column figure slides), with complementary `speaker_notes` on every slide.

### Step 3: Build Editable `.pptx`, Audit OOXML Geometry & Render PDF/PNG Previews
```bash
python3 /skills/weekly-skill/scripts/build_and_verify_deck.py \
  --registry /app/work/ppt/paper_registry.json \
  --plan /app/work/ppt/slide_plan.json \
  --out-pptx /app/output/presentation.pptx \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-report /app/work/ppt/verify_report.json
```
Exit code `0` confirms: zero fabricated Fig/Table IDs, zero canvas overflow, zero crushed fonts (`< 12 pt`), zero image aspect distortion (`> 5%`), non-repetitive speaker notes, valid editable `.pptx`, and full Harbor `output_contract` compliance.

## Resources
- Academic deck design rules: `references/paper-to-slides-rules.md`
- Scripts: `scripts/extract_paper_storyline.py`, `scripts/build_and_verify_deck.py`
- End-to-end self-test: `examples/self_test.py`
