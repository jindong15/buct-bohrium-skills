---
name: data-stats-inference-audit
description: Auditable statistical analysis, assumption-checked hypothesis testing, Welch/Classical ANOVA (eta^2, omega^2), Kruskal-Wallis, working --target-cols multi-feature screening (sorted by eta^2), multivariable OLS with residual normality/Breusch-Pagan/Cook's D/HC3 robust SEs/VIF, paired t/Wilcoxon, chi-square/Fisher exact contingency, generalized alpha exact t-CIs, Holm/BH-FDR multiplicity adjustment, duplicate & outlier sensitivity tables, SQL audit log, and finite-JSON reconciliation for SQLite (.db/.sqlite/.sqlite3) and CSV/TSV/XLSX datasets (challenge-c0e1e220, v3).
---

# Statistical Analysis & Scientific Interpretation (`data-stats-inference-audit` — v3)

Performs reproducible, assumption-verified statistical inference on SQLite databases (`.db`/`.sqlite`/`.sqlite3`) and CSV/TSV/XLSX snapshots, excluding ID columns automatically, carrying header/dictionary units into reports, verifying OLS residual assumptions with HC3 robust standard errors, logging read-only SQL queries, and reconciling report metrics within `1e-4`.

## Hard Guardrails
1. **Inspect Real Sources First (Data vs. Reference & IDs)**: Separate `data` tables from `reference`/`dictionary` tables, exclude ID columns (`id`, `row_id`, sequential integer IDs), recognize integer-coded class columns (`target`, `y`, `origin`, `variety`, etc.), extract units (`strength (MPa)` & dictionary tables), and verify SQLite-vs-CSV snapshot parity.
2. **Never Silently Drop Duplicates or Outliers**: When exact duplicates or IQR outliers exist, report counts explicitly and run **side-by-side sensitivity analyses** (`Full Sample` vs `Deduplicated` vs `Outlier-Trimmed`).
3. **Verify Assumptions & Match Test to Design**:
   - 2 independent groups -> Welch's t-test vs Mann-Whitney U (`Hedges' g`, `Cliff's delta`).
   - `>=3` independent groups -> Classical ANOVA (`eta^2`, `omega^2`), Welch's One-Way ANOVA, Kruskal-Wallis (`epsilon^2`) + Holm-Bonferroni & BH-FDR post-hoc + **sorted multi-feature screening** (wired to `--target-cols`).
   - Continuous multivariable -> Pearson `r`, Spearman `rho` (with Holm/BH-FDR) + **Multivariable OLS (`R^2`, `adj_R^2`, `RMSE`, `F`, `beta`, `std_beta`, `SE`, `SE_HC3`, `t`, `p_BH`, `p_HC3`, exact `t`-CI, `VIF`, residual normality, Breusch-Pagan heteroscedasticity, Cook's D & leverage diagnostics)**.
   - Paired -> Paired t-test (`Cohen's dz`) vs Wilcoxon signed-rank (`r_rb`).
   - Contingency -> Chi-square (`Cramér's V`) + `2×2` Fisher's exact test & Odds Ratio CI.
4. **Never Report Bare p-Values**: Every test carries statistic, df, exact p-value, effect size, and finite `(1-alpha)*100%` CI (exact Student-`t` via generalized `_t_ppf` + deterministic `seed=42` bootstrap).
5. **Interpret Honestly & Handle Empty/Corrupt Sources**: Distinguish statistical vs practical significance, emit honest `status: "partial"` deliverables on empty/corrupted sources, enforce `allow_nan=False`, and disclose missing `scipy` approximations.

## Mandatory 3-Step Execution Workflow

### Step 1 — Inspect Case, SQLite Tables, IDs, Units & Dictionary Previews
```bash
python3 /skills/weekly-skill/scripts/inspect_stats_case.py \
  --input-dir /input \
  --out-dir /app/work/stats
```
Read `/app/work/stats/stats_digest.md` (includes embedded dictionary previews) and `references/statistical-decision-rules.md`.

### Step 2 — Run Assumption-Checked Statistical Analysis & Diagnostics
```bash
python3 /skills/weekly-skill/scripts/run_statistical_analysis.py \
  --profile /app/work/stats/stats_profile.json \
  --out-dir /app/output \
  --seed 42
```
Optional flags: `--table <name>`, `--group-col <col>`, `--target-col <col>`, `--target-cols <ALL|c1,c2>`, `--corr-cols <x1,x2>`, `--paired-cols <pre,post>`, `--contingency-cols <c1,c2>`, `--alpha 0.05`, `--sync-result <patch.json>`.
Emits `statistical_results.json`, `statistical_report.md` (Per-Group Normality table, OLS residual diagnostics & HC3 SEs, Sensitivity Table, Chart Recommendations), `reproduce.sh`, `sql_audit_log.sql` (when SQLite used), and strictly finite `result.json`.

### Step 3 — Independent Statistical Rigor, Integrity & Contract Validation
```bash
python3 /skills/weekly-skill/scripts/validate_stats_result.py \
  --profile /app/work/stats/stats_profile.json \
  --stats-json /app/output/statistical_results.json \
  --report /app/output/statistical_report.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-audit /app/work/stats/stats_audit.json
```
Exit code `0` verifies raw SHA-256 unchanged, `reproduce.sh`/`sql_audit_log.sql`, zero `NaN`/`Infinity`, assumptions, OLS residual diagnostics + `se_hc3`, effect sizes, finite CIs, Holm/BH-FDR, duplicate sensitivity table, report numeric reconciliation `<= 1e-4`, practical-vs-statistical interpretation, and Harbor `output_contract` compliance.

## Resources
- Statistical decision matrix: `references/statistical-decision-rules.md`
- Scripts: `scripts/inspect_stats_case.py`, `scripts/run_statistical_analysis.py`, `scripts/validate_stats_result.py`
- Comprehensive self-test: `examples/self_test.py`
