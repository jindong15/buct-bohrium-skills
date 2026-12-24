# data-cleaning-qc-pipeline (v3)

Fast-start, deterministic, zero-dependency scientific data cleaning and QC pipeline (`challenge-a0e888fa`) supporting `.csv`, `.tsv`, and coordinate-accurate sparse `.xlsx` tables with automatic dictionary rule seeding, exact `Decimal` SI conversions (including negative-exponent notation), per-metric grouped outlier diagnostics, and 100% finite-JSON numeric reconciliation.

## Key Capabilities
- **Smart Inspection & Dictionary Auto-Seeding**: Scores `utf-8-sig`/`utf-8`/`utf-16`/`cp1252` vs `gb18030`, separates `data_tables` from `reference_tables`, auto-parses dictionary rules and header units (`strength (MPa)`), and embeds previews directly in `cleaning_digest.md`.
- **Safe Inline & SI Negative-Exponent Conversions**: Converts wide-table inline units (`25300 kPa -> 25.3 MPa`, `500 ug·L⁻¹ -> 0.5 mg/L`) without silent scaling bugs, protects single-letter units (`100L`, `25C`, `50W`) from footnote stripping, and refuses cross-dimension guesses (`mmol/L -> mg/L`) without molar mass.
- **Per-Metric Outliers & Zero Silent Imputation**: Partitions long-format rows by `metric_column` for Tukey IQR + MAD Z-score advisory review; preserves `mean ± SD`, true `0`, missing, `<LOD`, and sentinel codes cleanly.
- **Structured Audit Trail**: Emits `cleaned_data.csv`, `applied_rules.json`, `cleaning_log.json` (with `downstream_readiness`), `unit_conversion_map.json`, 8-table `data_quality_report.md`, `reproduce.sh`, and strictly finite `result.json` (plus `--sync-result`).

## Quick Self-Test
```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py
```
