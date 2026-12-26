# Scientific Analysis Playbook (`data-multistep-analysis-agent` v4)

## 1. Matching Method to Data Structure & Question
- **2 independent groups**: Welch's `t`-test (`Hedges' g`, exact `t`-CI) alongside Mann-Whitney U when skewed.
- **3+ independent groups** (e.g., Iris species, Wine cultivar/origin): Classical ANOVA (`eta^2`, `omega^2`) + Welch One-Way ANOVA + Kruskal-Wallis (`epsilon^2`) + pairwise Welch post-hoc with **Holm-Bonferroni & BH-FDR** multiplicity adjustments.
- **Continuous multivariable regression** (e.g., Concrete strength): Full multivariable OLS (`R^2`, `adj_R^2`, `RMSE`, `F`, `beta`, `std_beta`, `SE`, `SE_HC3`, `p`, `p_BH`, `p_HC3`, exact `t`-CI, `VIF`, Breusch-Pagan heteroscedasticity LM test, Cook's D).
- **2x2 Contingency**: Chi-square + Fisher's exact test & Odds Ratio 95% CI.
- **Never report bare `p`-values**: Always pair statistic, `df`, `p`, effect size, and finite 95% CI.

## 2. Three-Way Sensitivity Analysis (Mandatory when duplicates or outliers exist)
Always run `three_way_sensitivity(flagged_rows, dedup_rows, trimmed_rows, fn)` comparing:
1. **Full Sample** (all valid records, sentinels flagged empty, zero silent imputation),
2. **Deduplicated** (exact duplicates removed, keep-first logged),
3. **Outlier-Trimmed** (deduplicated minus Tukey `1.5*IQR` flagged rows).
Explicitly state whether primary conclusions hold, shift magnitude, or flip significance across the three tracks.

## 3. Complementary Publication Figures (Never Duplicate!)
- **Regression case**: (a) Observed vs. Predicted + residual panel, (b) Standardized coefficient forest plot with 95% CI and VIF annotations, (c) Top predictor partial/scatter relationship with unit labels.
- **Group comparison case**: (a) Grouped jitter + mean/95% CI dotplot with BH-FDR significance brackets, (b) Feature effect-size (`eta^2` / `omega^2`) horizontal ranking bar chart.
- Always use `OKABE_ITO` colors + distinct markers (`MARKERS`) for colorblind/grayscale safety and export BOTH 300 DPI PNG and editable SVG via `save_pub_figure()`.

## 4. Using `sci_toolkit.py` in `/app/output/reproduce_analysis.py`
```python
import sys
from pathlib import Path
sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_toolkit as stk

with stk.SQLAuditConnection("/input/data.db", "/app/output/sql_audit_log.sql") as db:
    rows = db.query_dicts("SELECT * FROM main_table")

cleaned = stk.CleaningLedger(rows).process(numeric_cols=["x1", "x2", "y"])
stk.CleaningLedger.save_csv("/app/output/cleaned_data.csv", cleaned["dedup_rows"], cleaned["dedup_rows"][0].keys())
ols = stk.ols_regression(cleaned["dedup_rows"], "y", ["x1", "x2"])
reg = stk.BackfillRegistry()
reg.register("OLS R2", ols["r2"], ["r2"], source_file="stats_summary.json")
stk.write_strict_json("/app/output/stats_summary.json", ols)
reg.save("/app/output/backfill_manifest.json")
```
