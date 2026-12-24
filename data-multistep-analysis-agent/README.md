# data-multistep-analysis-agent (v3)

Fast-start, plan-driven, fault-isolated 5-stage scientific data analysis agent Skill (`Ingest -> Clean -> Stats -> 2-Panel Viz -> Report Backfill & Audit`) supporting multi-table SQLite databases (with `sql_audit_log.sql`), multi-encoding CSV/TSV files, and pure-stdlib `.xlsx` workbooks (`agent-6aefb2fd`).

## Key Capabilities
- **Fast-Start 1-Command Baseline + Smart Resume**: Generates a complete, audited 5-stage deliverable on the first run; `--resume-from 2 --plan ...` automatically re-runs Stage 1 if the plan switches `source`.
- **Multi-Source Ingest, ID/Dict Separation & Reconciliation**: Reads SQLite, CSV/TSV (`utf-8-sig -> gb18030 -> latin-1`), and sparse `.xlsx`; separates ID columns and dictionary tables; expands integer class detection (`target`/`y`/`origin`/etc.); logs real read-only SQL queries; and reconciles secondary sources (`>= 75%` column overlap, numeric sums + categorical parity).
- **Priority-Ordered Cleaning & 3-Way Snapshots**: Parses footnotes/units safely, tags `OUTLIER_IQR`, `OUTLIER_MAD`, and `EXACT_DUPLICATE_ROW` without silent imputation or deletion, and emits `cleaning_rules.json`, `cleaned_dataset.csv`, `cleaned_dataset_dedup.csv`, and `cleaned_dataset_no_outliers.csv`.
- **Exact `t`-CI Stats, Multi-Feature Screening & Multi-OLS**: Pure-stdlib `_t_ppf_975(df)`, `oneway_anova`/`welch_anova`/`kruskal_wallis` + `omega^2`, Holm/BH-FDR post-hoc, ranked feature screening, `<=20` correlations + Spearman + Fisher CI, multiple OLS (`F`, `std_beta`, `p_BH`, `VIF`), `2×2` Fisher+OR, and Full/Dedup/Outlier-Trimmed 3-way sensitivity.
- **2-Panel Okabe-Ito Figures & List-Path Audit**: Jittered group plots, Observed-vs-Predicted + std-beta forest, scatter + 95% CI band + Pearson `r` forest (plus pure-stdlib SVG + PIL/stdlib PNG fallback), chart rationale, strictly finite JSON (`allow_nan=False`), and list-path `backfill_manifest.json` safe for dotted column names like `sepal.length`.

## Quick Self-Test
```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py
```
