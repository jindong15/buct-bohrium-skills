---
name: methods-experiments-writer
description: Reproducible Methods and Experiments section authoring workflow that automatically extracts parameters, CLI flags, CSV schemas, dataset splits, seeds, versions, and hardware from scattered configs/code/logs/CSV files into a sourced fact ledger and compact agent_digest.md, aligns body text with parameter tables, flags config conflicts and missing reproducibility details for author confirmation (never fabricating values), and validates Harbor output_contract compliance. Use when drafting Methods & Experiments sections from experimental artifacts.
---

# Methods & Experiments Section Writer Skill (Writing 09 — v2)

Converts scattered experimental materials (configs, CLI scripts, training logs, CSV/TSV metrics, notes) into an **executable, reproducible Methods & Experiments manuscript** backed by a deterministic **Parameter ↔ Source Config ↔ Body Text** consistency audit and an explicit author-confirmation gap list.

---

## Core Operating Rules (Non-Negotiable)

1. **Extract Facts & Read Digest First**: Read `/input/task.md` and `/input/case.json`, run `scripts/methods_fact_auditor.py --mode extract`, and read `agent_digest.md` first (records `file:line` provenance, `config_conflicts[]`, `csv_summaries[]`, and `missing_repro_slots[]`).
2. **Never Fabricate Missing Experimental Details**: If random seed, GPU model, software version, train/val/test split ratio, repeat count, or baseline budget is absent from `/input/`, NEVER invent plausible defaults—explicitly mark `[UNREPORTED — AUTHOR CONFIRMATION REQUIRED]` and add it to `gaps_and_author_confirmation[]`.
3. **Cover All 6 Reproducibility Pillars**:
   - Ordered executable method steps (`input -> operation -> output -> stopping/decision criterion`)
   - Experimental setup strictly separating **training**, **validation**, and **testing** (plus hardware, software versions, seeds, repeats)
   - Sourced `parameter_table[]` aligned 100% with numbers stated in body prose
   - Dataset names, exact versions, sizes, splits, and preprocessing pipeline
   - Baseline comparisons stating exact versions, same-budget fairness checks, metrics, and statistical aggregation
   - Reproducibility checklist & **concrete failure-mode limitations** (not generic disclaimers)
4. **Single-Write Manuscript & Deterministic Gate**: Write `/app/output/methods_and_experiments.md` once and pass `--manuscript` to `--mode verify` (no need to duplicate long manuscripts across extra JSON bundles).

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/methods_fact_auditor.py` | `--mode extract` scans configs, `.py`/`.sh` CLI flags, logs, CSV/TSV schemas, and notes in `/input/`, detects cross-file conflicts & EN/CN reproducibility gaps, and emits `fact_ledger.json` + `agent_digest.md` (`<= 3 KB`). `--mode verify` audits parameter table ↔ `--manuscript` prose ↔ `fact_ledger.json` consistency and Harbor `output_contract`. | Python 3.8+ stdlib |
| `references/reproducibility_and_table_templates.md` | Reusable 6-pillar Methods checklist, parameter-source table schema, and author-query list template. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative config/log input, commands, and clearly labeled example output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test verifying CLI flag/CSV extraction, EN/CN repro-slot checks, conflict detection, `--manuscript` verify, and contradiction rejection. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Extract Sourced Fact Ledger & Read Compact Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/methods /app/output
python3 "$SKILL_DIR/scripts/methods_fact_auditor.py" \
  --mode extract \
  --input-dir /input \
  --digest-out /app/work/methods/agent_digest.md \
  --out /app/work/methods/fact_ledger.json
```
Read `/app/work/methods/agent_digest.md` first (inspect `config_conflicts[]`, `csv_summaries[]`, `missing_repro_slots[]`, and `contract_keys_hint`).

### Step 2 — Draft Manuscript & Assemble `/app/output/result.json`
1. Write the editable manuscript `/app/output/methods_and_experiments.md` covering all 6 pillars cleanly with zero invented parameters.
2. Assemble `/app/output/result.json` covering all `output_contract` fields (including `parameter_table[]`, `gaps_and_author_confirmation[]`, `limitations[]`) plus `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Parameter & Contract Audit (Mandatory Gate)
```bash
python3 "$SKILL_DIR/scripts/methods_fact_auditor.py" \
  --mode verify \
  --ledger /app/work/methods/fact_ledger.json \
  --manuscript /app/output/methods_and_experiments.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/methods/audit_report.json
```
*(Or pass `--bundle /app/work/methods/methods_bundle.json` if keeping a separate bundle JSON.)* Fix every contradiction, unsourced parameter, omitted conflict, or missing `output_contract` key until `passed: true` and `error_count: 0`.
