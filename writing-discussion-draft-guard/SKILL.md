---
name: writing-discussion-draft-guard
description: Evidence-grounded scientific discussion drafting workflow that separates established research facts, unverified outline questions, and future recommendations during initial drafting. Prevents turning unverified outline hypotheses into fabricated study limitations or stacking unsupported defensive hedging while preserving real design constraints, negative results, and exact numerical evidence.
---

# Discussion Draft Guard (`challenge-b54a152b`)

Drafts **clear, direct, publication-ready Discussion prose** from research records and collaborator outlines—keeping verified findings prominent, preserving real design boundaries and negative results, and **never turning unverified outline questions into confirmed study defects**.

---

## Core Operating Rules (Non-Negotiable)

1. **Read All Records, Outline & Contract First**: Inspect `/input/input.json` (or `case.json`), materials, collaborator outline, `common/task-instruction.txt`, and `common/output-requirements.md`. Never fabricate numbers, mechanisms, sample sizes, or unverified limitations.
2. **3-Bucket Outline Triage Before Drafting**:
   - `ESTABLISHED_FACT`: Grounded in study records -> state directly and clearly with exact figures, comparators, conditions, and p-values (no timid throat-clearing).
   - `UNVERIFIED_QUESTION` (*"会不会还有别的因素?"* / *"Could X also play a role?"*): Keep framed strictly as an **open follow-up hypothesis** (*"remains to be tested"*, *"后续实验可进一步核实"*). **NEVER** write as a confirmed study defect (*"本研究存在……缺陷"*).
   - `FUTURE_RECOMMENDATION`: Keep explicitly forward-looking without diluting established results.
3. **Preserve Real Scientific Boundaries**: Keep non-randomized/observational design limits, negative/null results, and limitations explicitly recorded in the materials intact (faithful paraphrasing allowed).
4. **Clean Editable Prose & Exact Contract**:
   - Match `/input/common/output-requirements.md`, requested language, style, and target word range strictly.
   - Deliver **clean Discussion prose ONLY** in the discussion body—**NO appended source tables, provenance logs, or self-evaluation commentary (`正文不另附来源表或自评表`)**.
   - Write `/app/output/result.json` strictly matching `/input/common/output-requirements.md` whenever a JSON contract is declared; otherwise deliver the clean Discussion prose directly.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/parse_draft_brief.py` | Discovers `input.json`/`case.json`, materials (including `.docx` tables), outline, and `common/output-requirements.md`; classifies outline items; extracts design/negative/numeric invariants; emits compact `draft_digest.md` (`<= 3 KB`). |
| `scripts/verify_discussion_draft.py` | Audits drafted Discussion prose for preserved design limits/negative results (supporting faithful paraphrasing), unverified-question leakage as defects, ungrounded boilerplate, clean prose without appended meta tables, and contract fields. |
| `references/drafting_evidence_rules.md` | 3-bucket outline classification guide, Before -> After contrastive drafting examples, and boundary protection matrix. |
| `examples/self_test.py` | Zero-dependency test suite verifying digest generation, clean paraphrased draft pass, and catching outline-question-to-defect leakage & appended rubric tables. |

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
Read `/app/work/draft/draft_digest.md` (`<= 3 KB`) and `references/drafting_evidence_rules.md` first, verifying required `output_contract` fields, word range, style, and protected boundary anchors.

### Step 2 — Draft Evidence-Bound Discussion Body
Write `/app/work/draft/draft_output.md` (clean Discussion text ONLY—no appended source/self-eval tables) obeying target word count, language, style, established facts, design limits, negative results, and open framing for unverified outline items. If a structured JSON contract is declared in `/input`, write `/app/output/result.json` conforming strictly to `/input/common/output-requirements.md`.

### Step 3 — Deterministic Guardrail Verification (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_discussion_draft.py" \
  --analysis /app/work/draft/brief_analysis.json \
  --draft /app/work/draft/draft_output.md \
  --result /app/output/result.json \
  --out /app/work/draft/verification_report.json
```
Fix all reported `errors` until `passed: true` and `error_count: 0`, inspect any `warnings`, then return the clean Discussion text in the final response.
