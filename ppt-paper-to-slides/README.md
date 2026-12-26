# Academic Paper-to-Slides Conversion (`ppt-paper-to-slides` v4)

Visually diverse, action-titled, template-inheriting academic presentation Skill for **Bohrium Playground · 2026-12** (`ppt-c7b80f0d`, *From Research Paper to Academic Presentation*).

## Highlights (v4)
- **PDF Vector-Plot Fallback Extraction (`scripts/extract_paper_storyline.py` v4)**: Extracts embedded bitmaps AND automatically renders/crops high-ink figure bands on figure-caption PDF pages via PyMuPDF + PIL when plots are pure vector graphics.
- **4 Publication-Grade Visual Layouts (`scripts/build_and_verify_deck.py` v4)**: Mix `kpi_strip` (rounded metric cards), `two_column_cards` (symmetric comparison cards), `figure_evidence` (58%/40% golden split), and `academic_table` (three-line native `a:tbl`) while inheriting real `.pptx` template masters, Latin+CJK (`a:ea`) fonts, WCAG contrast, and `>= 12 pt` readability.
- **Work-Only Contact Sheet QA & Merge-Safe Sync**: Emits `/app/work/ppt/deck_contact_sheet.png` after LibreOffice rendering for visual density inspection; blocks schematic-as-empirical misuse, fabricated Fig/Table IDs, overlaps, and distortion; `--sync-result` never overwrites custom keys.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
