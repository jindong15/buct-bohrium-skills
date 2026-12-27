---
name: data-cleaning-qc-pipeline
description: Workorder-faithful, scaffold-accelerated scientific data cleaning Co-Pilot (v5) for published aggregate tables (.csv/.tsv/.xlsx/.sqlite) with injected encoding/BOM/mojibake/preamble/unit/duplicate/sentinel faults, explicit data dictionaries, and per-metric QC rules. Provides inspect_cleaning_case.py (fault-signature scanner + full embedded dictionary/workorder + --emit-scaffold starter script), cleaning_toolkit.py (pure-stdlib Decimal SI unit conversion, negative-exponent & single-letter unit guard, mean±SD preservation, zero silent imputation, grouped long-format IQR/MAD outliers, before/after observed impact table, dropped-duplicate CSV provenance, exact reconciliation helper), and non-destructive audit_cleaning_output.py.
---

# Scientific Data Cleaning Co-Pilot (`data-cleaning-qc-pipeline` — v5)

**Design principle**: Never let a rigid black-box script guess a bespoke cleaning workorder. Read the real dictionary, per-metric unit/QC rules, fault signatures, and workorder verbatim, start from the pre-wired scaffold emitted by `inspect_cleaning_case.py`, and execute a clean, **case-faithful `/app/output/reproduce_cleaning.py`** importing `cleaning_toolkit.py` so every clause is transparent, reversible, zero-imputation, and 100% reconciled.

## Core Guardrails (Non-Negotiable)
1. **Read Real Runtime Files First**: Never assume `quality-gold.md` exists. Always read the fault-signature profile, embedded dictionary, per-metric rules, and workorder in `/app/work/clean/cleaning_digest.md`.
2. **Never Mutate `/input`**: Raw SHA-256 digests are captured pre-run and verified post-run.
3. **Zero Silent Imputation & Zero Inferred Population Stats**: Strictly separate true `0`, `missing`, `below_lod` (`<LOD`/`ND`/`BDL`), `sentinel_missing` (`-999`/`-9999`), `aggregate_expr` (`mean ± SD` preserved verbatim), `invalid_non_numeric`, and `out_of_range_qc`. Never impute or fabricate unstated `SD`/`SE`/`n`/`p`.
4. **Exact Reversible SI Units**: Use `convert_unit_decimal()` (`Decimal`, supports `mg·L⁻¹`/`kg·m⁻³`, `kPa -> MPa`, single-letter SI unit footnote guard) and record every conversion in `/app/output/unit_conversion_map.json`. Never silently drop unconverted inline units.
5. **Grouped Long-Format Outliers**: Use `grouped_long_outliers(rows, metric_col, value_col)` so incompatible metrics are never pooled.
6. **Reversible Duplicate & Distribution Provenance**: Save removed duplicates via `write_dropped_duplicates_csv()` and report strictly observed before/after distributions via `build_before_after_impact_table()`.

## 4-Step Scaffold-Accelerated Workflow

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/clean /app/output

# Step 1 — Scan faults (BOM/mojibake/preamble/inline units/LOD/sentinels/mean±SD/dups), read SQLite/CSV/TSV/XLSX & emit starter scaffold
python3 "$SKILL_DIR/scripts/inspect_cleaning_case.py" \
  --input-dir /input \
  --out-dir /app/work/clean \
  --emit-scaffold /app/work/clean/reproduce_cleaning_scaffold.py
```
Read `/app/work/clean/cleaning_digest.md` and `references/cleaning-workorder-rules.md` completely.

**Step 2 — Freeze `/app/output/applied_rules.json` & customize `/app/output/reproduce_cleaning.py`**:
- Translate EVERY workorder clause explicitly into `/app/output/applied_rules.json`.
- Copy `/app/work/clean/reproduce_cleaning_scaffold.py` to `/app/output/reproduce_cleaning.py`, fill in the exact `PRIMARY_KEYS`, `TARGET_UNITS`, `QC_BOUNDS`, `SENTINELS`, and any bespoke workorder transforms, and run it. Deliverables written:
  - `/app/output/cleaned_data.csv` (UTF-8 without BOM, explicit `_qc_flags` column)
  - `/app/output/dropped_duplicates.csv` (when duplicates are removed)
  - `/app/output/unit_conversion_map.json` (reversible `before_value`, `factor`, `after_value`)
  - `/app/output/cleaning_log.json` (`rows_raw`, `rows_cleaned`, dropped duplicates, flagged anomalies, `before_after_impact`, provenance)

**Step 3 — Reconcile exact QC counts & write report + `result.json`**:
- Call `compute_reconciled_qc_summary("/app/output/cleaned_data.csv", log_obj)` so every number in `/app/output/data_quality_report.md` (including the observed before/after impact table, applied rules, unit conversions, anomalies, and limitations) and `/app/output/result.json` matches the finalized CSV 1-to-1.
- Write strict finite JSON via `write_strict_json()`. On empty/corrupt sources, deliver honest `status: "partial"` limits.

```bash
# Step 4 — Non-destructive SHA-256, BOM/mojibake, unit-reversibility, row-accounting & contract audit
python3 "$SKILL_DIR/scripts/audit_cleaning_output.py" \
  --profile /app/work/clean/cleaning_profile.json \
  --cleaned /app/output/cleaned_data.csv \
  --output-dir /app/output \
  --report /app/output/data_quality_report.md \
  --result /app/output/result.json \
  --out-audit /app/work/clean/audit_report.json
```
Confirm `"passed": true` and `"error_count": 0`.

## Resources
- Rules & SI conversion guide: `references/cleaning-workorder-rules.md`
- Scripts: `scripts/inspect_cleaning_case.py`, `scripts/cleaning_toolkit.py`, `scripts/audit_cleaning_output.py`
- Offline self-test: `examples/self_test.py`
