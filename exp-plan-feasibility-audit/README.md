# exp-plan-feasibility-audit

Source-grounded, 7-category experimental plan feasibility assessment and anti-rubber-stamp verification Skill (`challenge-2e2c5820`).

## Key Capabilities
- Audits all versioned candidate plans (default 3 versions) across 7 mandatory categories: hypotheses/variables, controls, 4-state equipment/materials readiness, exact time/cost arithmetic, finite parameter ranges, risks/fallbacks, and ethics/safety approval paths.
- Never treats omitted plan details as satisfied (`missing_info` -> never `feasible`).
- Emits actionable `feasible` / `conditionally_feasible` (with numbered prerequisite conditions) / `infeasible` (with exact arithmetic/domain blockers) verdicts and enforces anti-rubber-stamp validation.

## Quick Self-Test
```bash
python3 examples/self_test.py
```
