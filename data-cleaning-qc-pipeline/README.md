# Scientific Data Cleaning Co-Pilot (`data-cleaning-qc-pipeline` v4)

Workorder-faithful, composable 4-step Co-Pilot Skill for **Bohrium Playground · 2026-12** (`challenge-a0e888fa`, *科研数据清洗与处理*).

## Architecture (v4 — Workorder Co-Pilot Replacing Black-Box Pipeline)
- **`scripts/inspect_cleaning_case.py`**: Read-only profiler separating data tables from dictionary/rule tables, embedding full dictionary rows & workorder excerpts into `cleaning_digest.md`, probing raw encoding/BOM/mojibake/delimiter/preamble/header units/duplicates/sentinels/`<LOD`/`mean ± SD`, and capturing SHA-256 checksums.
- **`scripts/cleaning_toolkit.py`**: Pure-stdlib importable library providing multi-encoding CSV/TSV/XLSX loading, mojibake repair, exact `Decimal` SI dimensional unit conversion (including negative-exponent units `mg·L⁻¹`/`kg·m⁻³` and single-letter SI unit footnote guard), strict cell classification (zero silent imputation, `mean ± SD` preserved), canonicalized deduplication, per-metric grouped IQR/MAD outliers, and exact `compute_reconciled_qc_summary()`.
- **`scripts/audit_cleaning_output.py`**: Non-destructive auditor verifying raw SHA-256 immutability, zero BOM/mojibake, unit-map reversibility (`<= 1e-6`), report numeric reconciliation, and strict finite `result.json` + `output_contract` compliance.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
