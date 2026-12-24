---
name: data-multistep-analysis-agent
description: Fast-start, plan-driven, fault-isolated 5-stage scientific data analysis agent Skill (Ingest -> Clean -> Stats -> Multi-Figure 2-Panel Viz -> Report Backfill & Semantic Packaging) supporting multi-table SQLite databases (with SQL audit log), multi-encoding CSV/TSV, pure-stdlib .xlsx, ID/dictionary separation, exact t-CI inference (Welch ANOVA, multi-feature screening, OLS with F/std_beta/VIF/p_BH, 2x2 Fisher+OR), 3-way sensitivity (Full/Dedup/Outlier-Trimmed), and list-path zero-drift backfill auditing safe for dotted column names.
---

# Multistep Scientific Data Analysis Agent (`data-multistep-analysis-agent` v3)

Deliver a complete, reproducible, zero-drift scientific data analysis immediately in **one command**, then refine with an explicit `analysis_plan.json` only when needed. Raw inputs are strictly read-only, SQL queries are audited in `sql_audit_log.sql`, cleaning rules follow an explicit priority table without silent imputation, statistics use exact Student-`t` critical values and assumption-driven routing, figures pair Okabe-Ito publication visuals with selection rationale, and every backfilled metric reconciles within `1e-4` (including dotted column names like `sepal.length`).

## Execution Budget & Fast-Start Principle
- Harbor budget is **64 model requests / 900 seconds**. Run the **full 5-stage baseline in Step 1 first** so complete, audited deliverables exist under `/app/output/` right away—never burn extra turns hand-writing boilerplate before inspecting actual outputs.
- Even if a stage encounters missing columns, empty tables, zero variance, or a corrupted database, Stage 5 always executes to emit honest `/app/output/result.json` (`status: "partial"` on stage failure, `"success"` when all stages succeed) and `/app/output/analysis_report.md`.

## Fast-Start 3-Step Workflow (Steps 0–3)

### Step 0: Inspect Task Brief & Runtime Environment
Read `/input/task.md`, `/input/case.json`, and `environment/resources.yaml` (if present) to identify analytical questions, table hints, measurement units, and `output_contract` fields required in `/app/output/result.json`.

### Step 1: Immediate Full 5-Stage Baseline (1 Command)
```bash
python3 /skills/weekly-skill/scripts/run_multistep_pipeline.py \
  --input-dir /input \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --seed 42
```
Automatically ingests SQLite (`.db`/`.sqlite`/`.sqlite3` + read-only SQL audit log), CSV/TSV (`utf-8-sig -> gb18030 -> latin-1`), and pure-stdlib `.xlsx` sheets; separates ID & dictionary tables; performs cross-source reconciliation (`>= 75%` column overlap, numeric sums + categorical parity); runs priority-ordered cleaning (`cleaned_dataset.csv`, `cleaned_dataset_dedup.csv`, `cleaned_dataset_no_outliers.csv`, `cleaning_rules.json`); executes exact `t`-CI assumption-checked stats (`oneway_anova`/`welch_anova`/`kruskal_wallis`, multi-feature screening, `<=20` correlations + Spearman + Fisher CI, multiple OLS with model `F`, `std_beta`, `VIF`, `p_BH`, `2×2` Fisher+OR, 3-way sensitivity); renders 2-panel Okabe-Ito SVG + 300-DPI PNG figures with rationale; and writes `analysis_report.md`, `backfill_manifest.json`, `sql_audit_log.sql`, `reproduce.sh`, and strictly finite `result.json`.

### Step 2: Inspect Outputs & Optional Plan / Contract Refinement
Read `/app/work/pipeline/stage1_digest.md`, `/app/output/analysis_report.md`, and `result.json["low_confidence_fields"]`.
- **If `task.md` requires additional questions, a different table, or custom targets**: author `/app/work/pipeline/analysis_plan.json` (see `references/analysis-plan-schema.md`; flexible aliases like `group`, `target`, `predictors` are accepted) and re-run:
  ```bash
  python3 /skills/weekly-skill/scripts/run_multistep_pipeline.py \
    --input-dir /input \
    --work-dir /app/work/pipeline \
    --out-dir /app/output \
    --plan /app/work/pipeline/analysis_plan.json \
    --resume-from 2 \
    --seed 42
  ```
  If `analysis_plan.json["source"]` differs from Stage 1's chosen table, Stage 1 automatically re-runs to switch sources cleanly.
- **If any `output_contract` key fell into `low_confidence_fields`**: write a JSON patch file and apply it safely with `--sync-result patch.json`.

### Step 3: Independent Integrity, Rationale, Manifest & Contract Audit
```bash
python3 /skills/weekly-skill/scripts/audit_pipeline.py \
  --work-dir /app/work/pipeline \
  --out-dir /app/output \
  --case /input/case.json \
  --out-audit /app/work/pipeline/final_audit.json
```
Exit code `0` confirms all 5 checkpoints are ok, raw SHA-256 unchanged, `cleaning_rules.json`/`figure_captions.md`/`sql_audit_log.sql` (if SQLite) present, SVGs have editable `<text>` and zero `<image>`, chart rationale & rejected alternatives recorded, list-path `backfill_manifest.json` reconciles within `1e-4` (including dotted column names), `result.json` has zero `NaN`/`Infinity`, and all `output_contract` fields are populated.

## Fault Isolation & Recovery Table
| `error_type` | Root Trigger | Pipeline Action | Operator Recovery |
|---|---|---|---|
| `no_input_data` | No SQLite, CSV/TSV, or XLSX in `/input` | Writes failed `stage1`, emits `partial` report + `result.json` | Check `/input` mount / file paths |
| `empty_table` | All non-dictionary tables contain 0 rows | Writes failed `stage1`, emits honest `partial` output | Report empty dataset transparently |
| `database_connection_failed` | Corrupted/unreadable `.db`/`.sqlite` | Catches `sqlite3` error, writes failed `stage1`, emits `partial` output | Switch to valid `.csv`/`.xlsx` via `--table` or report corruption |
| `encoding_error` | Unreadable CSV/XLSX bytes | Falls back `utf-8-sig -> gb18030 -> latin-1`; logs error only if unreadable | Inspect raw file encoding/format |
| `missing_column` | Question in plan cites nonexistent column | Marks question `skipped_missing_column` without crashing | Fix column name in `analysis_plan.json` & `--resume-from 3` |
| `type_mismatch` | Non-numeric target, `< 2` groups, or malformed question | Fails only the affected Q&A item honestly | Correct column role in plan & `--resume-from 3` |
| `zero_variance` | Zero within-group or predictor SD | Emits `zero_variance_guard`, avoids NaN/Infinity | Document constant feature in limitations |
| `permission_denied` | Read/write blocked on directory | Captures `PermissionError`, writes `partial` deliverable where writable | Check `/app/work` and `/app/output` permissions |

## Useful Optional Flags
- `--stop-after <1..5>` / `--resume-from <1..5>`: Checkpointed stop/resume (auto-switches source when `--plan` changes `source` at `--resume-from 2`).
- `--table <name>`, `--group-col <col>`, `--target-col <col>`, `--seed 42`, `--dpi 300`, `--sync-result <patch.json>`.

## Resources
- Schemas & rules: `references/multistep-pipeline-spec.md`, `references/analysis-plan-schema.md`
- Scripts: `scripts/run_multistep_pipeline.py`, `scripts/audit_pipeline.py`
- Comprehensive 14-test self-test suite: `examples/self_test.py`
