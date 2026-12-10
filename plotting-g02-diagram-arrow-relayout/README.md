# plotting-g02-diagram-arrow-relayout

Harbor Skill for **G02｜关系图的箭头校正与版面重排** (`challenge-1233bebf`).

## Structure
- `SKILL.md` — 5-step topology-locked arrow correction and LR/TB diagram reflow workflow.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `scripts/inspect_case.py` — Parses diagram nodes, edges, corrections, target orientation, and resources.
- `scripts/plan_topology.py` — Cycle-aware layer planner, outer-lane feedback router, wireframe SVG, and checklist generator.
- `scripts/validate_output.py` — Validates output orientation, edge-checklist completeness, and `result.json` contract.
- `references/diagram-arrow-and-layout-rules.md` — Arrow taxonomy and layout reflow guidelines.
- `examples/self_test.py` — Self-contained 6-node reflow + arrow-fix + feedback cycle verification suite.
