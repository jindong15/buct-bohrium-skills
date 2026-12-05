---
name: writing-ai-fidelity-rewriter
description: Fidelity-preserving surgical rewriting workflow for AI-flagged numbered passages (E01-E08/E09) inside scientific Word (.docx) manuscripts. Restructures bloated sentences into concise, domain-appropriate drop-in replacements while deterministically locking research-stage status (planned/conceptual/constructed-example/self-report vs completed), numbers, exceptions, citations, comparison directions, causal boundaries, and read-only paragraph boundaries.
---

# Fidelity-Preserving AI Passage Rewriter (`ai-e194e609`)

Produces **clean drop-in replacement prose** and **structured per-passage fidelity checklists (`保真核对表`)** for numbered Word targets (`E01`–`E08`/`E09`), eliminating AI-style padding through genuine syntactic restructuring without distorting a single fact, number, citation, exception, attribution, or research-completion status.

---

## Core Operating Rules (Non-Negotiable)

1. **Edit ONLY Numbered Targets**: Read `/input/input.json` (or `case.json`), Word `.docx`, and editing requirements completely. Unnumbered paragraphs are **read-only context**—NEVER edit or include them in `passages[]`.
2. **Prevent Major Fidelity Errors (`R1 = 0, R <= 40` Hard Cap)**:
   - **Research Status Lock**: NEVER turn `planned` / `conceptual` / `unstarted` / `constructed example` / `self-report` (`拟开展`, `概念方案`, `未开展`, `待冻结`, `构造示例`, `自述`) into completed or proven findings.
   - **Quantitative, Exception & Citation Lock**: Preserve every number, unit, exception (e.g., seed-mass exception, null-model comparison), comparator direction, and citation marker (`[1]`, `(Author, Year)`).
   - **Causal & Scope Lock**: Never turn descriptive/correlational relations into causal claims, merge self-reports into observed transcripts, or broaden bounded observations into universal generalizations.
3. **Genuine Structural Improvement (Or Honest Keep)**:
   - Diagnose `problem_diagnosed` (AI padding, tautology, passive wrapper) and protect `paragraph_function` (distinguishing redundant repetition from necessary recurrence).
   - Strip empty openers and de-nominalize wrappers into direct `Proposition + Condition/Exception + Citation` prose matching the manuscript's language (`zh` or `en`) and genre, omitting stray `[E01]` prefix tags unless required by the original target format.
   - If a target passage (e.g., C01 `E01`) is already concise and clear, **keep it verbatim** (`kept_unchanged_with_reason: true` with explicit `keep_reason`).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/extract_rewrite_targets.py` | Pure stdlib `.docx` + `input.json` parser locating `E01`–`E09` targets (preferring highlighted body paragraphs, falling back to tables, and recording SHA-256 `source_hashes`), locking numbers/citations/exceptions/comparators/attributions/research-status tags, and emitting `rewrite_digest.md` (`<= 3 KB`). |
| `scripts/verify_fidelity_rewrites.py` | Deterministically audits drop-in rewrites & checklists for 100% target ID coverage, zero status escalation, zero dropped numbers/citations, unnumbered-paragraph protection, and unified outer fields, with non-blocking heuristic warnings. |
| `references/fidelity_rewrite_rules.md` | Hard-error prevention table, concrete Before/After structural rewrite paradigms, and 4-part `fidelity_checklist` schema. |
| `examples/self_test.py` | Zero-dependency self-test synthesizing `.docx` in `tempfile`; verifies duplicate-ID deduplication, contrast-wrapper cleanup, honest no-op keep, and hard-error blocking. |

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
Read `/app/work/rewrite/rewrite_digest.md` (`<= 3 KB`) and `references/fidelity_rewrite_rules.md` first, then inspect `targets_index.json` for full passage texts, `source_hashes`, & surrounding read-only context.

### Step 2 — Draft Per-Target Replacement & Structured Fidelity Checklist Into `/app/output/result.json`
Write `/app/output/result.json` with unified outer fields:
- `case_id` (matching `targets_index.json`),
- `result`: `{"passages": [{"target_id", "problem_diagnosed", "paragraph_function", "original_text", "replacement_text", "kept_unchanged_with_reason", "keep_reason", "improvement_note", "fidelity_checklist": {"research_status_preserved", "numbers_and_exceptions_preserved", "citations_and_comparators_preserved", "claim_strength_and_scope_preserved"}}]}`
- `evidence`: input file names, SHA-256 `source_hashes` from `targets_index.json`, target anchor locations, and verification summary,
- `status`: `"success"` | `"partial"` | `"indeterminate"` | `"failed"` (with explicit reason if not `"success"`),
- `uncertainties`: any missing materials, ambiguous highlights, or scope boundaries.

Mirror a clean copy-pasteable Markdown draft + checklist table to `/app/output/rewritten_passages.md`.

### Step 3 — Deterministic Fidelity Audit Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_fidelity_rewrites.py" \
  --index /app/work/rewrite/targets_index.json \
  --result /app/output/result.json \
  --out /app/work/rewrite/verification_report.json
```
Fix all reported `errors` until `passed: true` and `error_count: 0`; review any `warnings` manually before finalizing.

---

## Reproducibility & Error Handling (S4)
- **Mount & Dependencies**: Installed at `/skills/weekly-skill`; uses Python 3.8+ standard library only (zero external packages or network calls).
- **Traceability**: Always link `evidence` back to `targets_index.json` `source_hashes` and `verification_report.json`.
- **Exception States**: If `/input` lacks a readable `.docx`, has missing/corrupted highlights, or encounters unresolvable ambiguity, record the exact missing resource in `uncertainties` and set `status` to `"partial"`, `"indeterminate"`, or `"failed"` honestly without fabricating passages.
