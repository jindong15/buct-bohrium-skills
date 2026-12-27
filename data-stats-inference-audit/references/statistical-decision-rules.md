# Statistical Decision & Interpretation Rules (v2)

## 1. Assumption Diagnostics & Method Selection Matrix
| Design | Assumption Check | Primary Parametric Method | Robust / Non-Parametric Method | Required Effect Size |
|---|---|---|---|---|
| 2 Independent Groups | Normality + Variance homogeneity | Welch's two-sample t-test | Mann-Whitney U | `Cohen's d`, `Hedges' g`, `Cliff's delta` |
| >=3 Independent Groups | Groupwise normality + Levene / Brown-Forsythe | Equal var: Classical ANOVA; Unequal var: **Welch's One-Way ANOVA** | Kruskal-Wallis `H` | `eta^2`, `omega^2`, `epsilon^2` + Holm/BH-FDR post-hoc |
| Multi-Feature Screening | Groupwise assumptions per feature (up to 20) | ANOVA / Welch ANOVA | Kruskal-Wallis | `eta^2`, `omega^2`, `epsilon^2` + Holm/BH-FDR omnibus |
| Continuous Multivariable | Linearity, outliers, collinearity (`VIF >= 10`) | Pearson `r` + **Multivariable OLS** (`X^T X b = X^T y`) | Spearman `rho` | `r`, `rho`, `R^2`, `adj_R^2`, `std_beta`, `VIF` + BH-FDR |
| Paired Design | Normality of differences `post - pre` | Paired t-test | Wilcoxon signed-rank | `Cohen's dz`, matched-pairs rank-biserial `r_rb` |
| Categorical Contingency | Minimum expected cell count (`< 5`) | Chi-square independence | `2×2` Fisher's exact test (`lgamma`) | `Cramér's V`, `Odds Ratio` + 95% CI |

## 2. Sensitivity Analysis Protocol
- **Exact Duplicates** (e.g., UCI Concrete 1030, Iris 150 bezdek): report counts and compare `Full Sample` vs `Deduplicated`.
- **Target IQR Outliers**: keep intact in primary sample and run `Outlier-Trimmed` comparison marking conclusion `ROBUST` vs `SENSITIVE`.
- **Pure-stdlib Accuracy**: compute `t_crit` via binary search over `_t_two_sided_p` (no hardcoded `2.086`!).
- **Chart Recommendations**: tie plot type to design (box+violin+jitter+95%CI, observed-vs-predicted+residual Q-Q, slopegraph, mosaic).

## 3. Interpretation Guardrails
1. Distinguish statistical significance (`p`) from practical significance (`Hedges' g`, `eta^2`, `omega^2`, `R^2`, `Cramér's V`, 95% CI width).
2. A 95% CI estimates uncertainty of the population parameter, NOT the spread of 95% of individuals.
3. Observational snapshots do not establish causation without randomized intervention.
