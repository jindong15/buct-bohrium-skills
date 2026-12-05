---
name: writing-defensive-hedging-cleaner
description: Surgical removal of redundant defensive hedging and ungrounded self-undermining disclaimers from scientific discussions while strictly preserving study facts, non-randomized designs, negative/null results, explicitly reported limitations, author future-work suggestions, and locked text boundaries. Supports DW01 prose deliverables, DW02 JSON output contracts, honest no-op preservation, and deterministic boundary auditing.
---

# Defensive Hedging Cleaner (`challenge-44dab433`)

Cleans unsupported speculation, strawman overclaim-then-retract framing, and stacked boilerplate retreats from scientific manuscripts **without ever erasing real scientific limitations, negative results, author future-work suggestions, or locked scope**.

---

## Non-Negotiable Rules

1. **Read Actual Case & Study Records First**: Inspect `/input/case.json`, `/input/materials/`, `/input/task.md`, and any `output-contract.md` completely. Identify whether the case is **DW01** (deliver full revised discussion + grounded change log in final response) or **DW02** (deliver structured JSON in `/app/output/result.json` / response with `case_id`, `result.text`, `evidence`, `status`, `uncertainties`).
2. **Never Violate Hard-Cap Boundaries (`R <= 40` Guard)**:
   - Never reverse key study facts, numbers, sample sizes, comparators, or effect directions.
   - Never delete or dilute real design constraints (`non-randomized`, `observational`, `retrospective`), negative/null results, author future-work suggestions, or limitations explicitly present in the study records.
   - Never fabricate supporting evidence or alter locked / out-of-scope / faithful-translation text.
3. **Clean Drafts Stay Unchanged (No-Op Valid)**: If study records show the original draft already states findings accurately with only legitimate caveats, preserve the text unchanged and document why no deletion was warranted (`no_op_justified: true`).
4. **3-Column Grounded Change Log**: Every major revision MUST pair `Original Span` → `Revised Span` → `Study-Record Basis & Boundary Preserved` (citing exact study-record / editing-instruction evidence).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/analyze_defensive_hedging.py` | Scans `/input/case.json` + `/input/materials/*` (JSON/MD/TXT/DOCX including tables), records SHA-256 `source_hashes`, extracts ground-truth facts, protected boundaries, author future suggestions, locked spans, and candidate redundant hedges, emitting compact `hedging_digest.md` (`<= 3 KB`). | Python 3.8+ stdlib |
| `scripts/verify_revision_boundaries.py` | Deterministically audits original vs. revised text for preserved numbers/p-values/negatives/design caveats (supporting equivalent phrasing via non-blocking warnings while blocking full boundary deletion), locked-span invariance, rationale completeness, and Harbor JSON contract validity. | Python 3.8+ stdlib |
| `references/hedging_taxonomy_and_boundaries.md` | 2x2 taxonomy separating redundant hedging vs. protected scientific boundaries (including author future suggestions & faithful translations) + DW01/DW02 checklist. | Reference |
| `examples/self_test.py` | Zero-dependency test suite covering redundant cleanup, equivalent negative-result phrasing, honest no-op, and boundary-deletion blocking. | Python 3.8+ stdlib |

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

### Step 2 — Minimal Necessary Revision + 3-Column Grounded Change Log
- Delete or tighten ONLY **ungrounded** speculative confounders, strawman overclaims paired with self-denial, and stacked boilerplate hedges that contradict or needlessly obscure the study record.
- Leave protected design limits, negative results, author future-work suggestions, faithful translations, and out-of-scope text intact.
- Write candidate revision JSON (`/app/work/hedge/revision_bundle.json`) containing `revised_text`, `evidence` (3-column major edit explanations grounded in materials + `source_hashes`), `no_op_justified`, `status` (`"success"` | `"partial"` | `"indeterminate"` | `"failed"`), and `uncertainties`.
- If **DW02** (or `result.json` requested), also write `/app/output/result.json` adhering to `case_id`, `result: {"text": ...}`, `evidence`, `status`, `uncertainties`, and all declared `output_contract` fields. Write clean Markdown revision & 3-column change table (`Original Span` | `Revised Span` | `Study-Record Basis & Boundary Preserved`) to `/app/output/revised_discussion.md`.

### Step 3 — Deterministic Boundary & Contract Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_revision_boundaries.py" \
  --analysis /app/work/hedge/analysis.json \
  --revision /app/work/hedge/revision_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/hedge/verification_report.json
```
Fix EVERY reported error until `passed: true` and `error_count: 0`, and check any `warnings`. If DW01, include the complete verified revised discussion plus the 3-column grounded change summary directly in the final response.

---

## Reproducibility & Exception Handling (S4)
- **Mount & Dependencies**: Mounted at `/skills/weekly-skill`; Python 3.8+ stdlib only.
- **Exception States**: If study records or manuscript inputs are missing/corrupted, record the exact gap in `uncertainties` and set `status` to `"partial"`, `"indeterminate"`, or `"failed"` honestly without fabricating evidence.
