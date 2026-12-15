---
name: data-cleaning-qc-pipeline
description: Deterministic, auditable scientific data cleaning and QC pipeline for published aggregate tables and tabular datasets with injected encoding/delimiter/unit/duplicate/sentinel faults, explicit data dictionaries, per-metric unit/QC rules, and cleaning workorders. Never silently imputes missing/invalid values or infers unstated population statistics; reconciles every quality-report metric 100% against the cleaned output table.
---

# Scientific Data Cleaning & QC Pipeline (`data-cleaning-qc-pipeline`)

Execute transparent, reversible, workorder-driven data cleaning on scientific tables (CSV, TSV, JSON, XLSX) while preserving raw inputs untouched and proving 100% numeric reconciliation between the cleaned dataset and the Data Quality Report.

## Hard Guardrails (Never Violate)
1. **Read Actual Runtime Files First**: Inspect `/input/case.json`, `/input/task.md`, data dictionaries, per-metric unit/QC rule files, and explicit cleaning workorders before modifying any value. Never assume a `quality-gold.md` file exists at runtime.
2. **Never Mutate Raw Inputs**: Compute SHA-256 checksums of all raw input files before cleaning and verify they remain unchanged afterward. Write all intermediate work to `/app/work/clean/` and final deliverables to `/app/output/`.
3. **Zero Silent Imputation & Zero Fabricated Population Statistics**:
   - Distinguish `"missing"` (blank/`NA`/`N/A`/`null`), `"below_lod"` (`<LOD`, `<0.01`, `ND`, `BDL`), `"sentinel_missing"` (`-999`, `-9999`, `9999`), `"invalid_out_of_range"`, and true numeric `0`.
   - **NEVER impute missing or invalid values** (no mean/median/zero fill) unless the case's explicit cleaning workorder explicitly mandates a specific rule. Default behavior is **preserve as empty/NULL + emit explicit QC flag column (`qc_flag` / `qc_notes`)** so downstream analysts see every defect.
   - **NEVER infer population statistics** (e.g., SD, SE, n, p-values) from published aggregate table transcriptions when not present in the source table.
4. **Reversible Unit & Format Conversions**:
   - Handle UTF-8-BOM, GBK/CP1252/Latin-1 encoding faults, mojibake unit strings (`Âµg/mL`, `ug/mL`, `μg/mL`), semicolon/tab/comma delimiters, messy whitespace, scientific notation, and mixed date formats.
   - Record every conversion in `unit_conversion_map.json` and `cleaning_log.json` with `before_value`, `before_unit`, `factor`, `after_value`, and `after_unit` without silently truncating precision.
5. **Exact + Near-Duplicate Detection**:
   - Deduplicate using the explicit primary key(s) from the dictionary/workorder (canonicalized for whitespace, case, and unit notation), logging every dropped duplicate row's `row_index`, `primary_key`, `duplicate_type` (`exact` vs `near_duplicate`), and explicit keep-rule (`first_valid`, `most_complete`, or workorder policy).
6. **100% Quality-Report Reconciliation**:
   - Every count in `data_quality_report.md` and `result.json` (`rows_raw`, `rows_cleaned`, `exact_duplicates_removed`, `near_duplicates_removed`, `missing_by_column`, `below_lod_count`, `invalid_flagged_count`, `unit_conversions_applied`) MUST be computed programmatically from the actual cleaned output table and verified by `scripts/audit_cleaning_output.py`.

## Mandatory 3-Step Execution Workflow

### Step 1: Inspect Input Case, Encoding, Dictionary & Workorder
```bash
python3 /skills/weekly-skill/scripts/inspect_cleaning_case.py \
  --input-dir /input \
  --out-dir /app/work/clean
```
Reads `/input/case.json`, `/input/task.md`, all tabular/JSON/YAML/Markdown rule files, probes raw byte encodings/BOM/delimiters/mojibake, captures raw SHA-256 digests, and writes `/app/work/clean/cleaning_profile.json` and `/app/work/clean/cleaning_digest.md`.

### Step 2: Run Deterministic Workorder Cleaning Pipeline
```bash
python3 /skills/weekly-skill/scripts/run_cleaning_pipeline.py \
  --profile /app/work/clean/cleaning_profile.json \
  --rules /app/work/clean/workorder_rules.json \
  --out-dir /app/output
```
(If `/app/work/clean/workorder_rules.json` is not customized, `run_cleaning_pipeline.py` automatically derives rules from the parsed case workorder/dictionary in `cleaning_profile.json`.)
Emits:
- `/app/output/cleaned_data.csv` (UTF-8 without BOM, normalized columns & units, zero silent imputation, explicit `_qc_flags` column if anomalies/sentinels exist)
- `/app/output/cleaning_log.json` (row-level, reversible audit trail + SHA-256 provenance)
- `/app/output/unit_conversion_map.json` (explicit reversible unit mapping table)
- `/app/output/data_quality_report.md` (column-level missingness, sentinel/LOD breakdown, outlier/QC bounds, duplicate groups, conversion counts)
- `/app/output/result.json` (populating `case_id`, all `output_contract` fields, `status`, `sources`, `uncertainty`, `change_records`)

### Step 3: Independent Mathematical Reconciliation & Contract Audit
```bash
python3 /skills/weekly-skill/scripts/audit_cleaning_output.py \
  --profile /app/work/clean/cleaning_profile.json \
  --cleaned /app/output/cleaned_data.csv \
  --log /app/output/cleaning_log.json \
  --report /app/output/data_quality_report.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-audit /app/work/clean/audit_report.json
```
Exit code `0` confirms: raw inputs untouched, zero unauthorized imputation, exact row/null/duplicate/conversion count match between `cleaned_data.csv`, `cleaning_log.json`, `data_quality_report.md`, and `result.json`, and full Harbor `output_contract` compliance.

## Edge Cases & Failure Handling
- **Empty table or header-only file**: Emit `status: "partial"` with explicit warning and zero-row quality report rather than crashing.
- **Ambiguous or missing unit conversion factor**: Flag the affected rows in `uncertainty` and `needs_human_confirmation`; never guess a molar mass or conversion factor.
- **Conflicting near-duplicate values on the same primary key**: Retain the more complete/higher-QC row (or keep both if workorder forbids collapsing conflicts), log both values verbatim, and add to `needs_human_confirmation`.

## Resources
- Rules & sentinel taxonomy: `references/cleaning-workorder-rules.md`
- Scripts: `scripts/inspect_cleaning_case.py`, `scripts/run_cleaning_pipeline.py`, `scripts/audit_cleaning_output.py`
- End-to-end self-test: `examples/self_test.py`
