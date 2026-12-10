# ppt-academic-gen-edit

Harbor Skill for **Academic Presentation Generation and Editing** (`ppt-6ad93034`).

## Structure
- `SKILL.md` — 4-step evidence-mapped deck generation and surgical editing workflow.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `scripts/inspect_presentation_case.py` — Parses paper/PDF/case inputs, Fig/Table registry, template layouts, and starting deck snapshot.
- `scripts/edit_and_verify_deck.py` — Builds/edits editable `.pptx`, generates `slide_diff.json`, enforces provenance/density/note uniqueness, attempts preview render, and validates `result.json`.
- `references/academic-deck-editing-rules.md` — Narrative structure, surgical diff, and provenance rules.
- `examples/self_test.py` — Zero-dependency verification suite.
