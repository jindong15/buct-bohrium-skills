---
name: writing-ai-fidelity-rewriter
description: Fidelity-preserving surgical rewriting workflow for AI-flagged numbered passages (E01-E08/E09) inside scientific Word (.docx) manuscripts. Restructures bloated sentences and enumerated AI wrappers into concise, domain-appropriate drop-in replacements while deterministically locking research-stage status (planned/conceptual/constructed-example/self-report vs completed), substantive numbers, multi-author EN/ZH citations, exceptions, comparison directions, causal boundaries, and read-only paragraph boundaries.
---

# Fidelity-Preserving AI Passage Rewriter (`ai-e194e609` — v4)

Produces **clean drop-in replacement prose** and **structured per-passage fidelity checklists (`保真核对表`)** for numbered Word targets (`E01`–`E08`/`E09`), eliminating AI-style padding through genuine syntactic restructuring without distorting a single fact, number, citation, exception, attribution, or research-completion status.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Numbered Targets First**: Read `/input/common/task-instruction.txt`, `/input/common/output-requirements.md` (if present), `/input/input.json` (or `case.json`), and the Word `.docx` completely. Edit **ONLY numbered targets** (`E01`–`E08`/`E09`); unnumbered paragraphs are read-only context.
2. **Prevent Major Fidelity Errors (`R1 = 0, R <= 40` Hard Cap)**:
   - **Research Status Lock**: NEVER turn `planned` / `conceptual` / `unstarted` / `constructed example` / `self-report` (`拟开展`, `概念方案`, `未开展`, `待冻结`, `构造示例`, `自述`) into completed or proven findings.
   - **Quantitative, Exception & Citation Lock**: Preserve every substantive number, unit, exception (e.g., seed-mass exception, null-model comparison), comparator direction, and EN/ZH citation marker (`[1]`, `(Smith & Lee, 2020; Chen et al., 2021a)`, `（张三等，2020）`).
   - **Causal & Scope Lock**: Never turn descriptive/correlational relations into causal claims, merge self-reports into observed transcripts, or broaden bounded observations into universal generalizations.
3. **Genuine Structural Improvement (R3, zh & en) — Or Honest Keep**:
   - Diagnose `problem_diagnosed` and preserve `paragraph_function` (distinguishing empty repetition from necessary recurrence).
   - De-nominalize passive wrappers (`进行了……的分析`, `conducted an investigation into`), strip throat-clearing openers (`值得注意的是`, `显而易见`, `It is worth noting`, `Moreover, it is important`) and stacked `不仅…而且…从而…` / trend restatements, and convert mechanical enumerated lists (`1)... 2)...`) into direct `Proposition + Condition/Exception + Citation` prose matching manuscript language (`zh`/`en`) and genre.
   - If a target passage (e.g., C01 `E01`) is already clear and concise, **keep it verbatim** (`kept_unchanged_with_reason: true` with explicit `keep_reason`).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/extract_rewrite_targets.py` | Pure stdlib `.docx` (body + tables) & `input.json`/`common/` parser extracting `E01`–`E09`, `output_contract_excerpt`, `source_hashes`, `protected_substantive_numbers` vs `list_or_small_numbers`, multi-author citations, exceptions, comparators, attributions, `ai_bloat_cues`, and `rewrite_digest.md` (`<= 3 KB`). |
| `scripts/verify_fidelity_rewrites.py` | Audits 100% target ID coverage, substantive numbers, EN/ZH citations, unambiguous status escalation (`planned` -> `completed`), unnumbered-paragraph protection, unified outer fields, plus non-blocking heuristic warnings (`small/list numbers`, causal drift, residual bloat). |
| `references/fidelity_rewrite_rules.md` | Hard-error prevention table, zh/en Before/After structural rewrite paradigms, and 4-part `fidelity_checklist` schema. |
| `examples/self_test.py` | Zero-dependency self-test verifying enumerated-list cleanup, multi-author citation lock, residual bloat warning, and hard-error blocking. |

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
Read `/app/work/rewrite/rewrite_digest.md` (`<= 3 KB`) and `references/fidelity_rewrite_rules.md`, then inspect `targets_index.json` for full target passages, `output_contract_excerpt`, `source_hashes`, and surrounding read-only context.

### Step 2 — Draft Per-Target Replacements & Fidelity Checklists (`/app/output/result.json`)
Populate `/app/output/result.json` adhering to `output-requirements.md` and unified fields:
- `case_id` (matching `targets_index.json`)
- `result`: `{"passages": [{"target_id", "problem_diagnosed", "paragraph_function", "original_text", "replacement_text", "kept_unchanged_with_reason", "keep_reason", "improvement_note", "fidelity_checklist": {"research_status_preserved", "numbers_and_exceptions_preserved", "citations_and_comparators_preserved", "claim_strength_and_scope_preserved"}}]}`
- `evidence`: input filenames, SHA-256 `source_hashes`, anchor locations, determinism/model settings, and audit summary
- `status`: `"success"` | `"partial"` | `"indeterminate"` | `"failed"`
- `uncertainties`: missing materials, ambiguous highlights, or scope boundaries
Mirror a clean copy-pasteable draft + checklist table to `/app/output/rewritten_passages.md`.

### Step 3 — Deterministic Fidelity Audit Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_fidelity_rewrites.py" \
  --index /app/work/rewrite/targets_index.json \
  --result /app/output/result.json \
  --out /app/work/rewrite/verification_report.json
```
Resolve every `error` (`passed: true`, `error_count: 0`) and review any `warnings` before finalizing.

---

## Configurability (S3) & Reproducibility (S4)
- **Configurability (S3)**: Adapts automatically to `zh`/`en` targets, genre, locked paragraphs, and `/input/common/output-requirements.md` + `/input/input.json` author constraints.
- **Reproducibility & Determinism (S4)**: Mounted at `/skills/weekly-skill`; Python 3.8+ stdlib only (zero network/external deps); log model tag, temperature/random seed (when supported), `source_hashes`, and exception states honestly without fabricating missing data.
