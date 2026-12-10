---
name: writing-ai-context-judge
description: Context-aware binary judgment workflow deciding whether script-flagged AI expression candidates inside Word (.docx) manuscripts constitute real editing issues ("应修改") or protected academic functions ("应保留"). Uses a 4-question contextual decision tree across sentence, adjacent, and multi-bucket distant anchors (Methods/Results/Limitations/Ethics/Theory), strictly enforcing 100% candidate ID coverage without rewriting source text.
---

# Contextual AI-Feature Editing Judge (`ai-53cb5f80` — v4)

Separates **formal pattern trigger** from **actual editing problem**, judging every flagged `.docx` candidate strictly as **`应修改`** or **`应保留`**—using **3-level + multi-bucket distant context verification** with traceable verbatim evidence and **zero unauthorized rewriting**.

---

## Core Operating Rules (Non-Negotiable)

1. **Read Contract, Candidates & Multi-Bucket Context First**: Inspect `/input/common/task-instruction.txt`, `/input/common/output-requirements.md`, `/input/input.json`, Word `.docx`, yellow-highlighted spans, adjacent paragraphs, AND multi-bucket `distant_context_anchors` (`methods`, `results`, `discussion`, `limitations`, `ethics`, `theory_proposition`).
2. **Strict Binary Verdict Only**: Output ONLY **`应修改`** or **`应保留`** per candidate (`C01-1`..`C01-N`). Zero "partial", "maybe", or middle verdicts.
3. **4-Question Context Decision Tree (`R1 = 50 pts`, Prevent `R <= 40` Misjudgment)**:
   - **Q1 (Semantic Load Test)**: Would deleting/weakening the expression remove a formal definition, inclusion/exclusion/clinical/ethical boundary, ordered method step, negation/scope qualifier, or measurement cross-check? → **`应保留`**.
   - **Q2 (Over-Extrapolation / Unfounded Prescription Test)**: Does it jump from observational/correlational results to universal claims or management/policy mandates (`管理处方`, `应当立即推广`) unsupported by Methods/Results/Limitations? → **`应修改`**.
   - **Q3 (Empty Wrapper Test)**: Is it pure rhetorical filler (`值得注意的是`, `显而易见`, empty triple parallelism, degree inflation) whose removal leaves all facts, conditions, and logic intact? → **`应修改`**.
   - **Q4 (Distant Cross-Section Check)**: Verify `distant_context_anchors` across `Limitations`, `Ethics`, `Methods`, and `Theory` before locking any verdict.
4. **Dual-Part `handling_direction` & No Rewrite**: Never output a rewritten manuscript or add unflagged sentences. For **`应修改`**, specify BOTH what bloat/overreach to trim AND what facts/scope to preserve (`保留...`); for **`应保留`**, name the protected academic function.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/extract_docx_candidates.py` | Pure stdlib `.docx` + `input.json`/`common/` parser extracting yellow highlights (body over summary tables), `output_contract_excerpt`, `source_hashes`, protection cues, and multi-bucket `distant_context_anchors` (`methods`/`results`/`discussion`/`limitations`/`ethics`/`theory_proposition`) into `judge_digest.md` (`<= 3 KB`). |
| `scripts/verify_context_judgments.py` | Enforces 100% candidate ID completeness, strict binary verdicts (`应修改`/`应保留`), no manuscript rewriting, quote grounding, dual-part `handling_direction` warnings, and unified outer fields. |
| `references/context_judgment_rubric.md` | 4-question decision guide, domain protection cues, and dual-part `handling_direction` rubric. |
| `examples/self_test.py` | Zero-dependency test verifying multi-bucket distant anchor coverage (even with >15 early Methods paragraphs), pass gate, and invalid-verdict rejection. |

---

## Fast 3-Step Workflow

### Step 1 — Extract DOCX Candidates & Multi-Bucket Context (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/judge /app/output
python3 "$SKILL_DIR/scripts/extract_docx_candidates.py" \
  --input-dir /input \
  --out-dir /app/work/judge
```
Read `/app/work/judge/judge_digest.md` (`<= 3 KB`) and `references/context_judgment_rubric.md`, then inspect `candidates_index.json` (`candidates[]`, `distant_context_anchors[]`, `output_contract_excerpt`, `source_hashes`).

### Step 2 — Author Binary Judgments Into `/app/output/result.json`
For EVERY candidate ID, output: `candidate_id`, `observed_feature`, `verdict` (`"应修改"` | `"应保留"`), `context_function`, `traceable_evidence` (verbatim quote/anchor), and dual-part `handling_direction`, under unified `case_id`, `result`, `evidence` (with `source_hashes` & model/seed metadata), `status`, and `uncertainties`.

### Step 3 — Deterministic Judgment Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_context_judgments.py" \
  --index /app/work/judge/candidates_index.json \
  --result /app/output/result.json \
  --out /app/work/judge/verification_report.json
```
Fix all `errors` (`passed: true`, `error_count: 0`) and review `warnings`.

---

## Configurability (S3) & Reproducibility (S4)
- **Configurability (S3)**: Handles discipline context (medical review, ecology, sociology), author scope, and `common/output-requirements.md`.
- **Reproducibility (S4)**: Mounted at `/skills/weekly-skill`; Python 3.8+ stdlib only; record `source_hashes`, model/random-seed settings, and honest exception states (`success`/`partial`/`indeterminate`/`failed`).
