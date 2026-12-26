# Academic Presentation Generation & Surgical Editing (`ppt-academic-gen-edit` v4)

Evidence-mapped academic `.pptx` generation and true surgical editing Skill for **Bohrium Playground · 2026-12** (`ppt-6ad93034`).

## Highlights (v4)
- **PDF Vector-Plot Fallback (`scripts/inspect_presentation_case.py`)**: Extracts embedded bitmaps AND auto-renders/crops high-ink figure regions at 180 DPI when PDF figures are vector-only.
- **4 Publication Visual Layouts + True Surgical Edit (`scripts/edit_and_verify_deck.py`)**: Preserves verbatim `keep` slide verification, rollback backup, descending-index `remove` + `p14:sectionLst` cleanup, AND adds `kpi_strip`, `two_column_cards` (`_Header`-safe), `figure_evidence` (58%/40%), and three-line `academic_table` (`a:tbl`).
- **Work-Only Contact Sheet & Merge-Safe Sync**: Emits `/app/work/ppt/deck_contact_sheet.png` after LibreOffice rendering and never overwrites custom keys in `result.json`.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
