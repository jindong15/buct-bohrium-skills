---
name: writing-defensive-hedging-cleaner
description: Surgical removal of redundant defensive hedging, preemptive self-sabotage, and ungrounded disclaimers from scientific discussions while strictly preserving study facts, non-randomized designs, negative/null results, explicitly reported limitations, author future-work suggestions, and locked text boundaries. Supports DW01 prose deliverables, DW02 JSON contracts, direct single-write verification, honest no-op preservation, and deterministic boundary auditing.
---

# Defensive Hedging Cleaner (`challenge-44dab433` — v4)

Cleans unsupported speculation, strawman overclaim-then-retract framing, and preemptive self-sabotage from scientific manuscripts **without ever erasing real scientific limitations, negative results, author future-work suggestions, or locked scope**.

---

## Non-Negotiable Rules

1. **Read Actual Case, Instructions & Study Records First**: Inspect `/input/case.json`, `/input/materials/`, `/input/task.md`, and any `output-contract.md` completely. Identify **DW01** (complete revised discussion + 3-column grounded change log in final response) vs **DW02** (structured JSON in `/app/output/result.json` with `case_id`, `result.text`, `evidence`, `status`, `uncertainties`).
2. **Never Violate Hard-Cap Boundaries (`R <= 40` Guard)**:
   - Never reverse study facts, substantive numbers, sample sizes, comparators, or `p`-values.
   - Never delete or dilute real design constraints (`non-randomized`, `observational`, `retrospective`), negative/null results, author future-work suggestions, or explicitly reported limitations.
   - Never fabricate supporting evidence or alter locked / out-of-scope / faithful-translation text.
3. **Clean Drafts Stay Unchanged (No-Op Valid)**: If study records show the draft already states findings accurately with only legitimate caveats, keep the text unchanged (`no_op_justified: true`).
4. **3-Column Grounded Change Log + Single-Write Verification**: Pair every major revision as `Original Span` → `Revised Span` → `Study-Record Basis & Boundary Preserved`. Write `/app/output/revised_discussion.md` and `/app/output/result.json` once and verify directly without duplicating extra bundle JSON files.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/analyze_defensive_hedging.py` | Scans `/input/case.json`, `task.md`, `output-contract.md`, and `/input/materials/*`, records `source_hashes`, extracts invariants & expanded defensive-hedging/self-sabotage candidates, and emits `hedging_digest.md` (`<= 3 KB`). |
| `scripts/verify_revision_boundaries.py` | Verifies `--revised` or `--result` directly (or `--revision`) for preserved `p`-values, substantive study numbers, design caveats, negative results, locked spans, residual self-sabotage warnings, and Harbor DW01/DW02 contracts. |
| `references/hedging_taxonomy_and_boundaries.md` | 2x2 taxonomy separating redundant hedging vs protected scientific boundaries + DW01/DW02 checklist. |
| `examples/self_test.py` | Zero-dependency test covering file classification, strawman `100%` cleanup, expanded self-sabotage warnings, direct `--revised`/`--result` verification, honest no-op, and boundary-deletion blocking. |

---

## 3-Step Execution Workflow

### Step 1 — Analyze Records, Boundaries & Candidate Hedges (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/hedge /app/output
python3 "$SKILL_DIR/scripts/analyze_defensive_hedging.py" \
  --input-dir /input \
  --out-dir /app/work/hedge
```
Read `/app/work/hedge/hedging_digest.md` (`<= 3 KB`) and `references/hedging_taxonomy_and_boundaries.md` first, then inspect flagged paragraphs and `source_hashes` in `analysis.json`.

### Step 2 — Minimal Necessary Revision & Grounded Delivery
- Delete or tighten ONLY **ungrounded** confounder speculation, strawman overclaims, and preemptive self-sabotage / stacked boilerplate hedges absent from study records.
- Leave protected design limits, negative results, author future-work suggestions, faithful translations, and locked text intact.
- Write clean Markdown revision + 3-column change table (`Original Span` | `Revised Span` | `Study-Record Basis & Boundary Preserved`) to `/app/output/revised_discussion.md`.
- Write `/app/output/result.json` (`case_id`, `result: {"text": ...}`, `evidence` with 3-column rationales + `source_hashes` + model/seed settings, `status`, `uncertainties`, and all declared `output_contract` fields).

### Step 3 — Direct Boundary & Contract Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_revision_boundaries.py" \
  --analysis /app/work/hedge/analysis.json \
  --revised /app/output/revised_discussion.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/hedge/verification_report.json
```
Fix EVERY `error` (`passed: true`, `error_count: 0`) and review `warnings`. If **DW01**, output the complete verified discussion and 3-column change summary directly in your final response.

---

## Configurability (S3) & Reproducibility (S4)
- **Configurability (S3)**: Adapts across DW01/DW02 contracts, `zh`/`en` prose, locked spans, and faithful-translation scopes.
- **Reproducibility (S4)**: Mounted at `/skills/weekly-skill`; Python 3.8+ stdlib only; record `source_hashes`, model/random-seed settings, and honest exception states (`success`/`partial`/`indeterminate`/`failed`) without fabricating evidence.
