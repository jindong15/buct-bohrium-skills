# data-stats-inference-audit (v3)

Auditable, assumption-checked statistical analysis and scientific interpretation Skill (`challenge-c0e1e220`) supporting SQLite (`.db`/`.sqlite`/`.sqlite3` with `sql_audit_log.sql`), CSV/TSV, and sparse `.xlsx` datasets.

## Key Capabilities
- **Role/ID Separation, Units & Parity**: Separates `data` vs `reference` tables, excludes ID columns, detects integer-coded classes (`y`, `target`, `origin`, `variety`), extracts header/dictionary units, and checks SQLite-vs-CSV snapshot parity.
- **Exact Hypothesis Routing & `--target-cols` Screening**: Generalized `_t_ppf(prob, df)` honoring `--alpha`, Welch t / Mann-Whitney U, Classical & Welch One-Way ANOVA (`eta^2`, `omega^2`), Kruskal-Wallis (`eps^2`), Per-Group Normality table, sorted multi-feature screening, Paired t/Wilcoxon, and Chi-square / `2×2` Fisher + OR CI.
- **Multivariable OLS + Residual Diagnostics + HC3**: `R^2`, `adj_R^2`, `RMSE`, model `F`, `std_beta`, `VIF`, `p_BH`, residual normality, Breusch-Pagan heteroscedasticity LM test, leverage / Cook's D, and HC3 heteroscedasticity-robust SEs (`se_hc3`, `p_hc3`).
- **3-Way Sensitivity & Audit Gate**: Full vs Deduplicated vs Outlier-Trimmed side-by-side table, `reproduce.sh`, `sql_audit_log.sql`, empty/corrupt `status: "partial"`, `--sync-result`, strict `allow_nan=False`, and `validate_stats_result.py` reconciliation (`<= 1e-4`).

## Quick Self-Test
```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py
```
