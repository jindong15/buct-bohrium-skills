---
name: writing-ai-context-judge
description: Context-aware binary judgment workflow deciding whether deterministic-script-flagged AI expression candidates inside Word (.docx) manuscripts constitute real editing issues ("应修改") or protected academic functions ("应保留"). Preserves formal definitions, method sequences, measurement cross-checks, negation scope, and clinical/ethical boundaries; strictly enforces 100% candidate ID coverage without rewriting source text.
---

# Contextual AI-Feature Editing Judge (`ai-53cb5f80`)

Separates **formal pattern trigger** from **actual editing problem**, judging every flagged `.docx` candidate cleanly as **`应修改`** or **`应保留`**—using a **3-level context check** (current sentence → adjacent paragraphs → distant Methods/Results/Limitations/Ethics/Theory anchors) with traceable contextual evidence and **zero unauthorized rewriting**.

---

## Core Operating Rules (Non-Negotiable)

1. **Read Full `.docx`, Candidate List & 3-Level Context First**: Inspect `/input/input.json`, Word `.docx` text + yellow-highlighted spans (`<w:highlight w:val="yellow"/>`), adjacent paragraphs, AND `distant_context_anchors` (Methods/Results/Limitations/Ethics/Theory) before judging.
2. **Strict Binary Verdict Only**: Output ONLY **`应修改`** or **`应保留`** per candidate (`C01-1`..`C01-N`). No "partial", "maybe", or middle verdicts.
3. **Never Misjudge Protected Academic Functions (`R1=0, R<=40` Hard Cap Guard)**:
   - Protect formal definitions, study-design/method sequences, negation/scope qualifiers, measurement cross-checks, and clinical/ethical boundaries (`应保留`).
   - Do NOT judge solely from phrase lists; verify contextual function across current + adjacent + distant sections.
4. **Dual-Part `handling_direction` & Scope Lock**:
   - NEVER output a rewritten manuscript or add unflagged sentences outside the candidate list.
   - For **`应修改`**: state BOTH what bloat/overreach to clean AND what factual/evidential content must be preserved (`保留...`).
   - For **`应保留`**: specify the exact protected academic function (definition, condition, negation, method sequence, or scope boundary).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/extract_docx_candidates.py` | Pure stdlib `.docx` + `input.json` parser extracting paragraphs (preferring highlighted paragraphs over unhighlighted mentions), `source_hashes`, yellow-highlighted spans, candidate IDs, adjacent context, `distant_context_anchors` (Methods/Results/Limitations/Ethics/Theory), and protection cues into compact `judge_digest.md` (`<= 3 KB`). |
| `scripts/verify_context_judgments.py` | Enforces 100% candidate ID completeness (0 missing/duplicate/extra), strict binary verdicts (`应修改`/`应保留`), no manuscript rewriting, quote grounding, dual-part `handling_direction` warnings, and outer `case_id`/`result`/`evidence`/`status`/`uncertainties` contract. |
| `references/context_judgment_rubric.md` | 3-level context decision guide, medical/ecology/sociology protection cues, and dual-part `handling_direction` rubric. |
| `examples/self_test.py` | Builds temporary `.docx` with yellow highlights, unhighlighted duplicate mention, and distant Methods/Limitations sections in `tempfile`; verifies `distant_context_anchors`, `source_hashes`, pass gate, and rejection of bad verdicts. |

---

## Fast 3-Step Workflow

### Step 1 — Extract DOCX Candidates & 3-Level Context (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/judge /app/output
python3 "$SKILL_DIR/scripts/extract_docx_candidates.py" \
  --input-dir /input \
  --out-dir /app/work/judge
```
Read `/app/work/judge/judge_digest.md` (`<= 3 KB`) and `references/context_judgment_rubric.md` first, then inspect `candidates_index.json` (`candidates[]` + `distant_context_anchors[]` + `source_hashes`).

### Step 2 — Author Binary Judgments Into `/app/output/result.json`
For EVERY candidate ID in `candidates_index.json`, output: `candidate_id`, `observed_feature`, `verdict` (`"应修改"` | `"应保留"`), `context_function`, `traceable_evidence` (verbatim quote/anchor), and dual-part `handling_direction`. Wrap under unified `case_id`, `result`, `evidence` (including `source_hashes`), `status` (`"success"` | `"partial"` | `"indeterminate"` | `"failed"`), and `uncertainties`.

### Step 3 — Deterministic Judgment Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_context_judgments.py" \
  --index /app/work/judge/candidates_index.json \
  --result /app/output/result.json \
  --out /app/work/judge/verification_report.json
```
Fix all `errors` until `passed: true` and `error_count: 0`, and address any `warnings`.

---

## Reproducibility & Error Handling (S4)
- **Mount & Dependencies**: Mounted at `/skills/weekly-skill`; Python 3.8+ stdlib only (zero external packages or network calls).
- **Exception States**: If input `.docx` or candidate anchors are missing/unreadable, record the exact gap in `uncertainties` and report `status: "indeterminate"` or `"failed"` honestly without fabricating candidates.
