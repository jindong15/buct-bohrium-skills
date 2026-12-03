---
name: review-method-stats-audit
description: Source-bound, sentence-and-table-anchored methodology and statistical review workflow for scientific manuscripts (study design, variable definitions, statistical test assumptions, sample size/power, and results/effect-size reporting consistency). Enforces strict 4-way defect typing, calibrated severities, zero conflation of missing reporting with methodological errors, and deterministic Harbor output_contract verification.
---

# Methodology & Statistical Audit (`challenge-9e7302fd`)

Produces an **author-actionable, third-party reproducible review sheet** over the full input manuscript—never vague prose impressions—anchoring every finding to exact `section`, `para_id`/`table_id`, `sent_id`, and `verbatim_quote`.

---

## Core Operating Rules (Non-Negotiable)

1. **Full-Source Reading & Real Files**: Read `/input/case.json`, `/input/task.md`, and all manuscript materials completely. Never fabricate missing sample sizes, p-values, citations, or design details from labels.
2. **Distinguish 4 Finding Categories**:
   - `factual_error`: Arithmetic mismatch (e.g., subgroup counts != N), wrong test for paired/skewed/repeated data, contradictory numbers between text and table.
   - `insufficient_evidence`: Author **did not report** randomization, blinding, power assumptions, CI, or missing-data handling (do NOT falsely label omission as "done wrong").
   - `normative_issue`: Reporting standard gap (missing exact p-values, test statistics/df, baseline balance table).
   - `advisory_suggestion`: Optional robustness/sensitivity analysis beyond minimal validity.
3. **Calibrated Severity**: Grade cleanly (`critical` | `major` | `minor` | `advisory`). Never label every defect `major` or `critical`, and never invent defects if none exist.
4. **Honest Boundaries**: Out-of-scope tasks (literature search, translation, acceptance decisions) or illegible scans/missing tables go into `uncertainty` / `needs_human_review`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/extract_method_stats.py` | Indexes full PDF/DOCX/JSON/MD/TXT input into anchored paragraphs/sentences/tables, extracts design cues, sample `n`, tests, p-values/CI/SD, checks N-sum arithmetic, and writes compact `audit_digest.md` (`<= 3 KB`). | Python 3.8+ stdlib (+ optional `pymupdf`) |
| `scripts/verify_audit_report.py` | Verifies every finding has valid anchor, exact verbatim quote present in source, valid 4-way category, calibrated severity, non-vague `actionable_fix`, and Harbor `output_contract` compliance. | Python 3.8+ stdlib |
| `references/method_stats_rubric.md` | 5 methodological facets x 4 defect types + severity calibration guide. | Reference |
| `examples/self_test.py` | Zero-dependency test suite verifying anchor extraction, arithmetic inconsistency flagging, missing-vs-wrong separation, and bad-finding blocking. | Python 3.8+ stdlib |

---

## 3-Step Execution Workflow

### Step 1 — Extract Methodological & Statistical Inventory (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/audit /app/output
python3 "$SKILL_DIR/scripts/extract_method_stats.py" \
  --input-dir /input \
  --out-dir /app/work/audit
```
Read `/app/work/audit/audit_digest.md` first (`<= 3 KB`), then inspect specific sections/tables in `anchored_document.json`.

### Step 2 — Perform Facet-by-Facet Review & Write `/app/output/result.json`
Evaluate all 5 facets (`study_design`, `variable_definitions`, `statistical_methods`, `sample_size_power`, `results_reporting`) plus required `task.md` facets. Write `/app/output/result.json` containing `case_id`, all `output_contract` fields, `findings[]` (anchored + typed + severity-calibrated), `needs_human_review[]`, `status`, `sources`, `uncertainty`, and `change_records`. Also write human-readable `/app/output/review_sheet.md`.

### Step 3 — Deterministic Audit Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_audit_report.py" \
  --doc /app/work/audit/anchored_document.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/audit/validation_report.json
```
Fix all reported errors (fabricated quotes, missing anchors, vague fixes, missing contract fields) until `passed: true` and `error_count: 0`.
