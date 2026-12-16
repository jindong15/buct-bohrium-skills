# data-multistep-analysis-agent (v2)

Plan-driven, fault-isolated 5-stage scientific data analysis agent Skill (`Ingest -> Clean -> Stats -> Multi-Figure Viz -> Report Backfill`) supporting multi-table SQLite databases (`.db`/`.sqlite`/`.sqlite3`) and multi-encoding CSV/TSV files (`agent-6aefb2fd`).

## Key Capabilities
- **Multi-Source Ingest & Cross-Source Reconciliation (`--stop-after 1`)**: Scans all SQLite tables & CSV/TSV snapshots (`utf-8-sig -> gb18030 -> latin-1`), separates dictionary tables, extracts units, and verifies row/sum consistency across matching sources.
- **Explicit Analysis Plan & Fault Isolation (`--plan`, `--resume-from`)**: Answers every `task.md` question (`group_compare`, `correlation`, `regression`, `chi_square`, `descriptive`), safely isolates missing columns (`skipped_missing_column`), empty tables, or corrupted DBs while always emitting `result.json` (`partial` on error).
- **Assumption-Checked Stats, Multi-OLS & Duplicate Sensitivity**: Shapiro/JB normality + Brown-Forsythe equal-variance routing, Welch/ANOVA & MWU/Kruskal-Wallis + Holm/BH-FDR, up to 20 predictors correlations + Spearman + Fisher CIs, multiple OLS (`R^2`, `adj_r2`), Chi-square/Cramér's V, deterministic `seed=42` CIs, and full-vs-dedup sensitivity table.
- **Multi-Figure Colorblind-Safe Export**: Emits up to 4 per-question Okabe-Ito SVG + `300 DPI` PNG plots (`matplotlib` / `PIL` / `stdlib` with full axes & ticks) + `figure_main.svg/png`.
- **8-Section Backfilled Report & Manifest Audit**: Emits `analysis_report.md`, `backfill_manifest.json`, `reproduce.sh`, and semantic `output_contract` mapping audited within `1e-4`.

## Quick Self-Test
```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py
```
