# data-cleaning-qc-pipeline

Auditable, deterministic scientific data cleaning and quality-control Skill for published aggregate table transcriptions and experimental tabular datasets (`challenge-a0e888fa`).

## Key Capabilities
- **Encoding, BOM, Delimiter & Mojibake Repair**: Detects UTF-8 BOM, GBK/CP1252/Latin-1 encodings, corrupted unit symbols (`Âµg/mL` -> `ug/mL`), and mixed delimiters while keeping raw input files read-only (SHA-256 verified).
- **Sentinel / LOD / True-Zero Separation (No Silent Imputation)**: Preserves true numeric `0`, explicitly tags `<LOD`/`ND`/`BDL`, `-999`/`-9999`, blank/NA, and out-of-range QC violations without silently imputing missing/invalid values or fabricating population statistics.
- **Exact & Near-Duplicate Deduplication**: Canonicalizes primary keys (case, whitespace, punctuation) and logs exact vs near-duplicate groups, retained row rationale, and conflicting field values.
- **Reversible Per-Metric Unit Conversion**: Applies explicit workorder unit conversion rules and exports `unit_conversion_map.json` + `cleaning_log.json`.
- **100% Reconciled Data Quality Report**: Programmatically generates `data_quality_report.md` and audits every count against `cleaned_data.csv` and `result.json`.

## Directory Layout
- `SKILL.md` — Agent instructions, guardrails, and Harbor runtime contract
- `SUBMISSION.md` — Competition overview (好任务 / 好作品 / 好效果)
- `GITHUB_URL.txt` — Public GitHub repository link
- `references/cleaning-workorder-rules.md` — Sentinel taxonomy, unit conversion registry, and QC reconciliation rules
- `scripts/inspect_cleaning_case.py` — Input/workorder/dictionary/encoding inspector
- `scripts/run_cleaning_pipeline.py` — Workorder-driven cleaning & quality-report generator
- `scripts/audit_cleaning_output.py` — Independent SHA-256, non-imputation, and count-reconciliation auditor
- `examples/self_test.py` — Zero-dependency positive & negative self-test suite

## Quick Self-Test
```bash
python3 examples/self_test.py
```
