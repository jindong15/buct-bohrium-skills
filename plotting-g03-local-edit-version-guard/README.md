# plotting-g03-local-edit-version-guard

Harbor Skill for **G03｜局部修改与连续版本保护** (`challenge-0000dcf9`).

## Structure
- `SKILL.md` — 4-step topological version-guarded local-edit workflow.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `scripts/inspect_case.py` — Round DAG & SHA-256 lineage planner.
- `scripts/build_round_prompt.py` — 4-block round prompt generator locking inherited edits & protected regions.
- `scripts/version_audit.py` — Localized pixel-diff analyzer, Before/After strip generator, and contract validator.
- `references/local-edit-and-versioning-rules.md` — Localized edit blending & drift-guard rules.
- `examples/self_test.py` — Self-contained 2-round continuous version test suite.
