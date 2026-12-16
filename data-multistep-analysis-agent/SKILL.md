---
name: data-multistep-analysis-agent
description: Plan-driven, fault-isolated 5-stage scientific data analysis agent Skill (Ingest -> Clean -> Stats -> Multi-Figure Viz -> Report Backfill & Semantic Packaging) supporting multi-table SQLite databases, multi-encoding CSV/TSV snapshots, cross-source reconciliation, up to 20-predictor correlations & multiple OLS, exact-duplicate sensitivity, and zero-drift backfill auditing.
---

# Multistep Scientific Data Analysis Agent (`data-multistep-analysis-agent` v2)

Execute a transparent, checkpointed, fault-isolated 5-stage scientific analysis workflow where every question in `/input/task.md` is explicitly mapped to `/app/work/pipeline/analysis_plan.json`, cross-checked across SQLite/CSV sources, analyzed with assumption-verified methods, visualized in Okabe-Ito vector SVG + 300-DPI PNG, and programmatically backfilled into `/app/output/analysis_report.md` and `/app/output/result.json`.

## Execution Budget & Early-Deliverable Principle
- Harbor budget is **64 model requests / 900 seconds**. Save honest partial deliverables early: even if a downstream stage encounters missing columns, empty tables, zero variance, or a corrupted database, Stage 5 always runs to emit `/app/output/result.json` (`status: "partial"` on stage failure, `"success"` when all stages succeed) and `/app/output/analysis_report.md`.

## Mandatory Step-by-Step Workflow (Steps 0–5)

### Step 0: Inspect Task Brief & Runtime Environment
Read `/input/task.md`, `/input/case.json`, and `environment/resources.yaml` (if present) to identify every analytical question, database/table hints, measurement units, and exact `output_contract` fields required in `/app/output/result.json`.

### Step 1: Multi-Source Ingest, Cross-Source Reconciliation & Digest (`--stop-after 1`)
```bash
python3 /skills/weekly-skill/scripts/run_multistep_pipeline.py \
  --input-dir /input \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --stop-after 1
```
Enumerates every table in `.db`/`.sqlite`/`.sqlite3` files plus all `.csv`/`.tsv` files (`utf-8-sig -> gb18030 -> latin-1`), separates dictionary/metadata tables (`dict|codebook|schema|meta|readme`), extracts `(unit)` headers, reconciles matching secondary tables (`>= 80%` normalized column overlap), and writes `/app/work/pipeline/stage1_digest.md` and `/app/work/pipeline/auto_analysis_plan.json`. **Read `/app/work/pipeline/stage1_digest.md` before Step 2.**

### Step 2: Author `/app/work/pipeline/analysis_plan.json` Aligned to `task.md`
Inspect `/input/task.md` alongside `stage1_digest.md`. Create `/app/work/pipeline/analysis_plan.json` following `references/analysis-plan-schema.md` so **each explicit question** in `task.md` is represented as `Q1`, `Q2`, ... (`group_compare`, `correlation`, `regression`, `chi_square`, or `descriptive`). If uncertain or if `task.md` is generic, copy or refine `auto_analysis_plan.json` (or omit `--plan` to use `auto_analysis_plan.json` directly).

### Step 3: Resume Stages 2–5 with Plan & Duplicate Sensitivity (`--resume-from 2`)
```bash
python3 /skills/weekly-skill/scripts/run_multistep_pipeline.py \
  --input-dir /input \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --resume-from 2 \
  --plan /app/work/pipeline/analysis_plan.json \
  --seed 42
```
Outputs under `/app/output/`: `cleaned_dataset.csv`, `cleaned_dataset_dedup.csv`, `analysis_plan.json`, `figure_q*.svg/png` + `figure_main.svg/png`, `figure_captions.md`, `analysis_report.md`, `backfill_manifest.json`, `reproduce.sh`, and `result.json`.

### Step 4: Inspect Report & Manually Verify `low_confidence_fields` in `result.json`
Read `/app/output/analysis_report.md` and inspect `result.json["contract_field_mapping"]` and `result.json["low_confidence_fields"]`. If any `output_contract` key fell into `low_confidence_fields` (semantic fallback), review `case.json` and patch those keys in `/app/output/result.json` cleanly before auditing.

### Step 5: Run Independent Integrity, Manifest & Contract Audit
```bash
python3 /skills/weekly-skill/scripts/audit_pipeline.py \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --case /input/case.json \
  --out-audit /app/work/pipeline/final_audit.json
```
If exit code != `0`, fix the reported discrepancy (or recover via `--resume-from <N>`) and re-run `audit_pipeline.py` until `passed: true`.

## Fault Isolation & Recovery Table
| `error_type` | Root Trigger | Pipeline Action | Operator Recovery |
|---|---|---|---|
| `no_input_data` | No SQLite or CSV/TSV files in `/input` | Writes failed `stage1`, emits `partial` report + `result.json` | Check `/input` mount / file paths |
| `empty_table` | All non-dictionary tables contain 0 rows | Writes failed `stage1`, emits honest `partial` output | Report empty dataset transparently |
| `database_connection_failed` | Corrupted/unreadable `.db`/`.sqlite` | Catches `sqlite3` error, writes failed `stage1`, emits `partial` output | Switch to valid `.csv` source via `--table` or report corruption |
| `encoding_error` | Unreadable CSV encoding | Falls back `utf-8-sig -> gb18030 -> latin-1`; logs error only if unreadable | Specify/inspect raw file encoding |
| `missing_column` | Question in plan cites nonexistent column | Marks question `skipped_missing_column` without crashing | Fix column name in `analysis_plan.json` & `--resume-from 3` |
| `type_mismatch` | Non-numeric target or `< 2` groups | Fails only the affected Q&A item or stage honestly | Correct `group_col`/`target_col` in plan & `--resume-from 3` |
| `zero_variance` | Zero within-group or predictor SD | Emits `zero_variance_guard`, routes away from t/F/r without NaN | Document constant feature in limitations |
| `permission_denied` | Read/write blocked on directory | Captures `PermissionError`, writes `partial` deliverable where writable | Check `/app/work` and `/app/output` permissions |

## Resources
- Stage schemas & reconciliation rules: `references/multistep-pipeline-spec.md`, `references/analysis-plan-schema.md`
- Scripts: `scripts/run_multistep_pipeline.py`, `scripts/audit_pipeline.py`
- Comprehensive self-test: `examples/self_test.py`
