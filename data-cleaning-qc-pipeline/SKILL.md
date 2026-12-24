---
name: data-cleaning-qc-pipeline
description: Fast-start, deterministic, auditable scientific data cleaning and QC pipeline (v3) for published aggregate tables (.csv/.tsv/.xlsx) with injected encoding/BOM/mojibake/preamble/delimiter/unit/duplicate/sentinel faults, explicit data dictionaries, wide or long-format per-metric rules, and cleaning workorders. Auto-seeds rules from dictionaries and header units, converts inline & SI negative-exponent units (mg·L⁻¹, kg·m⁻³) via exact Decimal math, protects single-letter units from footnote stripping, groups long-format outlier diagnostics per metric, emits applied_rules.json/reproduce.sh/downstream_readiness, and guarantees 100% finite-JSON numeric reconciliation.
---

# Scientific Data Cleaning & QC Pipeline (`data-cleaning-qc-pipeline` — v3)

Execute transparent, reversible, workorder-driven data cleaning on scientific tables (`.csv`, `.tsv`, `.xlsx`) while preserving raw inputs read-only and proving 100% mathematical reconciliation across `cleaned_data.csv`, `applied_rules.json`, `cleaning_log.json`, `unit_conversion_map.json`, `data_quality_report.md`, `reproduce.sh`, and strictly finite `result.json`.

## Hard Guardrails (Never Violate)
1. **Read Actual Runtime Files First**: `inspect_cleaning_case.py` separates `data_tables` from `reference_tables`, auto-parses dictionary rules into `parsed_dictionary`, extracts column-header units (`strength (MPa)`), and embeds dictionary previews directly in `cleaning_digest.md`. Never assume `quality-gold.md` exists.
2. **Never Mutate Raw Inputs**: SHA-256 digests are captured pre-run and verified post-run. Write intermediates to `/app/work/clean/` and deliverables to `/app/output/`.
3. **Zero Silent Imputation & Zero Inferred Population Stats**: Distinguish true `0`, missing (blank/`NA`/`null`), below-LOD (`<LOD`/`ND`/`BDL`), sentinel missing (`-999`/`-9999`), non-numeric invalid, out-of-range QC violations, and preserved `mean ± SD` expressions. Never impute missing/invalid values or infer unstated SD/SE/n/p-values.
4. **No Silent Inline-Unit Corruption**: Wide-table inline units (`25300 kPa` in `strength (MPa)`, `500 ug·L⁻¹`, `100L`) are converted via exact `Decimal` SI dimensional math against column target units (`per_metric_units` > `per_metric_rules` > header unit > dictionary), or explicitly flagged `INLINE_UNIT_UNCONVERTED` / `AMBIGUOUS_UNIT_NO_MOLAR_MASS` for human confirmation. Single-letter SI units (`L, C, F, K, W, J, A, V, M, g, m, s, h, d, t`) are never stripped as footnotes.
5. **Per-Metric Advisory Outliers**: Long-format outlier diagnostics (Tukey IQR + Modified Z-score `MAD |Z| > 3.5`) partition rows **by `metric_column`** before computing bounds so incompatible scales are never pooled.
6. **100% Independent Audit Reconciliation**: Verify raw SHA-256, `applied_rules.json`/`reproduce.sh`, zero residual BOM/mojibake, zero remaining duplicates, unit-map reversibility (`<= 1e-6`), zero silent imputation, zero `NaN`/`Infinity` JSON tokens, exact counts across CSV/log/report/result.json, and `output_contract` compliance.

## Fast-Start 3-Step Execution Workflow

### Step 1 — Inspect Case, Encoding, Tables, Dictionary & Header Units
```bash
python3 /skills/weekly-skill/scripts/inspect_cleaning_case.py \
  --input-dir /input \
  --out-dir /app/work/clean
```
Read `/app/work/clean/cleaning_digest.md` (reference-table rows and rule-doc excerpts are already embedded).

### Step 2 — Run Pipeline Immediately (Auto-Seeded Rules) & Refine Only If Needed
`run_cleaning_pipeline.py` automatically seeds `qc_bounds`, `per_metric_rules`, `primary_keys`, and header units from `cleaning_profile.json` and merges any explicit `case.json` workorder or JSON rule doc:
```bash
python3 /skills/weekly-skill/scripts/run_cleaning_pipeline.py \
  --profile /app/work/clean/cleaning_profile.json \
  --out-dir /app/output
```
- **Optional overrides**: Pass `--rules /app/work/clean/workorder_rules.json` (wide or long format, or `"input_files": ["part1.csv", "part2.xlsx"]` for multi-table concatenation with `_source_file`), `--input-file <name>`, or `--out-csv <name>`.
- **If any `output_contract` key fell into `result.json["low_confidence_fields"]`**: apply a clean JSON patch with `--sync-result patch.json`.
- Emits: `cleaned_data.csv` (plus sidecar `cleaned_data_qc.csv` if `include_qc_flag_column: false`, and mirrors any custom `/app/output/*.csv` named in `task.md`), `applied_rules.json`, `cleaning_log.json` (incl. `downstream_readiness`), `unit_conversion_map.json`, `data_quality_report.md` (8 structured tables), `reproduce.sh`, and `result.json`.

### Step 3 — Independent Mathematical Reconciliation & Audit Gate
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
Confirm exit code `0`, `"passed": true`, and `"error_count": 0`.

## Resources
- Rules, SI negative-exponent notation & conversion registry: `references/cleaning-workorder-rules.md`
- Scripts: `scripts/inspect_cleaning_case.py`, `scripts/run_cleaning_pipeline.py`, `scripts/audit_cleaning_output.py`
- Comprehensive self-test suite: `examples/self_test.py`
