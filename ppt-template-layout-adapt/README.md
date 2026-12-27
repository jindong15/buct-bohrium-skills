# ppt-template-layout-adapt

Harbor Skill for **Academic Presentation Template and Layout Adaptation** (`ppt-710fbc72`, v3).

## Structure
- `SKILL.md` — 4-step template master/layout inheritance and deck-wide consistency workflow.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `scripts/inspect_template.py` — Disambiguates template vs starting deck, profiles slide size, Latin/EA/CS theme fonts & colors, `slideLayout` placeholders, `fc-list` font status, starting-deck baseline defects, full PDF/DOCX/text sources, and task constraints.
- `scripts/adapt_and_audit_deck.py` — Adapts `.pptx` with genuine placeholder inheritance, two-column/multi-figure/table builders, CJK+Latin contrast & non-crushing auto-fit; runs OOXML audit (bounds, 2D overlap, text-box overflow, consistency, aspect ratio, provenance, notes); renders PDF/PNG previews; syncs `result.json` and writes `adaptation_report.md`.
- `references/template-adaptation-spec.md` — Placeholder-role mapping, Latin+CJK font/contrast rules, table/multi-figure rules, and batch QA checklist.
- `examples/self_test.py` — Self-contained `tempfile` verification suite covering multi-layout adaptation, starting-deck migration, and 10 negative guard checks.
