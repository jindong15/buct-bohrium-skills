# Multistep Scientific Analysis Pipeline Specification (v2)

## Stage Dependency, Stopping & Fault-Isolation Contract
| Stage | Checkpoint File | Inputs Consumed | Deliverables Emitted | Resume / Stop Flags |
|---|---|---|---|---|
| 1 | `stage1_ingest.json` | `/input/*` (read-only) | Multi-source SHA-256 inventory, dictionary separation, unit extraction, cross-source reconciliation, `auto_analysis_plan.json`, `stage1_digest.md` | `--resume-from 1` / `--stop-after 1` |
| 2 | `stage2_clean.json` | `stage1_ingest.json` + `staged_rows.json` | `/app/output/cleaned_dataset.csv`, `/app/output/cleaned_dataset_dedup.csv`, missing/sentinel/LOD/`OUTLIER_IQR` tags | `--resume-from 2` / `--stop-after 2` |
| 3 | `stage3_stats.json` | `stage2_clean.json` + `cleaned_dataset.csv` + `analysis_plan.json` | Descriptives, Shapiro/JB + Brown-Forsythe checks, group comparisons + Holm/BH-FDR, <=20-col correlations, multiple OLS, chi-square, Q&A answers, duplicate sensitivity table | `--resume-from 3` / `--stop-after 3` |
| 4 | `stage4_viz.json` | `stage2_clean.json` + `stage3_stats.json` | Up to 4 `figure_q*.svg/png` + `figure_main.svg/png` (`>= 300 DPI`), `figure_captions.md` | `--resume-from 4` / `--stop-after 4` |
| 5 | `stage5_report_audit.json` | `stage1..4` JSONs | 8-section `analysis_report.md`, `backfill_manifest.json`, `reproduce.sh`, semantic `result.json` | `--resume-from 5` |

## Cross-Artifact Reconciliation & Fault Rules
1. `stage2_clean.json["rows_cleaned"] == len(cleaned_dataset.csv data rows)`.
2. Every item in `backfill_manifest.json` MUST reconcile against its source `stage*.json` path within `1e-4` and match its literal `rendered` string in `analysis_report.md`.
3. Every `status == "ok"` `group_compare` question MUST carry `effect_size` and `ci95`, and its figure `group_means` in `stage4_viz.json` MUST match `stage3_stats.json` within `1e-4`.
4. All raw input SHA-256 digests recorded in `stage1_ingest.json` MUST still match at Stage 5 audit time.
5. Any stage failure records `status: "failed"` + typed `error_type` in `stageN_*.json` and still triggers Stage 5 to emit an honest `status: "partial"` `result.json` + report; `audit_pipeline.py` flags any `failed` stage as `passed: false`.
