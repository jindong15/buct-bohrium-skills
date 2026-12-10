# plotting-g01-series-asset-style-unify

Harbor Skill for **G01｜系列图的素材与风格统一** (`challenge-c6011c12`).

## Structure
- `SKILL.md` — 5-step Anchor-First series asset & visual style unification workflow.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `scripts/inspect_case.py` — Catalogs series figures, source dimensions/orientations, node counts, assets, and resources.
- `scripts/build_style_registry.py` — Produces reusable `style_config.json`, `asset_mapping.json`, and locked figure prompts.
- `scripts/audit_series.py` — Audits orientation parity, SVG palette/font coherence, registries, and `result.json`.
- `references/series-unification-rules.md` — Anchor-First unification & SVG `<defs>` reuse guide.
- `examples/self_test.py` — Self-contained 3-figure series verification suite.
