# Analysis Plan Schema (`analysis_plan.json` v3)

Author `/app/work/pipeline/analysis_plan.json` only after reviewing the baseline outputs / `stage1_digest.md` when `/input/task.md` specifies additional questions, alternate tables, or custom targets. Stage 3 accepts flexible key aliases (`group`/`by`/`factor_col`, `target`/`outcome`/`response`, `predictors`/`features`/`x_cols`, `col_a`/`x`, `col_b`/`y`).

## Schema
```json
{
  "source": "dataset.db::measurements",
  "group_cols": ["species"],
  "target_cols": ["petal.length"],
  "predictor_cols": ["sepal.length", "sepal.width"],
  "questions": [
    {
      "id": "Q1",
      "text": "Original task question text from task.md",
      "type": "group_compare|correlation|regression|descriptive|chi_square",
      "group_col": "species",
      "target_col": "petal.length",
      "predictor_cols": ["sepal.length", "sepal.width"],
      "x_col": "sepal.length",
      "y_col": "petal.length"
    }
  ]
}
```

## Question Type Routing & Safety Rules
- `group_compare`: Requires `group_col` + `target_col`. Checks normality (`Shapiro-Wilk` or `Jarque-Bera`) and Brown-Forsythe equal variance; routes `k=2` between `welch_t_test` / `mann_whitney_u` and `k>=3` between `oneway_anova` / `welch_anova` / `kruskal_wallis`. Computes `eta^2`, `omega^2`, `Hedges' g`, `Cliff's delta`, Holm/BH-FDR for both parametric and MWU post-hoc, and exact Student-`t` + bootstrap 95% CIs.
- `regression`: Requires `target_col` + `predictor_cols` (`>= 2`, up to 20). Fits multiple OLS reporting model `F`/`p`, `R^2`, `adj_r2`, `RMSE`, `coef`, `std_beta`, `SE`, `t`, `p`, `p_BH`, exact `t`-95% CI, and auxiliary-regression `VIF` (`>= 5` warnings).
- `correlation`: Requires `y_col` (or `target_col`) + `predictor_cols` (or `x_col`). Computes Pearson `r` + Fisher 95% CI, Spearman `rho`, and simple OLS `R^2` for up to 20 predictors.
- `chi_square`: Requires `x_col` + `y_col` (two categorical variables). Computes contingency table, `chi2`, `df`, `p`, `Cramér's V`, `min_expected_cell`, and (for `2×2` tables) Fisher's exact test + Woolf Odds Ratio 95% CI.
- `descriptive`: Requires `target_col`. Summarizes `n`, mean, SD, median, IQR, exact `t`-95% CI, and IQR outliers.
- **Missing Column & Malformed Question Isolation**: Nonexistent columns yield `status: "skipped_missing_column"`; per-question errors are caught cleanly without crashing Stage 3.
- **Auto-Switch Source**: Passing `--plan` with a different `"source"` at `--resume-from 2` automatically re-runs Stage 1 to refresh `staged_rows.json`.
