---
name: academic-bilingual-translator
description: Bidirectional EN<->ZH academic translation and bilingual writing workflow featuring automatic multi-format segmentation (PDF/JSON/Markdown/TXT/LaTeX), terminology & acronym locking, compact digest generation, 1-to-1 paragraph/sentence alignment, deterministic numeric/unit/scale/citation/negation/hedge back-verification, translationese guardrails, and Harbor output_contract auditing. Use for scholarly translation, bilingual manuscripts, and abstract/body EN-ZH adaptation.
---

# Academic Translation & Bilingual Writing Skill (Writing 12)

Delivers **术语稳 · 数字实 · 对得齐 · 边界清** (locked cross-section terminology, exact numbers/units/magnitudes, 1-to-1 bilingual paragraph alignment, and faithful negation/hedge boundaries) for EN→ZH and ZH→EN academic manuscripts inside Harbor's execution budget.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Direction First**: Read `/input/task.md` and `/input/case.json` completely. Identify `case_id`, translation direction (`en2zh` | `zh2en` | `bilingual`), target publication register, any supplied glossary, and EVERY required key in `output_contract`.
2. **Lock Glossary Before Drafting**: Run `bilingual_toolkit.py --mode inspect` first, inspect the compact `inspect_digest.md`, merge any input-provided glossary with top priority, and enforce ONE canonical translation per term/acronym across Abstract, Body, Captions, Tables, and Conclusions.
3. **1-to-1 Bilingual Alignment**: Map every source `para_id` 1-to-1 to its translated paragraph (`translated_text`) and preserved anchor (`page` / `paragraph_id` / `section`). Never drop, merge silently, or paraphrase away paragraphs.
4. **Zero Quantitative or Epistemic Drift**: Preserve every number, unit, range, p-value, formula/LaTeX macro (`$...$`, `\cite{}`), citation (`[1]`, `(Smith, 2020)`), Figure/Table/Eq ID, negation scope, and hedge/causality tier (`may`/`suggests` ≠ `proves`/`causes`). Handle CN↔EN magnitude shifts carefully (`1万` = `10,000` / `10^4`, `1亿` = `100 million` / `10^8`).
5. **Natural Academic Register + Honest Boundaries**: Avoid stiff word-for-word translationese; never fabricate missing source text or untraceable references. Flag ambiguous polysemy or illegible image/formula regions in `human_review_items` and `uncertainty`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/bilingual_toolkit.py` | Unified bidirectional EN↔ZH engine: `--mode inspect` (segments source, harvests acronyms/terms & protected tokens, detects translation direction, emits compact `inspect_digest.md`); `--mode verify` (validates 1-to-1 alignment, numeric/scale/citation/ref/math invariance, glossary consistency, bidirectional negation & hedge conservation, Harbor `output_contract`, and exports `/app/output/bilingual_manuscript.md`). | Stdlib + optional `pymupdf`/`pypdf` |
| `references/bilingual_alignment_and_terminology.md` | EN↔ZH terminology rules, CN↔EN number/magnitude mapping (`万`/`亿`), translationese checklist, and hedge preservation guide. | Reference |
| `examples/self_test.py` | Zero-dependency test covering EN→ZH & ZH→EN inspection, glossary locking, `万`/`10,000` magnitude matching, numeric/hedge/glossary error rejection, and Markdown/contract export. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example bilingual output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Segment Source, Harvest Glossary & Read Compact Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/bilingual /app/output
python3 "$SKILL_DIR/scripts/bilingual_toolkit.py" \
  --mode inspect \
  --input-dir /input \
  --out-dir /app/work/bilingual
```
Read `/app/work/bilingual/inspect_digest.md` first (compact overview of direction, segment count, `output_contract` keys, candidate acronyms/terms, and protected-token counts).

### Step 2 — Lock Glossary & Author Aligned Bilingual Draft
1. Finalize `/app/work/bilingual/glossary_locked.json` (`source_term`, `target_term`, `acronym`, `do_not_translate`, `notes`).
2. Translate/adapt all segments in order into `/app/work/bilingual/bilingual_aligned.json`:
   - `segments[]`: `para_id`, `section`, `location`, `source_text`, `translated_text`, `translation_notes`, `needs_human_review`.
   - `glossary[]` and `human_review_items[]`.
3. Assemble `/app/output/result.json` with `case_id`, ALL `output_contract` fields, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Back-Verification & Bilingual Export (Mandatory Gate)
```bash
python3 "$SKILL_DIR/scripts/bilingual_toolkit.py" \
  --mode verify \
  --segments /app/work/bilingual/segments.json \
  --translation /app/work/bilingual/bilingual_aligned.json \
  --glossary /app/work/bilingual/glossary_locked.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --export-md /app/output/bilingual_manuscript.md \
  --out /app/work/bilingual/fidelity_report.json
```
Fix EVERY reported error (missing `para_id`, altered number/citation/ref, glossary drift, hedge overclaim, lost negation, missing `output_contract` key) until `passed: true` and `error_count: 0`.
