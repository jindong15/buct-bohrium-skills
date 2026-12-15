---
name: data-multistep-analysis-agent
description: Checkpointed 5-stage scientific data analysis agent Skill (Ingest -> Clean -> Stats -> Visualize -> Report Backfill & Audit) supporting actual SQLite databases (.db/.sqlite/.sqlite3) and CSV/TSV files. Guarantees raw-input immutability, stage-level resume/rollback checkpoints, assumption-checked inference with exact-duplicate sensitivity, colorblind-safe SVG + 300 DPI PNG plots, and zero-drift programmatic report number backfill.
---

# Multistep Scientific Data Analysis Agent (`data-multistep-analysis-agent`)

Orchestrate an end-to-end, fully auditable 5-stage scientific data analysis pipeline from raw SQLite databases or tabular files to a verified report where every single number in prose, tables, figures, and `result.json` is backfilled from the exact same upstream stage artifacts.

## 5-Stage Checkpointed Architecture (`/app/work/pipeline/`)
1. **Stage 1 — Ingest & Schema Alignment (`stage1_ingest.json`)**: Read `/input/case.json`, `/input/task.md`, SQLite databases (`sqlite_master`, `PRAGMA table_info`) and/or CSV/TSV tables; record raw SHA-256 checksums, column roles, NULL counts, exact duplicate counts, and Harbor `output_contract` keys. Raw inputs remain strictly read-only.
2. **Stage 2 — Audited Cleaning & QC (`stage2_clean.json` + `/app/output/cleaned_dataset.csv`)**: Normalize BOM/encoding/whitespace, separate missing/sentinel/`<LOD`/true-zero values without silent imputation, log exact duplicates (preserving a transparent sensitivity view rather than silently dropping records), and record exact row transitions (`rows_raw -> rows_cleaned`).
3. **Stage 3 — Assumption-Checked Statistical Analysis (`stage3_stats.json`)**: Compute descriptive stats (`n`, `mean ± SD`, `median [IQR]`, 95% CI, IQR outliers), normality & variance-homogeneity checks, parametric + non-parametric group tests (Welch t / Mann-Whitney U; ANOVA / Kruskal-Wallis + Holm-Bonferroni & BH-FDR post-hoc), Pearson/Spearman/OLS correlations, effect sizes, deterministic `seed=42` bootstrap 95% CIs, and exact-duplicate sensitivity comparison.
4. **Stage 4 — Stage-Linked Publication Visualization (`stage4_viz.json` + `/app/output/figure_main.svg` + `/app/output/figure_main.png`)**: Generate data-driven Okabe-Ito colorblind-safe vector SVG + `>= 300 DPI` PNG figures driven strictly by Stage 2/3 outputs, with chart-selection rationale, rejected alternatives, `n=` labels, and error-bar definitions.
5. **Stage 5 — Programmatic Report Backfill & Provenance Packaging (`stage5_report_audit.json` + `/app/output/analysis_report.md` + `/app/output/result.json`)**: Backfill every quantitative figure into `analysis_report.md` directly from `stage1..4` JSON artifacts (zero manual copy-paste drift), annotate statistical vs practical significance, uncertainties, and human-confirmation items, and populate all Harbor `output_contract` fields.

## Mandatory 2-Step Execution & Independent Audit

### Step 1: Run (or Resume) the 5-Stage Pipeline
```bash
python3 /skills/weekly-skill/scripts/run_multistep_pipeline.py \
  --input-dir /input \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --seed 42
```
Supports fault-tolerant stage recovery without redoing completed upstream stages:
```bash
python3 /skills/weekly-skill/scripts/run_multistep_pipeline.py \
  --input-dir /input \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --resume-from 3
```
Optional targeting flags: `--table <sqlite_table>`, `--group-col <col>`, `--target-col <col>`, `--x-col <col>`, `--dpi 300`.

### Step 2: Cross-Stage End-to-End Integrity & Number-Backfill Audit
```bash
python3 /skills/weekly-skill/scripts/audit_pipeline.py \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --case /input/case.json \
  --out-audit /app/work/pipeline/final_audit.json
```
Exit code `0` confirms:
- All 5 checkpoints (`stage1_ingest.json` .. `stage5_report_audit.json`) exist and pass checksum/continuity checks;
- Raw inputs untouched (SHA-256 unchanged);
- Cleaned table, SVG vector figure, 300-DPI PNG figure, Markdown report, and `result.json` exist and are non-empty;
- Every backfilled quantitative metric in `analysis_report.md` and `result.json` reconciles with `stage3_stats.json` within `1e-4`;
- Harbor `case_id`, `status`, `sources`, `uncertainty`, and all `output_contract` fields are present.

## Resources
- Stage schemas & rollback contract: `references/multistep-pipeline-spec.md`
- Scripts: `scripts/run_multistep_pipeline.py`, `scripts/audit_pipeline.py`
- End-to-end self-test (SQLite + dirty CSV + `--resume-from` + number-drift negative test): `examples/self_test.py`
