---
name: ppt-template-layout-adapt
description: Faithful academic PPT template master/layout inheritance and deck-wide batch layout consistency workflow for Harbor ppt-710fbc72 (v3). Disambiguates template vs starting deck, extracts full PDF/DOCX/text sources and embedded media, adapts ALL slides via genuine placeholder-type matching (single/two-column, native tables, aspect-locked multi-figures, Latin+CJK fonts, WCAG contrast, footers/slide numbers, distinct speaker notes), audits 2D overlap/overflow/consistency/provenance, renders PDF+PNG previews, and syncs result.json + adaptation_report.md.
---

# Academic Presentation Template & Layout Adaptation (`ppt-710fbc72` — v4)

Adapts research papers (`.pdf` with PyMuPDF vector-plot 180 DPI autocrop fallback, `.docx`, `.md`, `.tex`) or starting `.pptx` drafts to a specified `.pptx` template with **genuine master/layout inheritance**, **4 publication visual layouts** (`kpi_strip` / `two_column_cards` / `figure_evidence` / `academic_table` three-line `a:tbl` using template theme accent colors), **zero unused placeholders**, **zero 2D overlaps or text overflow**, **aspect-ratio-locked figures (`<= 5%`)**, **Latin+CJK typography**, **work-only contact sheet QA** (`/app/work/ppt/deck_contact_sheet.png`), and **merge-safe `--sync-result`**.

> **Visual Quality Mandate**: Use quantified Action Titles, keep `<= 4` concise bullets per slide/card, mix `layout_style` primitives across slides `2..N`, and inspect `/app/work/ppt/deck_contact_sheet.png` after LibreOffice rendering.

## Core Operating Rules (Non-Negotiable)

1. **Read Full Sources, Template & Starting Deck First**:
   - Run `inspect_template.py` FIRST. Read `template_digest.md`, the extracted full source files under `/app/work/ppt/extracted_sources/`, and `references/template-adaptation-spec.md`. Never rely on truncated previews or assume file contents from filenames.
   - Check `constraints` in `template_digest.md`: honor `slide_count_rule` (`exact_slides` / `min_slides` / `max_slides`), `duration_minutes`, `target_audience`, `required_output_files`, and all `output_contract` keys.
2. **True Template Inheritance Across Slides `1..N`**:
   - Never recreate blank slides or discard a real `.pptx` template. Match `layout_index` to the template's layout roles (`cover`, `content`, `two_column`, `picture_caption`, `section`).
   - Populate `title`/`ctrTitle`, `subtitle`, `body`/`obj`/`pic`, `ftr`, `sldNum`, and `dt` placeholders cleanly; unused content placeholders are stripped automatically so zero `"Click to add text"` ghosts remain.
3. **Typography, Contrast, Figures & Tables**:
   - Pair theme Latin + CJK (`a:ea`) fonts, enforce `>= 12 pt` hard floor (`title >= 24 pt`, `body >= 15 pt`), keep title `(x, y)` and font consistent across slides `2..N`, and preserve WCAG text contrast.
   - Embed real figures via `figure_image` or `figures[]` (aspect-locked `<= 5%`) and structured quantitative comparisons via native `table` (`headers`, `rows`, `caption`).
