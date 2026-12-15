# data-stats-inference-audit

Reproducible, assumption-checked scientific statistical analysis and interpretation Skill supporting both tabular files (CSV/TSV/JSON/XLSX) and actual SQLite databases (`.db`/`.sqlite`/`.sqlite3`) (`challenge-c0e1e220`).

## Key Capabilities
- **Native SQLite + Tabular Profiling**: Inspects `sqlite_master`, `PRAGMA table_info`, row counts, NULL rates, zero-variance flags, and exact duplicate counts.
- **Automatic Assumption Checking & Test Routing**: Normality + variance homogeneity diagnostics route between Welch's t-test / Mann-Whitney U (2 groups) and One-Way ANOVA / Kruskal-Wallis H (>=3 groups) with Holm-Bonferroni & BH-FDR post-hoc corrections.
- **Effect Sizes & 95% CIs on Every Inference**: Cohen's d, Hedges' g, Cliff's delta, eta-squared, epsilon-squared, Pearson r, Spearman rho, OLS R^2, plus analytic & deterministic `seed=42` bootstrap 95% CIs.
- **Exact Duplicate Sensitivity Analysis**: Explicitly compares full vs deduplicated estimates whenever exact duplicate rows exist—never silently dropping data.
- **Pure-Stdlib + Optional `scipy.stats` Engine**: Runs reliably with zero external dependencies and auto-upgrades to `scipy.stats` when installed.

## Quick Self-Test
```bash
python3 examples/self_test.py
```
