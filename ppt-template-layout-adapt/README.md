# ppt-template-layout-adapt

Harbor Skill for **Academic Presentation Template and Layout Adaptation** (`ppt-710fbc72`).

## Structure
- `SKILL.md` — 4-step template master/layout inheritance and deck-wide consistency workflow.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `scripts/inspect_template.py` — Extracts slide dimensions, theme fonts/colors, and `slideLayout` placeholder geometry.
- `scripts/adapt_and_audit_deck.py` — Adapts `.pptx` to template specs and runs OOXML batch audit on layouts, canvas bounds, font floors, and image aspect ratios.
- `references/template-adaptation-spec.md` — Placeholder mapping, typography scale, and aspect-lock rules.
- `examples/self_test.py` — Zero-dependency verification suite.
