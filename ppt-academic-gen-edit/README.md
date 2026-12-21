# Academic Presentation Generation & Surgical Editing (`ppt-academic-gen-edit` v3)

Evidence-mapped academic PPT generation and true surgical editing Skill for **Bohrium Playground · 2026-12** (`ppt-6ad93034`, *学术 PPT 生成与编辑*).

## Highlights
- **Full-Source Inspector & Deck Disambiguator (`scripts/inspect_presentation_case.py` v3)**: Extracts `.pdf`/`.docx`/`.md`/`.txt`/`.tex`/`.csv`/`.tsv`/`.json` to `extracted_sources/`, extracts deduplicated media, disambiguates `template_deck` vs `starting_deck`, checks `fc-list` font availability, builds caption-prioritized Figure/Table registry (`is_schematic_not_data` OR-merge), and parses `case.json` + `task.md` constraints.
- **Generator & True Surgical Editor (`scripts/edit_and_verify_deck.py` v3)**: No silent synthetic fallback on real decks; supports `keep` (post-save `untouched_verified`), `edit` (replaces pics cleanly), `remove` (descending delete + `p14:sectionLst` cleanup), `add` (inherits layouts + strips empty placeholders), rollback `--backup-out`, native `a:tbl` tables, aspect-locked multi-figure tiling, Latin+CJK (`a:ea`) font pairing, WCAG contrast, OOXML overlap/overflow/schematic-as-results audits, LibreOffice PDF/PNG parity, `--sync-result`, and `--md-report-out`.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
