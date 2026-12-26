# Academic Presentation Template & Layout Adaptation (`ppt-template-layout-adapt` v4)

Template-inheriting academic `.pptx` adaptation Skill for **Bohrium Playground · 2026-12** (`ppt-710fbc72`).

## Highlights (v4)
- **PDF Vector-Plot Fallback (`scripts/inspect_template.py`)**: Extracts embedded bitmaps AND auto-renders/crops high-ink figure regions at 180 DPI for vector-only PDF figures.
- **True Template Inheritance + 4 Publication Visual Layouts (`scripts/adapt_and_audit_deck.py`)**: Preserves real template `slideMaster`/`slideLayout`, placeholder matching, Latin+CJK (`a:ea`) fonts, WCAG contrast, AND adds `kpi_strip`, `two_column_cards` (`_Header`-safe), `figure_evidence` (58%/40%), and three-line `academic_table` (`a:tbl`).
- **Work-Only Contact Sheet & Merge-Safe Sync**: Emits `/app/work/ppt/deck_contact_sheet.png` after LibreOffice rendering and never overwrites custom keys in `result.json`.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
