---
name: data-stats-inference-audit
description: Auditable turnkey statistical analysis, assumption-checked hypothesis testing, Welch/Classical ANOVA (eta^2, omega^2), Kruskal-Wallis, --target-cols multi-feature screening (sorted by eta^2), multivariable OLS with VIF + residual normality + Breusch-Pagan + Cook's D + HC3 robust SEs, paired t/Wilcoxon, chi-square/Fisher exact contingency, ID exclusion, unit extraction, SQL audit log, finite-JSON reconciliation, sensitivity tables, and chart recommendations for SQLite/CSV/TSV/XLSX (challenge-c0e1e220, v5).
---

# Statistical Analysis & Scientific Interpretation (`data-stats-inference-audit` — v5)

Performs reproducible, assumption-verified statistical inference on SQLite databases (`.db`/`.sqlite`/`.sqlite3`) and CSV/TSV/XLSX snapshots, delivering complete effect sizes, accurate 95% CIs, multiplicity adjustments, multivariable OLS + VIF, paired/contingency tests, side-by-side duplicate & outlier sensitivity tables, chart recommendations, and honest scientific interpretation.

## Hard Guardrails
1. **Inspect Real Sources First (Data vs. Reference)**: Separate `data` tables from `reference`/`dictionary` tables (never analyze a `data_dictionary` table by accident) and cross-check SQLite-vs-CSV snapshot parity.
2. **Never Silently Drop Duplicates or Outliers**: When exact duplicates or IQR outliers exist, report counts explicitly and run **side-by-side sensitivity analyses** (`Full Sample` vs `Deduplicated` vs `Outlier-Trimmed`).
3. **Verify Assumptions & Match Test to Design**:
   - 2 independent groups -> Welch's t-test vs Mann-Whitney U (`Hedges' g`, `Cliff's delta`).
   - `>=3` independent groups -> Classical ANOVA (`eta^2`, `omega^2`), Welch's One-Way ANOVA, Kruskal-Wallis (`epsilon^2`) + Holm-Bonferroni & BH-FDR post-hoc + multi-feature screening (up to 20 features).
   - Continuous multivariable -> Pearson `r`, Spearman `rho` (with Holm/BH-FDR) + **Multivariable OLS (`R^2`, `adj_R^2`, `RMSE`, `F`, `beta`, `std_beta`, `SE`, `t`, `p_bh_fdr`, `95% CI`, `VIF`)**.
   - Paired -> Paired t-test (`Cohen's dz`) vs Wilcoxon signed-rank (`r_rb`).
   - Contingency -> Chi-square (`Cramér's V`) + `2×2` Fisher's exact test & Odds Ratio `95% CI`.
4. **Never Report Bare p-Values**: Every test carries statistic, df, exact p-value, effect size, and finite 95% CI (analytic with accurate `t_crit` + deterministic `seed=42` bootstrap).
5. **Interpret Honestly**: Distinguish statistical vs practical significance, never treat a 95% CI as an individual range, never claim causation from observational snapshots, and disclose missing `scipy` approximations honestly.

## Mandatory 3-Step Execution Workflow

### Step 1 — Inspect Case, SQLite Tables & Snapshot Parity
```bash
python3 /skills/weekly-skill/scripts/inspect_stats_case.py \
  --input-dir /input \
  --out-dir /app/work/stats
```
Read `/app/work/stats/stats_digest.md` and `references/statistical-decision-rules.md`.

### Step 2 — Run Assumption-Checked Statistical Analysis & Sensitivity Suite
```bash
python3 /skills/weekly-skill/scripts/run_statistical_analysis.py \
  --profile /app/work/stats/stats_profile.json \
  --out-dir /app/output \
  --seed 42
```
Optional targeting flags: `--table <name>`, `--group-col <col>`, `--target-col <col>`, `--target-cols <ALL|c1,c2>`, `--corr-cols <x1,x2>`, `--paired-cols <pre,post>`, `--contingency-cols <c1,c2>`, `--alpha 0.05`.
Emits `statistical_results.json`, `statistical_report.md` (with side-by-side Sensitivity Table & Chart Recommendations), and semantically mapped `result.json`.

### Step 3 — Independent Statistical Rigor & Contract Validation
```bash
python3 /skills/weekly-skill/scripts/validate_stats_result.py \
  --profile /app/work/stats/stats_profile.json \
  --stats-json /app/output/statistical_results.json \
  --report /app/output/statistical_report.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-audit /app/work/stats/stats_audit.json
```
Exit code `0` verifies assumptions, effect sizes, finite 95% CIs, multiplicity adjustments, multivariable OLS/VIF (when applicable), duplicate sensitivity table, `chart_recommendations`, practical-vs-statistical interpretation, and Harbor `output_contract` compliance.

## Resources
- Statistical decision matrix: `references/statistical-decision-rules.md`
- Scripts: `scripts/inspect_stats_case.py`, `scripts/run_statistical_analysis.py`, `scripts/validate_stats_result.py`
- End-to-end self-test: `examples/self_test.py`
