# data-multistep-analysis-agent

Checkpointed 5-stage scientific data analysis agent Skill (`Ingest -> Clean -> Stats -> Visualize -> Report Backfill`) supporting actual SQLite databases (`.db`/`.sqlite`/`.sqlite3`) and CSV/TSV files (`agent-6aefb2fd`).

## Key Capabilities
- **5 Persistent Stage Checkpoints + `--resume-from` Recovery**: Saves `stage1_ingest.json` through `stage5_report_audit.json` under `/app/work/pipeline/` for fault isolation and deterministic reruns.
- **Native SQLite + Dirty CSV Ingestion & Audited Cleaning**: Read-only raw input SHA-256 verification, sentinel/LOD separation without silent imputation, and transparent exact-duplicate logging.
- **Assumption-Checked Stats + Duplicate Sensitivity**: Normality & Levene/Brown-Forsythe checks, parametric & non-parametric tests, Holm-Bonferroni / BH-FDR post-hoc adjustments, effect sizes, deterministic `seed=42` 95% CIs, and full-vs-deduplicated comparison.
- **Stage-Linked Colorblind-Safe Publication Plots**: Exports editable vector SVG + `300 DPI` PNG (`matplotlib` or pure-stdlib fallback) with chart-selection rationale.
- **Zero-Drift Automated Report Backfill & Audit**: Populates `analysis_report.md` and `result.json` programmatically from stage JSONs and audits numeric consistency within `1e-4`.

## Quick Self-Test
```bash
python3 examples/self_test.py
```