4. **Provenance, Speaker Notes & Render Parity**:
   - Every `Figure`/`Table` reference must exist in `registered_figures`/`registered_tables`, every slide needs `paper_anchors[]` and non-copy-pasted spoken `speaker_notes`, and `adapt_and_audit_deck.py` must pass with `"error_count": 0`. Log any missing renderer (`soffice`) or missing font honestly in `uncertainty`.

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_template.py` | Disambiguates template vs starting deck, profiles `slide_size`, theme Latin/EA fonts, colors, layouts, `fc-list` availability, starting-deck baseline issues & media, full `.pdf`/`.docx`/text extraction, and task constraints. |
| `scripts/adapt_and_audit_deck.py` | Adapts `.pptx` via `python-pptx` placeholder inheritance, two-column/multi-figure/table builders, CJK+Latin contrast & non-crushing auto-fit; audits OOXML bounds, 2D overlap, text-box overflow, consistency, aspect ratio, provenance & notes; renders PDF+PNG; syncs `result.json` & `adaptation_report.md`. |
| `references/template-adaptation-spec.md` | Role-to-layout mapping, Latin+CJK font/contrast rules, table & multi-figure rules, and batch QA checklist. |
| `examples/self_test.py` | Self-contained `tempfile` suite verifying multi-layout template adaptation + starting-deck migration AND rejecting overflow, 2D overlap, `<12 pt` font, stretched image, mixed title pos/font, fabricated `Fig. 9`, copy-pasted notes & missing contract keys. |

## 4-Step Execution Workflow

### Step 1 — Inspect Template, Starting Deck, Full Sources & Constraints
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/ppt /app/output
python3 "$SKILL_DIR/scripts/inspect_template.py" \
  --input-dir /input \
  --out-dir /app/work/ppt
```
(Optional flags: `--template-file <path>`, `--starting-deck-file <path>` if multiple `.pptx` files have ambiguous names.)
Read `/app/work/ppt/template_digest.md`, `/app/work/ppt/extracted_sources/*`, and `references/template-adaptation-spec.md`.

### Step 2 — Author `/app/work/ppt/adapt_plan.json` & Seed `/app/output/result.json`
Write `/app/work/ppt/adapt_plan.json` matching `template_profile.json` layouts and `slide_count_rule`:
```json
{
  "footer_text": "Lab Seminar | Source Paper",
  "date_text": "2026-12",
  "hide_footer_on_cover": true,
  "slides": [
    {
      "slide_no": 1,
      "role": "cover",
      "layout_index": 0,
      "claim_title": "Main Paper Title",
      "subtitle": "Research Focus & Scope",
      "authors": "Author List",
      "paper_anchors": ["Abstract"],
      "speaker_notes": "Welcome the audience and frame the core research question."
    },
    {
      "slide_no": 2,
      "role": "two_column",
      "layout_index": 2,
      "claim_title": "Kinetic Yield Peaks at 48 h (Fig. 1)",
      "bullets": ["1.8x TOF gain over baseline", "Stable across 48 h continuous run"],
      "figure_image": "/app/work/ppt/extracted_media/fig1.png",
      "figure_caption": "Fig. 1: Bench-scale kinetic profile.",
      "figure_refs": ["Fig. 1"],
      "paper_anchors": ["Section 3.1, Fig. 1"],
      "speaker_notes": "Explain why the 48-hour plateau confirms catalyst durability."
    }
  ]
}
```
Supported optional slide keys: `left_bullets[]`, `right_bullets[]`, `figures: [{"image_path": "...", "caption": "..."}]`, `table: {"headers": [...], "rows": [[...]], "caption": "..."}`.
Seed `/app/output/result.json` with `case_id`, all `output_contract` fields, `status`, `sources`, and `uncertainty`.

### Step 3 — Adapt `.pptx`, Render Previews, Audit & Sync Outputs
Use the exact output `.pptx` path required by `required_output_files` (default `/app/output/adapted_presentation.pptx`):
```bash
python3 "$SKILL_DIR/scripts/adapt_and_audit_deck.py" \
  --profile /app/work/ppt/template_profile.json \
  --plan /app/work/ppt/adapt_plan.json \
  --out-pptx /app/output/adapted_presentation.pptx \
  --result /app/output/result.json \
  --report-out /app/work/ppt/layout_audit.json \
  --md-report-out /app/output/adaptation_report.md \
  --sync-result
```

### Step 4 — Resolve Every Audit Error & Inspect Previews
Fix every entry in `layout_audit.json` until `"passed": true` and `"error_count": 0`. Inspect `/app/output/slide_previews/*.png` (when `soffice` is available) and `/app/output/adaptation_report.md` before finishing.
