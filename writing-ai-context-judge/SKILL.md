---
name: writing-ai-context-judge
description: Context-aware binary judgment workflow deciding whether deterministic-script-flagged AI expression candidates inside Word (.docx) manuscripts constitute real editing issues ("应修改") or protected academic functions ("应保留"). Preserves formal definitions, method sequences, measurement cross-checks, negation scope, and clinical/ethical boundaries; strictly enforces 100% candidate ID coverage without rewriting source text.
---

# Contextual AI-Feature Editing Judge (`ai-53cb5f80`)

Separates **formal pattern trigger** from **actual editing problem**, judging every flagged `.docx` candidate cleanly as **`应修改`** or **`应保留`**—with traceable contextual evidence and **zero unauthorized rewriting**.

---

## Core Operating Rules (Non-Negotiable)

1. **Read Full `.docx`, Candidate List & Context First**: Inspect `/input/input.json`, Word `.docx` text + yellow-highlighted spans (`<w:highlight w:val="yellow"/>`), and surrounding Results/Discussion/Limitations before judging.
2. **Strict Binary Verdict Only**: Output ONLY **`应修改`** or **`应保留`** per candidate (`C01-1`..`C01-N`). No "partial", "maybe", or middle verdicts.
3. **Never Misjudge Protected Academic Functions (`R <= 40` Hard Cap Guard)**:
   - Protect formal definitions, study-design/method sequences, negation/scope qualifiers, measurement cross-checks, and clinical/ethical boundaries (`应保留`).
   - Do NOT judge solely from phrase lists; verify contextual function in current + adjacent paragraphs (and distant sections for long papers).
4. **Never Rewrite Source & Never Expand Scope**: Output structured candidate judgments + traceable evidence + handling direction—NEVER output a rewritten manuscript or add unflagged sentences outside the candidate list.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/extract_docx_candidates.py` | Pure stdlib `.docx` + `input.json` parser extracting paragraphs, yellow-highlighted spans, candidate IDs, adjacent/section context, and pre-tagged protection cues into compact `judge_digest.md` (`<= 3 KB`). |
| `scripts/verify_context_judgments.py` | Enforces 100% candidate ID completeness (0 missing/duplicate/extra), strict binary verdicts (`应修改`/`应保留`), no manuscript rewriting, quote grounding, handling-direction completeness, and outer `case_id`/`result`/`evidence`/`status`/`uncertainties` contract. |
| `references/context_judgment_rubric.md` | Contextual protection vs. real-AI-bloat decision table. |
| `examples/self_test.py` | Builds temporary `.docx` with yellow highlights in `tempfile`; verifies candidate extraction, pass gate, and rejection of missing IDs, non-binary verdicts, or out-of-list expansion. |

---

## Fast 3-Step Workflow

### Step 1 — Extract DOCX Candidates & Context (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/judge /app/output
python3 "$SKILL_DIR/scripts/extract_docx_candidates.py" \
  --input-dir /input \
  --out-dir /app/work/judge
```
Read `/app/work/judge/judge_digest.md` (`<= 3 KB`) first, then inspect `candidates_index.json` for full paragraph context around each candidate.

### Step 2 — Author Binary Judgments Into `/app/output/result.json`
For EVERY candidate ID in `candidates_index.json`, output: `candidate_id`, `observed_feature`, `verdict` (`"应修改"` | `"应保留"`), `context_function`, `traceable_evidence` (verbatim quote/anchor), and `handling_direction` (what to clean + keep intact vs. what function to protect). Wrap under unified `case_id`, `result`, `evidence`, `status`, `uncertainties`.

### Step 3 — Deterministic Judgment Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_context_judgments.py" \
  --index /app/work/judge/candidates_index.json \
  --result /app/output/result.json \
  --out /app/work/judge/verification_report.json
```
Fix all errors until `passed: true` and `error_count: 0`.
