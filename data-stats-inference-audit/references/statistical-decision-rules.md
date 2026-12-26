# Statistical Decision Rules (`data-stats-inference-audit` v4)

## 1. Test Routing by Design
- **2 independent groups**: Welch's `t`-test (`Hedges' g`, exact `t`-CI) alongside Mann-Whitney U when skewed.
- **3+ independent groups** (e.g., Iris species, Wine cultivar/origin): Classical ANOVA (`eta^2`, `omega^2`) + Welch One-Way ANOVA + Kruskal-Wallis (`epsilon^2`) + pairwise post-hoc with **Holm-Bonferroni & BH-FDR**.
- **Multiple continuous outcomes**: `screen_features()` sorted descending by `eta^2` with Holm/BH-FDR.
- **Continuous multivariable regression**: `ols_regression()` reporting `R^2`, `adj_R^2`, `RMSE`, `F`, `beta`, `std_beta`, `SE`, `SE_HC3`, `p`, `p_BH`, `p_HC3`, exact `t`-CI, `VIF`, Breusch-Pagan heteroscedasticity LM test, and Cook's D.
- **Paired designs**: `paired_test()` (`Cohen's dz`, Wilcoxon signed-rank).
- **2x2 contingency**: `fisher_2x2()` (exact Fisher `p` + Haldane-adjusted OR 95% CI).

## 2. Never Report Bare p-Values
Every inferential claim MUST pair test statistic, `df`, `p` (plus adjusted `p_holm`/`p_bh` when multiple comparisons), effect size, and finite CI (honoring `alpha`). Explicitly separate **statistical significance** from **practical significance** and avoid causal claims on observational snapshots.

## 3. Three-Way Sensitivity
When exact duplicates or outliers exist, run `three_way_sensitivity(full_rows, dedup_rows, trimmed_rows, fn)` side by side and state whether findings hold, shift magnitude, or flip significance.
