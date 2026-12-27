# Multistep Scientific Analysis Pipeline Specification

## Stage Dependency & Rollback Contract
| Stage | Checkpoint File | Inputs Consumed | Deliverables Emitted | Safe Resume Flag |
|---|---|---|---|---|
| 1 | `stage1_ingest.json` | `/input/*` (read-only) | Raw SHA-256 inventory, SQLite/CSV schema, column roles, exact dup count | `--resume-from 1` |
| 2 | `stage2_clean.json` | `stage1_ingest.json` + raw source | `/app/output/cleaned_dataset.csv`, missing/sentinel/LOD audit log (zero silent imputation) | `--resume-from 2` |
| 3 | `stage3_stats.json` | `stage2_clean.json` + `cleaned_dataset.csv` | Descriptives, assumption checks, tests, effect sizes, 95% CIs, post-hoc adjusted p-values, duplicate sensitivity | `--resume-from 3` |
| 4 | `stage4_viz.json` | `stage2_clean.json` + `stage3_stats.json` | `/app/output/figure_main.svg`, `/app/output/figure_main.png` (`>= 300 DPI`), chart rationale | `--resume-from 4` |
| 5 | `stage5_report_audit.json` | `stage1..4` JSONs | `/app/output/analysis_report.md`, `/app/output/result.json` (backfilled metrics + Harbor contract) | `--resume-from 5` |

## Cross-Artifact Reconciliation Rules
1. `stage2_clean.json["rows_cleaned"] == len(cleaned_dataset.csv data rows)`.
2. Every backfilled metric token in `analysis_report.md` (marked with exact numeric summary table & key-metrics block) MUST agree with `stage3_stats.json` within `1e-4`.
3. Every plotted aggregate in `stage4_viz.json` MUST match `stage3_stats.json` within `1e-4`.
4. All raw input SHA-256 digests recorded in `stage1_ingest.json` MUST still match at Stage 5 audit time.
