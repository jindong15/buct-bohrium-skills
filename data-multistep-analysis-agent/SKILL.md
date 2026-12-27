---
name: data-multistep-analysis-agent
description: Fast checkpointed 5-stage scientific data analysis agent Skill (v5: Ingest -> Clean -> Stats -> 2-Panel Viz -> Report Backfill & Audit) supporting SQLite (.db/.sqlite/.sqlite3), CSV/TSV, and XLSX. Guarantees raw-input immutability, dictionary/ID filtering, integer-coded class detection, sql_audit_log.sql, cleaned_dataset + cleaned_dataset_dedup, exact Student-t / Welch ANOVA / multi-feature screening / multivariable OLS+VIF+HC3+BP+Cook's D, 3-track sensitivity (Full/Dedup/Outlier-Trimmed), Okabe-Ito 2-panel SVG + 300 DPI PNG, list-path backfill manifest (safe for dotted column names), merge-safe finite result.json, and non-brittle integrity auditing.
---

# Multistep Scientific Data Analysis Agent (`data-multistep-analysis-agent` — v5)

Turnkey, fully auditable 5-stage scientific data analysis pipeline: get a complete, publication-grade baseline across all 5 stages in ONE command, inspect the outputs and append any case-specific extra SQL/question insights freely, and verify zero-drift integrity in one non-brittle audit command.

## 5-Stage Checkpointed Architecture (`/app/work/pipeline/`)
1. **Stage 1 — Ingest & Schema Alignment (`stage1_ingest.json` + `/app/output/sql_audit_log.sql`)**: Supports SQLite, CSV/TSV, and pure-stdlib `.xlsx`; separates `data_dictionary`/`metadata` tables from primary data tables; excludes ID columns (`id`, `row_id`, `1..N`); detects integer-coded class columns (`target`, `class`, `y`, `cultivar`, `origin`, `variety`, `species`); verifies SQLite-vs-CSV `snapshot_parity`; records raw SHA-256 digests.
2. **Stage 2 — Audited Cleaning & QC (`stage2_clean.json` + `cleaned_dataset.csv` + `cleaned_dataset_dedup.csv` + `cleaning_rules.json`)**: Zero silent imputation; separates true `0`, missing, sentinels (`-999`/`-9999`), `<LOD`/`ND`/`BDL`, exact duplicates, and IQR/MAD outliers.
3. **Stage 3 — Assumption-Checked Statistical Analysis (`stage3_stats.json`)**: Exact Student-`t` 95% CIs; for grouped designs (`>=2` groups), Welch & Classical ANOVA (`eta^2`, `omega^2`), Kruskal-Wallis (`epsilon^2`), Holm/BH-FDR post-hoc, and multi-feature screening (top 15 sorted by `eta^2`); for continuous multivariable designs, Pearson `r` (Fisher-z CI), Spearman `rho` (BH-FDR), and **multivariable OLS** (`R^2`, `adj_R^2`, `RMSE`, `F`, `beta`, `std_beta`, `SE`, `SE_HC3`, `t`, `p_BH`, `p_HC3`, `VIF`, residual normality, Breusch-Pagan, Cook's D); plus **3-track sensitivity** (`Full` / `Deduplicated` / `Outlier-Trimmed`).
4. **Stage 4 — Publication 2-Panel Visualization (`stage4_viz.json` + `figure_main.svg` + `figure_main.png` + `reproduce.sh`)**: Okabe-Ito colorblind-safe vector SVG + `>= 300 DPI` PNG (+ PDF if `matplotlib` installed). Continuous multivariable: Panel `a` Observed vs Predicted (`y=x`) + Panel `b` correlation forest. Grouped: Panel `a` box+jitter+95% CI + Panel `b` top-2 discriminating features scatter.
5. **Stage 5 — Report Backfill & Merge-Safe Packaging (`stage5_report_audit.json` + `backfill_manifest.json` + `analysis_report.md` + `result.json`)**: Complete Markdown tables, list-path backfill manifest (safe for dotted column names like `sepal.length`), strict finite JSON (`allow_nan=False`), and merge-safe `result.json` that never overwrites custom keys.

## Mandatory 3-Step Execution Workflow

```bash
SKILL_DIR="/skills/weekly-skill"

# Step 1 — Run complete 5-stage checkpointed pipeline (or --resume-from 2..5)
python3 "$SKILL_DIR/scripts/run_multistep_pipeline.py" \
  --input-dir /input \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --seed 42
# Optional targeting flags: --table <tbl> --group-col <col> --target-col <col> --dpi 300
```

**Step 2 — Inspect `/app/output/analysis_report.md` & `/app/output/figure_main.png`**:
- Review tables, sensitivity stability, and plot legibility.
- Answer any extra case-specific questions from `/input/task.md` by appending prose directly to `/app/output/analysis_report.md` or custom keys to `/app/output/result.json` (audit is non-brittle and merge-safe).

```bash
# Step 3 — Cross-stage integrity, raw SHA-256, finite-JSON & list-path backfill audit
python3 "$SKILL_DIR/scripts/audit_pipeline.py" \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --case /input/case.json \
  --out-audit /app/work/pipeline/final_audit.json
```
Confirm `"passed": true` and `"error_count": 0`.

## Resources
- Stage schemas & rollback contract: `references/multistep-pipeline-spec.md`
- Scripts: `scripts/run_multistep_pipeline.py`, `scripts/audit_pipeline.py`
- End-to-end self-test (Concrete-like OLS+HC3 + Wine-like int-class + `--resume-from 3` + drift guard): `examples/self_test.py`
