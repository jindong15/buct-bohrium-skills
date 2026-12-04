---
name: writing-discussion-draft-guard
description: Evidence-grounded scientific discussion drafting workflow that separates established research facts, unverified outline questions, and future recommendations during initial drafting. Prevents turning unverified outline hypotheses into fabricated study limitations or stacking unsupported defensive hedging while preserving real design constraints, negative results, and exact numerical evidence.
---

# Discussion Draft Guard (`challenge-b54a152b`)

Drafts **clear, direct, publication-ready Discussion prose** from research records and collaborator outlines **without converting unverified outline questions into stated defects** or burying findings in generic hedging.

---

## Core Operating Rules (Non-Negotiable)

1. **Read Actual Records, Outline & Output Contract First**: Inspect `/input/input.json` (or `case.json`), materials, collaborator outline, `common/task-instruction.txt`, and `common/output-requirements.md`. Never fabricate numbers, mechanisms, or sample counts.
2. **Classify Every Outline Item Before Writing**:
   - `ESTABLISHED_FACT`: Supported by research records -> state directly with exact figures, comparators, and conditions.
   - `UNVERIFIED_QUESTION` (e.g., *"会不会还有别的因素?"* / *"Could X also play a role?"*): Keep framed strictly as an open hypothesis or future test — **NEVER** assert as a confirmed study defect or methodological flaw!
   - `FUTURE_RECOMMENDATION`: Keep explicitly forward-looking.
3. **Protect Real Scientific Boundaries**: Preserve non-randomized/observational design limits, negative/null results, and limitations explicitly recorded in materials.
4. **Deliver Clean Editable Discussion Text**: Output clean Discussion prose strictly matching requested style/scope — **NO appended source tables, provenance checklists, or self-evaluation commentary inside the discussion body (`正文不另附来源表或自评表`)**.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/parse_draft_brief.py` | Discovers `input.json`/`case.json`, materials, outline, and `common/output-requirements.md`; classifies outline items; extracts design/negative/numeric invariants; emits compact `draft_digest.md` (`<= 3 KB`). |
| `scripts/verify_discussion_draft.py` | Audits drafted Discussion prose for preserved facts/design limits/negative results, unverified-question leakage as defects, ungrounded boilerplate hedging, clean prose without appended self-eval tables, and contract fields. |
| `references/drafting_evidence_rules.md` | 3-bucket outline classification guide & boundary protection matrix. |
| `examples/self_test.py` | Zero-dependency test suite checking digest generation, clean draft pass, and catching outline-question-to-defect leakage & appended rubric tables. |

---

## Fast 3-Step Workflow

### Step 1 — Parse Records, Outline & Constraints (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/draft /app/output
python3 "$SKILL_DIR/scripts/parse_draft_brief.py" \
  --input-dir /input \
  --out-dir /app/work/draft
```
Read `/app/work/draft/draft_digest.md` (`<= 3 KB`) first, verifying required `output_contract` fields, word range, style, and protected boundary anchors.

### Step 2 — Draft Evidence-Bound Discussion Body
Write `/app/work/draft/draft_output.md` (clean Discussion text ONLY, honoring target word count, language, style, established facts, design limits, negative results, and framing unverified outline items strictly as open directions) plus `/app/output/result.json` if structured JSON is requested.

### Step 3 — Deterministic Guardrail Verification (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_discussion_draft.py" \
  --analysis /app/work/draft/brief_analysis.json \
  --draft /app/work/draft/draft_output.md \
  --result /app/output/result.json \
  --out /app/work/draft/verification_report.json
```
Fix all reported errors until `passed: true` and `error_count: 0`, then return the clean Discussion text in the final response.
