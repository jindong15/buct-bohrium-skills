# Multistep Scientific Analysis Pipeline Specification (v3)

## Stage Dependency, Stopping & Fault-Isolation Contract
| Stage | Checkpoint File | Inputs Consumed | Deliverables Emitted | Resume / Stop Flags |
|---|---|---|---|---|
| 1 | `stage1_ingest.json` | `/input/*` (read-only) | Multi-source SHA-256 inventory (SQLite/CSV/TSV/XLSX), ID & dictionary separation, unit extraction, SQL query log, cross-source reconciliation (`>=75%` overlap + categorical parity), `auto_analysis_plan.json`, `stage1_digest.md` | `--resume-from 1` / `--stop-after 1` |
| 2 | `stage2_clean.json` | `stage1_ingest.json` + `staged_rows.json` | `cleaning_rules.json`, `cleaned_dataset.csv`, `cleaned_dataset_dedup.csv`, `cleaned_dataset_no_outliers.csv`, missing/sentinel/LOD/`OUTLIER_IQR`/`OUTLIER_MAD` tags | `--resume-from 2` (auto-switches source if `--plan` changed `source`) / `--stop-after 2` |
| 3 | `stage3_stats.json` | `stage2_clean.json` + `cleaned_dataset.csv` + `analysis_plan.json` | Descriptives (exact `t`-CI), Shapiro/JB + Brown-Forsythe routing, `oneway_anova`/`welch_anova`/`kruskal_wallis` + `omega^2`, feature screening (BH-FDR), `<=20` correlations, multi-OLS (`F`/`std_beta`/`VIF`/`p_BH`), chi-square + `2×2` Fisher/OR, 3-way sensitivity | `--resume-from 3` / `--stop-after 3` |
| 4 | `stage4_viz.json` | `stage2_clean.json` + `stage3_stats.json` | Up to 4 `figure_q*.svg/png` + `figure_main.svg/png` (`>= 300 DPI`, 2-panel matplotlib + stdlib fallback), `figure_captions.md` with chart rationale & rejected alternatives | `--resume-from 4` / `--stop-after 4` |
| 5 | `stage5_report_audit.json` | `stage1..4` JSONs | 8-section `analysis_report.md`, list-path `backfill_manifest.json`, `sql_audit_log.sql` (when SQLite used), `reproduce.sh`, strictly finite semantic `result.json` | `--resume-from 5` / `--sync-result <patch.json>` |

## Cross-Artifact Reconciliation & Fault Rules
1. `stage2_clean.json["rows_cleaned"] == len(cleaned_dataset.csv data rows)`.
2. Every entry in `backfill_manifest.json` uses a **list path** (`["question_results", q_idx, ...]`, safe for dotted column names like `sepal.length`), reconciles against its `stage*.json` value within `1e-4`, and matches its rendered string in `analysis_report.md`.
3. Every `status == "ok"` `group_compare` question carries `effect_size` and `ci95`, and plotted `group_means` in `stage4_viz.json` match `stage3_stats.json` within `1e-4`.
4. Every generated figure carries non-empty `chart_rationale` and `rejected_alternatives`, editable `<text>`, and zero embedded raster `<image>`.
5. All raw input SHA-256 digests recorded in `stage1_ingest.json` remain unchanged at Stage 5 audit time.
6. `result.json` is written with `allow_nan=False` and audited for zero literal `NaN`/`Infinity` tokens.
7. Any stage failure records `status: "failed"` + typed `error_type` in `stageN_*.json` and still triggers Stage 5 to emit an honest `status: "partial"` `result.json` + report; `audit_pipeline.py` flags any `failed` stage as `passed: false`.
