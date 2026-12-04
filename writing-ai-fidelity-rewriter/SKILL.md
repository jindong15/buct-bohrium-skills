---
name: writing-ai-fidelity-rewriter
description: Fidelity-preserving surgical rewriting workflow for AI-flagged numbered passages (E01-E08/E09) inside scientific Word (.docx) manuscripts. Restructures bloated sentences into concise, domain-appropriate drop-in replacements while deterministically locking research-stage status (planned/conceptual/constructed-example vs completed), numbers, citations, comparison directions, exceptions, and read-only paragraph boundaries.
---

# Fidelity-Preserving AI Passage Rewriter (`ai-e194e609`)

Produces **drop-in replacement prose** and **per-passage fidelity checklists (`保真核对表`)** for numbered Word targets (`E01`–`E08`/`E09`), eliminating AI-style padding without distorting a single fact, number, citation, exception, or research-completion status.

---

## Core Operating Rules (Non-Negotiable)

1. **Edit ONLY Numbered Targets**: Read `/input/input.json`, Word `.docx`, and editing requirements completely. Unnumbered paragraphs are **read-only context**—NEVER edit or include them as replacements.
2. **Prevent Major Fidelity Errors (`R1 = 0, R <= 40` Hard Cap)**:
   - **Research Status Lock**: NEVER turn `planned` / `conceptual` / `unstarted` / `constructed example` / `self-report` (`拟开展`, `概念方案`, `未开展`, `构造示例`, `参与者自述`) into completed or proven findings.
   - **Quantitative & Citation Lock**: Preserve every number, unit, exception (e.g., seed-mass exception, null-model comparison), comparator direction, and citation marker (`[1]`, `(Author, Year)`).
   - **Boundary Lock**: Never turn descriptive relations into causal claims or broaden bounded observations into universal generalizations.
3. **Genuine Structural Improvement (Or Honest Keep)**: Restructure clauses, cut empty boilerplate wrappers, and make abstract claims concrete. If a target passage (e.g., C01 `E01`) is already concise and clear, **keep it verbatim and explain why** (`kept_unchanged_with_reason: true`).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/extract_rewrite_targets.py` | Pure stdlib `.docx` + `input.json` parser locating `E01`–`E09` targets & yellow-highlighted runs, locking numbers/citations/research-status tags per target, and emitting compact `rewrite_digest.md` (`<= 3 KB`). |
| `scripts/verify_fidelity_rewrites.py` | Deterministically audits drop-in rewrites & checklists for 100% target ID coverage, zero status escalation (planned->completed), zero dropped numbers/citations, unnumbered-paragraph protection, and unified outer fields. |
| `references/fidelity_rewrite_rules.md` | Hard-error prevention checklist & research-state preservation taxonomy. |
| `examples/self_test.py` | Synthesizes temporary `.docx` with `E01`–`E03` highlights in `tempfile`; verifies drop-in rewrite, honest no-op keep, and blocking of status escalation or dropped citations. |

---

## Fast 3-Step Workflow

### Step 1 — Extract Target Passages & Protected Anchors (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/rewrite /app/output
python3 "$SKILL_DIR/scripts/extract_rewrite_targets.py" \
  --input-dir /input \
  --out-dir /app/work/rewrite
```
Read `/app/work/rewrite/rewrite_digest.md` (`<= 3 KB`) first, then inspect `targets_index.json` for full passage texts & surrounding context.

### Step 2 — Draft Per-Target Replacement & Fidelity Checklist Into `/app/output/result.json`
Write `/app/output/result.json` under `case_id`, `result` (`passages[]` with `target_id`, `original_text`, `replacement_text`, `kept_unchanged_with_reason`, `fidelity_checklist`), `evidence`, `status`, and `uncertainties`. Mirror a clean copy-pasteable Markdown draft to `/app/output/rewritten_passages.md`.

### Step 3 — Deterministic Fidelity Audit Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_fidelity_rewrites.py" \
  --index /app/work/rewrite/targets_index.json \
  --result /app/output/result.json \
  --out /app/work/rewrite/verification_report.json
```
Fix all reported errors until `passed: true` and `error_count: 0`.
