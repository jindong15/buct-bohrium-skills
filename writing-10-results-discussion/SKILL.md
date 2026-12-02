---
name: results-and-discussion-writer
description: Evidence-anchored Results and Discussion drafting and auditing workflow featuring deterministic extraction of quantitative data/statistics/error-bars/captions into a compact digest, strict functional separation (Results = empirical observations vs Discussion = interpretation, mechanism hypotheses labeled explicitly, literature comparison, method/sample/measurement limitations), numeric & statistical invariance, causality-boundary enforcement, and Harbor output_contract verification.
---

# Results & Discussion Writing Skill (Writing 10)

Transforms raw figures, tables, and statistical logs into submission-ready **Results** and **Discussion** sections (**读得准 · 分得清 · 说得住 · 核得了**) inside Harbor's execution budget.

---

## Core Operating Rules (Non-Negotiable)

1. **Extract Ground-Truth Data First**: Read `/input/task.md` and `/input/case.json`, then run `results_discussion_toolkit.py --mode inspect` to index every table, CSV/JSON stat, figure/table label, error bar, unit, p-value, and `output_contract` key into compact `results_digest.md`.
2. **Strict Results vs. Discussion Separation (分得清)**:
   - **Results**: Report ONLY observed data, trends, group differences, significance (`p`), non-significant/null findings, and figure/table pointers (`Fig. 1`, `Table 2`). Keep mechanistic speculation and broad literature reviews OUT of Results.
   - **Discussion**: Interpret mechanisms (explicitly labeled as *hypothesis / speculation*), compare agreements AND discrepancies with specific cited literature, and state concrete limitations at **method, sample, measurement, and statistical** levels (not vague clichés).
3. **Numeric, Unit & Error-Bar Fidelity (读得准)**: Never alter significant digits, round casually, drop error-bar semantics (`±SD` / `±SEM`), omit non-significant conditions, or confuse percentage vs percentage-point differences.
4. **Calibrated Inference & Causality Boundaries (说得住)**: Distinguish correlation/association/prediction from causation; avoid exaggerating sub-threshold fluctuations (`"trending but p >= 0.05"` ≠ `"significantly higher"`).
5. **Back-Traceable Ledger (核得了)**: Record `data_to_text_map[]` (every reported metric -> exact source table/figure/file anchor) and `discussion_literature_map[]`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/results_discussion_toolkit.py` | `--mode inspect` (parses CSV/TSV/JSON/MD tables, numbers, p-values, units, fig/table labels, citation keys into `data_ledger.json` + compact `results_digest.md`); `--mode verify` (audits Results/Discussion separation, zero speculative/hype leaks inside Results, numeric & figure/table grounding, non-hallucinated citations, causal/hedge boundary checks, and Harbor `output_contract`). | Python 3.8+ stdlib |
| `references/results_discussion_rubric.md` | Section boundary rules, non-significant finding phrasing, limitation checklist, and `data_to_text_map[]` schema. | Reference |
| `examples/self_test.py` | Zero-dependency test covering CSV/JSON stat indexing, valid Results/Discussion verification, and rejection of fabricated metrics, speculative wording inside Results, and causal overclaims. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Index Experimental Data, Tables & Citations (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/rd /app/output
python3 "$SKILL_DIR/scripts/results_discussion_toolkit.py" \
  --mode inspect \
  --input-dir /input \
  --out-dir /app/work/rd
```
Read `/app/work/rd/results_digest.md` first for parsed tables, extracted statistical numbers/p-values, Figure/Table/citation anchors, and `output_contract` fields.

### Step 2 — Draft Separated Results & Discussion + Verification Ledger
1. Write editable sections to `/app/output/results_and_discussion.md` with explicit `## Results` and `## Discussion` headings.
2. Save `/app/work/rd/rd_bundle.json` containing:
   - `results_text`, `discussion_text`
   - `data_to_text_map[]`: `{statement, metric_value, unit, source_anchor, statistical_support}`
   - `limitations[]` (concrete method/sample/measurement/statistical limits)
   - `author_speculations[]` (explicitly marked hypotheses)
3. Assemble `/app/output/result.json` populating ALL `output_contract` keys + `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Audit & Contract Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/results_discussion_toolkit.py" \
  --mode verify \
  --ledger /app/work/rd/data_ledger.json \
  --bundle /app/work/rd/rd_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/rd/verify_report.json
```
Resolve any reported errors until `passed: true` and `error_count: 0`.
