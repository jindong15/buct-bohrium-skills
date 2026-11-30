---
name: methods-experiments-writer
description: Reproducible Methods and Experiments section authoring workflow that automatically extracts parameters, hyperparameters, dataset splits, seeds, versions, and hardware from scattered configs/code/logs/CSV files into a sourced fact ledger, aligns body text with parameter tables, flags config conflicts and missing reproducibility details for author confirmation (never fabricating values), and validates Harbor output_contract compliance. Use when drafting Methods & Experiments sections from experimental artifacts.
---

# Methods & Experiments Section Writer Skill (Writing 09)

Converts scattered experimental materials (configs, code, training/evaluation logs, CSV metrics, notes) into an **executable, reproducible Methods & Experiments manuscript** backed by a deterministic **Parameter ↔ Source Config ↔ Body Text** consistency audit and an explicit author-confirmation gap list.

---

## Core Operating Rules (Non-Negotiable)

1. **Extract Facts Before Writing**: Read `/input/task.md` and `/input/case.json`, then run `scripts/methods_fact_auditor.py --mode extract` across `/input/` to build `fact_ledger.json` (recording exact `file:line` provenance and flagging any cross-file config conflicts).
2. **Never Fabricate Missing Experimental Details**: If random seed, GPU model, software version, train/val/test split ratio, repeat count, or baseline budget is absent from `/input/`, NEVER invent plausible defaults for smooth prose—explicitly mark `[UNREPORTED — AUTHOR CONFIRMATION REQUIRED]` and add it to `gaps_and_author_confirmation[]`.
3. **Cover All 6 Reproducibility Pillars**:
   - Ordered executable method steps (`input -> operation -> output -> stopping/decision criterion`)
   - Experimental setup strictly separating **training**, **validation**, and **testing** (plus hardware, software versions, seeds, repeats)
   - Sourced `parameter_table[]` aligned 100% with numbers stated in body prose
   - Dataset names, exact versions, sizes, splits, and preprocessing pipeline
   - Baseline comparisons stating exact versions, same-budget fairness checks, metrics, and statistical aggregation
   - Reproducibility checklist & **concrete failure-mode limitations** (not generic disclaimers)
4. **Deterministic Consistency Gate**: Run `--mode verify` before finishing to prove zero table-vs-config contradictions, zero ungrounded parameter entries, and full `output_contract` compliance.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/methods_fact_auditor.py` | `--mode extract` scans `.json`/`.yaml`/`.yml`/`.toml`/`.ini`/`.py`/`.sh`/`.log`/`.csv`/`.md`/`.txt` in `/input/`, extracts key-value parameters, versions, seeds, hardware, and cross-file value conflicts into `fact_ledger.json`. `--mode verify` audits parameter table ↔ body prose ↔ `fact_ledger.json` consistency, checks reproducibility coverage & gap reporting, and validates Harbor `output_contract`. | Python 3.8+ stdlib |
| `references/reproducibility_and_table_templates.md` | Reusable 6-pillar Methods checklist, parameter-source table schema, and author-query list template. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative config/log input, commands, and clearly labeled example output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test verifying config/log extraction, cross-file conflict detection, value-contradiction rejection, and contract validation. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Extract Sourced Fact Ledger & Detect Conflicts/Gaps (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/methods /app/output
python3 "$SKILL_DIR/scripts/methods_fact_auditor.py" \
  --mode extract \
  --input-dir /input \
  --out /app/work/methods/fact_ledger.json
```
Inspect `/app/work/methods/fact_ledger.json` for `extracted_facts[]`, `config_conflicts[]`, and `missing_repro_slots[]`.

### Step 2 — Draft Manuscript, Parameter Table & Author-Confirmation List
1. Write the editable manuscript `/app/output/methods_and_experiments.md` covering all 6 pillars cleanly with zero invented parameters.
2. Save `/app/work/methods/methods_bundle.json` containing `manuscript_text`, `parameter_table[]` (`name`, `value`, `unit`, `scope`, `source_file`, `source_ref`), `reproducibility_checklist`, `gaps_and_author_confirmation[]`, and `limitations[]`.
3. Assemble `/app/output/result.json` covering all `output_contract` fields + `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Parameter & Contract Audit (Mandatory Gate)
```bash
python3 "$SKILL_DIR/scripts/methods_fact_auditor.py" \
  --mode verify \
  --ledger /app/work/methods/fact_ledger.json \
  --bundle /app/work/methods/methods_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/methods/audit_report.json
```
Fix every reported contradiction, unsourced parameter, omitted config conflict, or missing `output_contract` key until `passed: true` and `error_count: 0`.
