# data-stats-inference-audit

Auditable, assumption-verified statistical analysis and scientific interpretation Skill for SQLite databases and CSV/TSV/XLSX snapshots (`challenge-c0e1e220`, v2). Pure Python 3.8+ stdlib with optional `scipy.stats`.

## Key Capabilities
- Data-vs-reference table separation, coordinate-accurate `.xlsx` reading, and SQLite-vs-CSV snapshot parity checks.
- Accurate `t_crit` 95% CIs, Classical & Welch One-Way ANOVA (`eta^2`, `omega^2`), Kruskal-Wallis (`epsilon^2`), multi-feature omnibus screening, and Holm/BH-FDR post-hoc tests.
- Pure-stdlib Multivariable OLS regression (`R^2`, `adj_R^2`, `RMSE`, `F`, `beta`, `std_beta`, `SE`, `t`, `p_bh_fdr`, `95% CI`, `VIF`) + correlation BH-FDR.
- Paired t-test / Wilcoxon signed-rank and Chi-square / `2×2` Fisher exact test + Cramér's V + Odds Ratio 95% CI.
- Side-by-side sensitivity table (`Full Sample` vs `Deduplicated` vs `Outlier-Trimmed`), `chart_recommendations`, and independent methodological rigor validation.

## Layout
- `SKILL.md` — Workflow, CLI flags, and Harbor runtime contract
- `SUBMISSION.md` — Competition statement (`好任务` / `好作品` / `好效果`)
- `GITHUB_URL.txt` — Public GitHub link
- `references/statistical-decision-rules.md` — Decision matrix and interpretation guardrails
- `scripts/inspect_stats_case.py` — SQLite/CSV/TSV/XLSX profiler & parity checker
- `scripts/run_statistical_analysis.py` — Assumption-checked inference & sensitivity engine
- `scripts/validate_stats_result.py` — Independent rigor & contract validator
- `examples/self_test.py` — Zero-dependency 3-positive + 3-negative self-test suite
