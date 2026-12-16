# Analysis Plan Schema (`analysis_plan.json`)

Write `/app/work/pipeline/analysis_plan.json` after reviewing `/app/work/pipeline/stage1_digest.md` and `/input/task.md` so Stage 3 and Stage 4 answer **every** explicit task question rather than guessing a single generic test.

## Schema
```json
{
  "source": "dataset.db::measurements",
  "group_cols": ["species"],
  "target_cols": ["petal_length"],
  "predictor_cols": ["sepal_length", "sepal_width"],
  "questions": [
    {
      "id": "Q1",
      "text": "Original task question text from task.md",
      "type": "group_compare|correlation|regression|descriptive|chi_square",
      "group_col": "species",
      "target_col": "petal_length",
      "predictor_cols": ["sepal_length", "sepal_width"],
      "x_col": "sepal_length",
      "y_col": "petal_length"
    }
  ]
}
```

## Question Type Routing & Edge Rules
- `group_compare`: Requires `group_col` + `target_col`. Runs normality (`Shapiro-Wilk` or `Jarque-Bera`), Brown-Forsythe equal-variance check, auto-routes between Welch/ANOVA vs Mann-Whitney/Kruskal-Wallis, attaches effect sizes (`eta^2`, `Hedges' g`) + Holm/BH-FDR post-hoc + 95% CIs.
- `regression`: Requires `target_col` + `predictor_cols` (`>= 2`, up to 20 predictors). Fits multiple OLS (`R^2`, `adj_r2`, RMSE, coefficients, `SE`, `t`, `p`, `95% CI`), catching collinear/singular matrices safely.
- `correlation`: Requires `y_col` (or `target_col`) + `predictor_cols` (or `x_col`). Computes Pearson `r` + Fisher 95% CI, Spearman `rho`, and simple OLS for up to 20 predictors.
- `chi_square`: Requires `x_col` + `y_col` (two categorical variables). Computes contingency table, `chi2`, `df`, `p`, `Cramér's V`, and `min_expected_cell`.
- `descriptive`: Requires `target_col`. Summarizes `n`, mean, SD, median, IQR, 95% CI, and IQR outliers.
- **Missing Column Safety**: If any question references a column absent from the primary source, Stage 3 marks that question `status: "skipped_missing_column"` with an explicit reason instead of crashing.
