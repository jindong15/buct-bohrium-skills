---
name: writing-defensive-hedging-cleaner
description: Surgical removal of redundant defensive hedging and ungrounded self-undermining disclaimers from scientific discussions while strictly preserving study facts, non-randomized designs, negative/null results, explicitly reported limitations, and locked text boundaries. Supports DW01 prose deliverables, DW02 JSON output contracts, honest no-op preservation, and deterministic boundary auditing.
---

# Defensive Hedging Cleaner (`challenge-44dab433`)

Cleans unsupported speculation, strawman overclaim-then-retract framing, and stacked boilerplate retreats from scientific manuscripts **without ever erasing real scientific limitations, negative results, or locked scope**.

---

## Non-Negotiable Rules

1. **Read Actual Case & Study Records First**: Inspect `/input/case.json`, `/input/materials/`, `/input/task.md`, and any `output-contract.md` completely. Identify whether the case is **DW01** (deliver full revised discussion in final response) or **DW02** (deliver structured JSON in `/app/output/result.json` / response with `case_id`, `result.text`, `evidence`, `status`, `uncertainties`).
2. **Never Violate Hard-Cap Boundaries**: Violating any of the following caps `R <= 40` and MUST NEVER happen:
   - Never reverse key study facts, numbers, sample sizes, comparators, or effect directions.
   - Never delete or dilute real design constraints (`non-randomized`, `observational`, `retrospective`), negative/null results, or limitations explicitly present in the study records.
   - Never fabricate supporting evidence or alter locked / out-of-scope / faithful-translation text.
3. **Clean Drafts Stay Unchanged (No-Op Valid)**: If study records show the original draft already states findings accurately with only legitimate caveats, preserve the text unchanged and document why no deletion was warranted.
4. **Evidence-Grounded Rationale**: Every major revision MUST pair old text, revised text, and the exact study-record / editing-instruction evidence.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/analyze_defensive_hedging.py` | Scans `/input/case.json` + `/input/materials/*` (JSON/MD/TXT/DOCX), extracts ground-truth facts, protected boundaries, locked spans, and candidate redundant hedges, emitting compact `hedging_digest.md` (`<= 3 KB`). | Python 3.8+ stdlib |
| `scripts/verify_revision_boundaries.py` | Deterministically audits original vs. revised text for preserved numbers/negatives/design caveats, locked-span invariance, rationale completeness, and Harbor JSON contract validity. | Python 3.8+ stdlib |
| `references/hedging_taxonomy_and_boundaries.md` | 2x2 taxonomy separating redundant hedging vs. protected scientific boundaries + DW01/DW02 checklist. | Reference |
| `examples/self_test.py` | Zero-dependency test suite covering redundant cleanup, honest no-op, and boundary-deletion blocking. | Python 3.8+ stdlib |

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
Read `/app/work/hedge/hedging_digest.md` first (`<= 3 KB`), then inspect flagged paragraphs in `analysis.json`.

### Step 2 — Minimal Necessary Revision + Traceable Edit Log
- Delete or tighten ONLY **ungrounded** speculative confounders, strawman overclaims paired with self-denial, and stacked boilerplate hedges that contradict or needlessly obscure the study record.
- Leave protected design limits, negative results, faithful translations, and out-of-scope text verbatim.
- Write candidate revision JSON (`/app/work/hedge/revision_bundle.json`) containing `revised_text`, `evidence` (major edit explanations grounded in materials), `no_op_justified`, `status`, and `uncertainties`.
- If **DW02** (or `result.json` requested), also write `/app/output/result.json` adhering to `case_id`, `result: {"text": ...}`, `evidence`, `status`, `uncertainties`, and all declared `output_contract` fields. Write clean Markdown revision & change table to `/app/output/revised_discussion.md`.

### Step 3 — Deterministic Boundary & Contract Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_revision_boundaries.py" \
  --analysis /app/work/hedge/analysis.json \
  --revision /app/work/hedge/revision_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/hedge/verification_report.json
```
Fix EVERY reported error until `passed: true` and `error_count: 0`. If DW01, include the complete verified revised discussion plus the grounded change summary directly in the final response.
