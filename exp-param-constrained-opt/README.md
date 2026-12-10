# exp-param-constrained-opt

Harbor Skill for **Constrained Optimization of Experimental Parameters** (`challenge-ec02b694`).

## Structure
- `SKILL.md` — 4-step constrained bounded parameter optimization workflow across 3 versioned candidate plans.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `scripts/extract_constraints.py` — Extracts finite domains, coupled constraints, pricing/booking terms, and `output_contract`.
- `scripts/verify_feasible_plans.py` — Audits 3 candidate plans for bound/step compliance, deterministic cost/time arithmetic, budget caps, stopping rules, and prospective honesty.
- `references/constrained-opt-rules.md` — Finite-domain optimization and Pareto trade-off rules.
- `examples/self_test.py` — Zero-dependency verification suite.
