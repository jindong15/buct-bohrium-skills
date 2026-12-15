---
name: data-stats-inference-audit
description: Auditable statistical analysis, assumption-checked hypothesis testing, effect-size & 95% CI computation, multiple-testing correction, and scientific interpretation for tabular files (CSV/TSV/JSON/XLSX) and actual SQLite databases (.db/.sqlite/.sqlite3). Includes exact-duplicate sensitivity analysis and pure-stdlib + optional scipy.stats execution.
---

# Statistical Analysis & Scientific Interpretation (`data-stats-inference-audit`)

Perform reproducible, assumption-verified statistical inference on real scientific datasets—including SQLite databases (`.db`/`.sqlite`/`.sqlite3`) and delimited/spreadsheet snapshots—delivering descriptive statistics, assumption checks, appropriate parametric/non-parametric tests, effect sizes, 95% confidence intervals, multiple-comparison corrections, duplicate-sensitivity checks, and clear scientific interpretation distinguishing statistical vs practical significance.

## Hard Guardrails
1. **Inspect Real Data Sources First (Including SQLite)**: Always inspect `/input/case.json`, `/input/task.md`, data dictionaries, and actual SQLite tables (`sqlite_master`, `PRAGMA table_info`) or CSV/TSV/JSON/XLSX files before running any test. Never assume dataset schema, units, or row counts from prose labels.
2. **Never Silently Drop Rows or Ignore Exact Duplicates**: Report total rows, missing counts per variable, exact duplicate counts, and outlier counts explicitly. When exact duplicate rows exist (e.g., attributed UCI Concrete 1030, Iris 150 bezdek variant), run **both primary and deduplicated sensitivity analyses** so reviewers can verify impact.
3. **Always Verify Assumptions Before Choosing Parametric vs Non-Parametric Tests**:
   - Check normality per group (Shapiro-Wilk when `scipy.stats` is installed, else skewness/kurtosis Jarque-Bera fallback) and variance homogeneity (Levene / Brown-Forsythe test).
   - Route automatically: 2 groups -> Welch's t-test vs Mann-Whitney U; >=3 groups -> One-way ANOVA vs Kruskal-Wallis H + **Holm-Bonferroni** and **Benjamini-Hochberg FDR** pairwise post-hoc p-values. Never misuse two-sample t-tests on >=3 groups without multiplicity control.
4. **Never Report Bare p-Values**: Every inferential result MUST pair test statistic, degrees of freedom (when applicable), exact p-value, **effect size** (Cohen's d / Hedges' g / Cliff's delta / eta-squared / Spearman rho / R^2), and **95% confidence interval** (analytic + deterministic `seed=42` bootstrap).
5. **Interpret Honestly**: Distinguish **statistical significance** from **practical/scientific significance**, never misstate a 95% CI as an individual observation range, never write `p < 0.05` as "proves causation", and flag small-n (`n < 5`), zero-variance groups, high missingness, or unstated measurement units.

## Mandatory 3-Step Execution Workflow

### Step 1: Inspect Case, Data Dictionary & SQLite/CSV Tables
```bash
python3 /skills/weekly-skill/scripts/inspect_stats_case.py \
  --input-dir /input \
  --out-dir /app/work/stats
```
Generates `/app/work/stats/stats_profile.json` and `/app/work/stats/stats_digest.md` listing every SQLite table, schema, row count, NULL count, exact duplicate count, numeric vs categorical columns, and Harbor `output_contract` fields.

### Step 2: Run Assumption-Checked Statistical Analysis & Sensitivity Check
```bash
python3 /skills/weekly-skill/scripts/run_statistical_analysis.py \
  --profile /app/work/stats/stats_profile.json \
  --out-dir /app/output \
  --seed 42
```
Optional explicit targeting flags: `--table <sqlite_table>`, `--group-col <col>`, `--target-col <col>`, `--corr-cols <c1,c2>`. If omitted, the script automatically infers the primary grouping and outcome variables from the task metadata/schema and analyzes all numeric features.
Emits:
- `/app/output/statistical_results.json` (complete machine-readable tables, assumption tests, primary + sensitivity tests, effect sizes, 95% CIs, post-hoc adjusted p-values, runtime provenance & seed)
- `/app/output/statistical_report.md` (publication-ready scientific interpretation distinguishing statistical vs practical significance, limitations, and exact duplicate sensitivity)
- `/app/output/result.json` (Harbor contract-compliant output with `case_id`, `status`, `sources`, `uncertainty`, `change_records`)

### Step 3: Independent Statistical Rigor & Contract Validation
```bash
python3 /skills/weekly-skill/scripts/validate_stats_result.py \
  --profile /app/work/stats/stats_profile.json \
  --stats-json /app/output/statistical_results.json \
  --report /app/output/statistical_report.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-audit /app/work/stats/stats_audit.json
```
Exit code `0` verifies: assumption checks present, effect sizes & 95% CIs attached to every test, multiplicity adjustment applied whenever >=3 groups are compared, duplicate sensitivity documented when exact duplicates exist, practical vs statistical significance explicitly addressed, and all Harbor `output_contract` fields satisfied.

## Resources
- Statistical decision tree & effect-size formulas: `references/statistical-decision-rules.md`
- Scripts: `scripts/inspect_stats_case.py`, `scripts/run_statistical_analysis.py`, `scripts/validate_stats_result.py`
- End-to-end self-test (SQLite + CSV + negative test): `examples/self_test.py`
