# Statistical Decision & Interpretation Rules

## 1. Assumption Diagnostics & Method Selection Matrix
| Design | Assumption Check | Primary Parametric Method | Non-Parametric / Robust Method | Required Effect Size |
|---|---|---|---|---|
| 2 Independent Groups | Normality (`p >= 0.05` & `n >= 10` or `|skew| < 1.5`) + Variance homogeneity | Welch's two-sample t-test (default over Student's t for variance robustness) | Mann-Whitney U (rank-sum) | Cohen's d, Hedges' g, Cliff's delta |
| >=3 Independent Groups | Groupwise normality + Levene / Brown-Forsythe variance test | One-way ANOVA (`F`, `df1`, `df2`) | Kruskal-Wallis `H` (`df = k - 1`) | Eta-squared (`eta^2`), Epsilon-squared (`eps^2`) |
| Post-hoc Pairwise (>=3 Groups) | Triggered whenever >=3 groups compared | Pairwise Welch's t-test | Pairwise Mann-Whitney U | Pairwise Hedges' g + Holm-Bonferroni & BH-FDR adjusted p-values |
| 2 Continuous Variables | Linearity / bivariate outliers | Pearson `r` + OLS regression (`slope`, `intercept`, `R^2`) | Spearman rank correlation `rho` | `r`, `rho`, `R^2` + 95% CI |

## 2. Exact Duplicate & Edge-Case Handling
- **Exact duplicate rows** (common in attributed scientific snapshots such as UCI Concrete `1030` rows with `25` exact duplicates or Iris `150` bezdek variant with `1` exact duplicate):
  - Never silently drop rows without logging.
  - Report exact duplicate count and run sensitivity analysis comparing `all_rows` vs `exact_duplicates_removed`.
- **Small sample size (`n < 5` per group)**: Mark normality checks as underpowered, prefer exact/rank-based interpretation, and log uncertainty.
- **Zero variance within any group (`sd == 0`)**: Guard against division by zero in t/F/Cohen's d, emit explicit `zero_variance_guard` flag, and fall back to non-parametric rank comparison.
- **High missingness (`> 20%` in a column)**: Report exact missingness rate and listwise vs available-case `n` explicitly; never replace missing values with `0`.

## 3. Interpretation Guardrails
1. **Statistical vs Practical Significance**: Always evaluate both `p`-value and effect size magnitude (`|g| < 0.2` negligible, `0.2–0.5` small, `0.5–0.8` medium, `>= 0.8` large; `eta^2`: `0.01` small, `0.06` medium, `0.14` large). With large `n` (e.g., `n = 1030`), tiny differences can yield `p < 0.001` despite negligible practical impact.
2. **Confidence Interval Semantics**: A 95% CI estimates uncertainty in the population parameter (e.g., mean or mean difference), NOT the range containing 95% of individual observations.
3. **Observational vs Causal Claims**: Unless randomized intervention design is confirmed in source materials, state associations rather than causal proof.
