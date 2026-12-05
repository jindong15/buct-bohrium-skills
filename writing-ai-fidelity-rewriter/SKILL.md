---
name: writing-ai-fidelity-rewriter
description: Fidelity-preserving surgical rewriting workflow for AI-flagged numbered passages (E01-E08/E09) inside scientific Word (.docx) manuscripts. Restructures bloated sentences into concise, domain-appropriate drop-in replacements while deterministically locking research-stage status (planned/conceptual/constructed-example/self-report vs completed), numbers, exceptions, citations, comparison directions, causal boundaries, and read-only paragraph boundaries.
---

# Fidelity-Preserving AI Passage Rewriter (`ai-e194e609`)

Produces **drop-in replacement prose** and **structured per-passage fidelity checklists (`保真核对表`)** for numbered Word targets (`E01`–`E08`/`E09`), eliminating AI-style padding through genuine syntactic restructuring without distorting a single fact, number, citation, exception, attribution, or research-completion status.

---

## Core Operating Rules (Non-Negotiable)

1. **Edit ONLY Numbered Targets**: Read `/input/input.json` (or `case.json`), Word `.docx`, and editing requirements completely. Unnumbered paragraphs are **read-only context**—NEVER edit or include them in `passages[]`.
2. **Prevent Major Fidelity Errors (`R1 = 0, R <= 40` Hard Cap)**:
   - **Research Status Lock**: NEVER turn `planned` / `conceptual` / `unstarted` / `constructed example` / `self-report` (`拟开展`, `概念方案`, `未开展`, `待冻结`, `构造示例`, `自述`) into completed or proven findings.
   - **Quantitative, Exception & Citation Lock**: Preserve every number, unit, exception (e.g., seed-mass exception, null-model comparison), comparator direction, and citation marker (`[1]`, `(Author, Year)`).
   - **Causal & Scope Lock**: Never turn descriptive/correlational relations into causal claims, merge self-reports into observed transcripts, or broaden bounded observations into universal generalizations.
3. **Genuine Structural Improvement (Or Honest Keep)**:
   - Strip empty openers, de-nominalize passive wrappers, and merge repetitive clauses into direct `Proposition + Condition/Exception + Citation` prose matching the manuscript's language (`zh` or `en`) and genre.
   - If a target passage (e.g., C01 `E01`) is already concise and clear, **keep it verbatim** (`kept_unchanged_with_reason: true` with explicit `keep_reason`).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/extract_rewrite_targets.py` | Pure stdlib `.docx` + `input.json` parser locating `E01`–`E09` targets (including tables) & yellow-highlighted runs, locking numbers/citations/exceptions/comparators/attributions/research-status tags per target, and emitting compact `rewrite_digest.md` (`<= 3 KB`). |
| `scripts/verify_fidelity_rewrites.py` | Deterministically audits drop-in rewrites & checklists for 100% target ID coverage, zero status or causal escalation, zero dropped numbers/citations/exceptions, language match, unnumbered-paragraph protection, and unified outer fields. |
| `references/fidelity_rewrite_rules.md` | Hard-error prevention table, concrete Before/After structural rewrite paradigms, and 4-part `fidelity_checklist` schema. |
| `examples/self_test.py` | Synthesizes temporary `.docx` with `E01`–`E03` highlights in `tempfile`; verifies drop-in rewrite, honest no-op keep, and blocking of status escalation, causal escalation, or dropped citations/exceptions. |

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
Read `/app/work/rewrite/rewrite_digest.md` (`<= 3 KB`) and `references/fidelity_rewrite_rules.md` first, then inspect `targets_index.json` for full passage texts & surrounding read-only context.

### Step 2 — Draft Per-Target Replacement & Structured Fidelity Checklist Into `/app/output/result.json`
Write `/app/output/result.json` with unified outer fields:
- `case_id` (matching `targets_index.json`),
- `result`: `{"passages": [{"target_id", "original_text", "replacement_text", "kept_unchanged_with_reason", "keep_reason", "improvement_note", "fidelity_checklist": {"research_status_preserved", "numbers_and_exceptions_preserved", "citations_and_comparators_preserved", "claim_strength_and_scope_preserved"}}]}`
- `evidence`: source file names, target anchor locations, and edit rationale,
- `status`: `"success"` | `"partial"` | `"failed"` | `"indeterminate"` (plus reason if not `"success"`),
- `uncertainties`: any missing materials, ambiguous highlights, or scope boundaries.

Mirror a clean copy-pasteable Markdown draft + checklist table to `/app/output/rewritten_passages.md`.

### Step 3 — Deterministic Fidelity Audit Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_fidelity_rewrites.py" \
  --index /app/work/rewrite/targets_index.json \
  --result /app/output/result.json \
  --out /app/work/rewrite/verification_report.json
```
Fix all reported errors until `passed: true` and `error_count: 0`. If an input file is missing or unreadable, report `"status": "indeterminate"` or `"failed"` honestly in `result.json` and `uncertainties` without fabricating passages.
