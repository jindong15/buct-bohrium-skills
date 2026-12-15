---
name: ppt-template-layout-adapt
description: Faithful academic PPT template master/layout inheritance and deck-wide batch layout consistency workflow for Harbor ppt-710fbc72 (v2). Parses actual PDF papers, starting .pptx decks (text, speaker notes & embedded media), standalone figures, and template .pptx masters/themes/layouts; adapts ALL slides with genuine layout inheritance, aspect-ratio-locked image embedding (<= 5% distortion), distinct speaker notes, and Fig/Table provenance; audits OOXML overflow/fonts/aspect/notes and renders PDF+PNG previews.
---

# Academic Presentation Template & Layout Adaptation (`ppt-710fbc72` — v2)

Adapts research papers (including raw `.pdf` files without pre-extracted text) or starting draft `.pptx` decks to an organization's `.pptx` template masters and layouts with **100% deck-wide consistency**, **zero canvas overflow**, **aspect-ratio-locked figures**, **distinct speaker notes**, and **OOXML-verified layout & provenance checks**.

---

## Core Operating Rules (Non-Negotiable)

1. **Read Actual Template, Starting Deck, PDF & Media First**:
   - Run `inspect_template.py` FIRST to extract real `.pdf` text (`pymupdf`/`pypdf`/`pdftotext`), starting `.pptx` slides + embedded images (`extracted_media/`), template `slide_size`, `majorFont`/`minorFont`, `theme_colors`, `slideLayout` indices/placeholders, registered `Figure`/`Table` IDs, `slide_limit`, and `output_contract`. Never assume source contents from filenames.
2. **Apply Template Rules Uniformly Across ALL Slides (`1..N`)**:
   - Map every slide (`cover`, `agenda`, `content`, `two_column`, `figure_focus`, `conclusion`) to genuine template `slideLayout` indices; preserve master footers, theme font family, word-wrapped text (`word_wrap=True`), and typography scale (`title >= 24 pt`, `body >= 15 pt`, `caption >= 12 pt`; NEVER crush `< 12 pt`).
3. **Aspect-Ratio-Locked Figures & Two-Column Balance**:
   - Embed real paper or starting-deck figures via `figure_image` (with optional `figure_caption`); automatically compute centered aspect-ratio-locked `(x, y, cx, cy)` bounds (`|render_ratio - natural_ratio| / natural_ratio <= 5%`) and clean two-column layout (`50%` bullets left, `47%` figure right) with zero canvas overflow.
4. **Source Provenance, Distinct Speaker Notes & Render Parity**:
   - Write non-copy-pasted spoken `speaker_notes` onto every slide's `notesSlide`, ensure every `Figure`/`Table` reference matches `registered_figures`/`registered_tables`, attempt real `soffice -> PDF -> pdftoppm/pymupdf PNG` preview export, and log any missing renderer honestly in `uncertainty`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_template.py` | Extracts template `.pptx` size/theme/layouts, starting `.pptx` slides/notes/media, actual `.pdf` paper text, standalone figures & dimensions, registered Fig/Table IDs, and `output_contract` into `/app/work/ppt/template_profile.json` & `template_digest.md`. |
| `scripts/adapt_and_audit_deck.py` | Adapts `.pptx` preserving template layouts (`python-pptx` with `word_wrap`, two-column text+figure placement, aspect-ratio-locked `add_picture`, captions, and `notesSlide` writer, plus OOXML fallback), renders PDF + PNG previews, and audits OOXML layout links, canvas overflow, font floor/consistency, image aspect distortion (`<= 5%`), speaker-note uniqueness, Fig/Table provenance, and `result.json`. |
| `references/template-adaptation-spec.md` | Role-to-layout mapping guide, font hierarchy & CJK/Latin pairing rules, aspect-fit math, and batch QA checklist. |
| `examples/self_test.py` | Self-contained `tempfile` suite verifying clean template adaptation with aspect-locked figure + distinct notes AND blocking canvas overflow, stretched images (`> 5%`), crushed font (`< 12 pt`), inconsistent title fonts, fabricated `Fig. 9`, and copy-pasted notes. |

---

## 4-Step Execution Workflow

### Step 1 — Profile Template Masters, Starting Deck, PDF & Figures (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/ppt /app/output
python3 "$SKILL_DIR/scripts/inspect_template.py" \
  --input-dir /input \
  --out-dir /app/work/ppt
```
Read `/app/work/ppt/template_digest.md`, `/app/work/ppt/template_profile.json` (key excerpts), and `references/template-adaptation-spec.md`.

### Step 2 — Map ALL Slides to Template Layouts & Author `adapt_plan.json`
Write `/app/work/ppt/adapt_plan.json` assigning every slide (`1..N`, respecting `slide_limit`) an explicit `layout_index`, `claim_title`, concise `bullets[]` (`<= 4` items), optional `figure_image` (exact path from `available_images`) + `figure_caption` + `figure_refs[]`, and distinct spoken `speaker_notes`, plus `/app/output/result.json` (`case_id`, all `output_contract` fields, `layout_mapping`, `slide_evidence_map`, `batch_consistency`, `status`, `sources`, `uncertainty`).

### Step 3 — Adapt `.pptx`, Render Previews & Run OOXML Batch Audit (1 call)
```bash
python3 "$SKILL_DIR/scripts/adapt_and_audit_deck.py" \
  --profile /app/work/ppt/template_profile.json \
  --plan /app/work/ppt/adapt_plan.json \
  --out-pptx /app/output/adapted_presentation.pptx \
  --result /app/output/result.json \
  --report-out /app/work/ppt/layout_audit.json
```

### Step 4 — Resolve Every Audit Violation Before Delivery
Fix every error in `layout_audit.json` until `"passed": true` and `"error_count": 0`, review generated PDF/PNG previews when available, and confirm zero font-collapse, zero overflow, zero stretched figures, and zero fabricated citations across every slide.
