# plotting-g04-bilingual-text-fix

Harbor Skill for **G04｜文字修正与中英双语排版** (`challenge-f2630d48`).

## Structure
- `SKILL.md` — 5-step text correction & EN/ZH/bilingual typography workflow.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `scripts/inspect_case.py` — Extracts case specs, label targets, language mode, and safe `environment/resources.yaml` metadata.
- `scripts/build_edit_plan.py` — Generates smart scientific line wraps and locked image-edit prompts.
- `scripts/audit_text_edit.py` — Validates output images, symbol/qualifier fidelity, language mode, and `result.json` contract compliance.
- `references/typography-and-symbol-rules.md` — Bilingual hierarchy and symbol preservation rules.
- `examples/self_test.py` — Self-contained local verification suite.
