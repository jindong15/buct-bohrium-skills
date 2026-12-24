# Statistical Decision Rules & Diagnostics Matrix (v3)

## 1. Test Selection by Study Design & Assumptions
| Study Design | Assumptions Checked | Parametric Primary | Non-Parametric / Robust Counterpart | Effect Sizes & CIs |
|---|---|---|---|---|
| 2 Independent Groups | Shapiro-Wilk / Jarque-Bera, Levene / Brown-Forsythe, `n >= 5` | Welch's t-test | Mann-Whitney U | `Hedges' g`, `Cliff's delta`, exact `t`-CI & bootstrap CI |
| `>= 3` Independent Groups | Per-group normality, Brown-Forsythe equal variance | One-Way ANOVA (equal var) / **Welch's One-Way ANOVA** (unequal var) | Kruskal-Wallis H | `eta^2`, `omega^2`, `epsilon^2`, Holm & BH-FDR post-hoc |
| Multi-Feature Screening (`--target-cols`) | Per-feature omnibus routing | Sorted by descending `eta^2` | Kruskal-Wallis where non-normal | Holm & BH-FDR across screened features |
| Continuous Multivariable (`>= 2` predictors) | Residual normality, **Breusch-Pagan heteroscedasticity**, VIF, leverage, Cook's D | Pearson `r` + Multivariable OLS | Spearman `rho` + **HC3 heteroscedasticity-robust SEs** | `R^2`, `adj_R^2`, `RMSE`, `std_beta`, Fisher-z CI, exact `t`-CI |
| Paired (`--paired-cols`) | Normality of paired differences | Paired t-test | Wilcoxon signed-rank | `Cohen's dz`, rank-biserial `r` |
| Categorical Contingency (`--contingency-cols`) | Minimum expected cell count | Pearson Chi-square | **`2×2` Fisher's exact test** | `Cramér's V`, Odds Ratio + Woolf CI (Haldane-Anscombe if 0 cell) |

## 2. Hard Interpretation & Integrity Guardrails
- **ID & Class Hygiene**: Automatically exclude `id`/`row_id`/sequential integer IDs from numeric analyses; detect integer-coded class variables (`target`, `y`, `origin`, `variety`, etc.).
- **Duplicate & Outlier Sensitivity**: Never silently delete duplicates or outliers; always publish `Full Sample` vs `Deduplicated` vs `Outlier-Trimmed` side by side.
- **No Bare p-Values & Finite JSON**: Report exact statistic, `df`, `p`, effect size, and `(1-alpha)*100%` CI; forbid `NaN`/`Infinity` tokens.
- **Reconciliation & Audit**: Confirm `rows_total`, `target_mean`, and `target_sd` in `statistical_report.md` match `statistical_results.json` within `1e-4`, raw SHA-256 unchanged, and `reproduce.sh` / `sql_audit_log.sql` present.
