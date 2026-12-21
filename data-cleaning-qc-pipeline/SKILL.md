---
name: data-cleaning-qc-pipeline
description: Deterministic, auditable scientific data cleaning and QC pipeline (v2) for published aggregate tables (.csv/.tsv/.xlsx) with injected encoding/BOM/mojibake/preamble/delimiter/unit/duplicate/sentinel faults, explicit data dictionaries, wide or long-format per-metric rules, and cleaning workorders. Uses exact Decimal SI dimensional conversions, ISO-8601 date normalization, mean±SD preservation, advisory IQR/MAD outlier flags, zero silent imputation, reversibility checks, and 100% numeric reconciliation.
---

# Scientific Data Cleaning & QC Pipeline (`data-cleaning-qc-pipeline` — v2)

Executes transparent, reversible, workorder-driven data cleaning on scientific tables (`.csv`, `.tsv`, `.xlsx`) while preserving raw inputs read-only and proving 100% numeric reconciliation across the cleaned table, logs, unit map, report, and `result.json`.

## Hard Guardrails (Never Violate)
1. **Read Actual Runtime Files First**: Run `inspect_cleaning_case.py` to separate `data_tables` from `reference_tables` (dictionaries/rules), detect encoding (`utf-8-sig`/`utf-8`/`utf-16`/`cp1252` vs `gb18030`), preamble/comment rows, and required outputs. Never assume `quality-gold.md` exists.
2. **Never Mutate Raw Inputs**: SHA-256 digests are captured pre-run and verified post-run. Write intermediates to `/app/work/clean/` and deliverables to `/app/output/`.
3. **Zero Silent Imputation & Zero Inferred Population Stats**:
   - Distinguish true `0`, missing (blank/`NA`/`null`), below-LOD (`<LOD`/`ND`/`BDL`), sentinel missing (`-999`/`-9999`), non-numeric invalid, out-of-range QC violations, and preserved `mean ± SD` aggregate expressions.
   - Never impute missing/invalid values or infer unstated SD/SE/n/p-values.
4. **Exact `Decimal` Reversible Unit Conversions**: Convert wide-format or long-format (`metric_column` + `per_metric_rules`) units using exact `Decimal` SI dimensional math; refuse cross-dimension guesses (`mg/L <-> mmol/L`) without an explicit molar mass/factor (`AMBIGUOUS_UNIT_NO_MOLAR_MASS` -> `needs_human_confirmation`).
5. **Advisory Outlier Diagnostics**: Flag extreme/mild Tukey IQR and Modified Z-score (`MAD |Z| > 3.5`) observations as `STAT_OUTLIER_REVIEW` without deleting or modifying valid data.
6. **100% Independent Audit Reconciliation**: Verify raw SHA-256, zero residual BOM/mojibake, zero remaining duplicates, unit-map mathematical reversibility (`<= 1e-6`), exact missing counts, zero silent imputation, and semantic `output_contract` compliance.

## Mandatory 3-Step Execution Workflow

### Step 1 — Inspect Case, Encoding, Tables, Dictionary & Workorder
```bash
python3 /skills/weekly-skill/scripts/inspect_cleaning_case.py \
  --input-dir /input \
  --out-dir /app/work/clean
```
Read `/app/work/clean/cleaning_digest.md` and `references/cleaning-workorder-rules.md`.

### Step 2 — Configure `workorder_rules.json` (Optional) & Run Pipeline
Example `/app/work/clean/workorder_rules.json` (supports BOTH wide-format and long-format tables):
```json
{
  "input_file": "raw_table.csv",
  "primary_keys": ["sample_id"],
  "numeric_columns": ["conc", "ph"],
  "date_columns": ["sample_date"],
  "unit_column": "unit",
  "value_column": "conc",
  "target_unit": "mg/L",
  "metric_column": null,
  "per_metric_rules": {
    "temp": {"target_unit": "degC", "min": -50, "max": 200}
  },
  "qc_bounds": {"ph": {"min": 0, "max": 14}},
  "keep_policy": "most_complete",
  "out_of_range_policy": "flag_and_null",
  "output_csv_name": "cleaned_data.csv",
  "include_qc_flag_column": true
}
```
(For multi-table concatenation with `_source_file` provenance, pass `"input_files": ["part1.csv", "part2.xlsx"]`.)
```bash
python3 /skills/weekly-skill/scripts/run_cleaning_pipeline.py \
  --profile /app/work/clean/cleaning_profile.json \
  --rules /app/work/clean/workorder_rules.json \
  --out-dir /app/output
```
(Optional flags: `--input-file <name>`, `--out-csv <name>`.)
Emits `cleaned_data.csv` (or custom name; plus `cleaned_data_qc.csv` sidecar if `include_qc_flag_column: false`), `cleaning_log.json`, `unit_conversion_map.json`, `data_quality_report.md`, and `result.json`.

### Step 3 — Independent Mathematical Reconciliation & Audit
```bash
python3 /skills/weekly-skill/scripts/audit_cleaning_output.py \
  --profile /app/work/clean/cleaning_profile.json \
  --cleaned /app/output/cleaned_data.csv \
  --log /app/output/cleaning_log.json \
  --report /app/output/data_quality_report.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --unit-map /app/output/unit_conversion_map.json \
  --out-audit /app/work/clean/audit_report.json
```
Confirm exit code `0` and `"passed": true` with `"error_count": 0`.

## Resources
- Rules & SI conversion registry: `references/cleaning-workorder-rules.md`
- Scripts: `scripts/inspect_cleaning_case.py`, `scripts/run_cleaning_pipeline.py`, `scripts/audit_cleaning_output.py`
- End-to-end self-test: `examples/self_test.py`
