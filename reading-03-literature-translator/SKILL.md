---
name: literature-translator
description: Glossary-locked, paragraph-aligned scientific literature translation workflow with automated source segmentation (PDF/JSON/Markdown/TXT), terminology & acronym extraction, protected token anchoring (numbers, units, formulas, citations, figure/table IDs), negation/hedge fidelity auditing, and Harbor output_contract validation. Use for high-accuracy bilingual scientific paper translation with verifiable paragraph alignment.
---

# Literature Translator Skill (Reading 03)

A deterministic, glossary-enforced scientific translation pipeline built to solve the four core failure modes of baseline agents: **terminology drift**, **dropped/misaligned paragraphs across long papers**, **corrupted numbers/units/formulas/citations/negations**, and **unverifiable translations**.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Source First**: Read `/input/task.md` and `/input/case.json` completely before translating. Identify `case_id`, target language, requested sections/paragraphs, any provided glossary, and every required key in `output_contract`.
2. **Lock the Glossary Before Translating**: Extract or ingest the full-paper terminology table FIRST, decide one canonical translation per term, and enforce it uniformly across Title, Abstract, Body, Captions, Tables, and Conclusions.
3. **1-to-1 Paragraph Alignment**: Every source paragraph `para_id` MUST map cleanly to its translated paragraph with preserved sentence boundaries and source anchor (`page`/`section`/`para_id`). Never drop, merge silently, or summarize paragraphs.
4. **Zero Distortion of Quantitative & Logical Tokens**: Preserve every number, range, unit, p-value, confidence interval, formula/symbol, citation marker (`[1]`, `(Smith, 2020)`), Figure/Table ID, negation (`not`, `no significant`, `never`), and hedge strength (`may`, `suggests`, `likely` ≠ `proves`).
5. **Honest Boundary Flagging**: Mark illegible scans, image-embedded tables/formulas, or genuinely ambiguous terms explicitly in `human_review_items` and `uncertainty`—never fabricate missing text.
6. **Budget Discipline**: Complete segmentation + glossary lock in calls 1–3; save an early valid checkpoint of `/app/output/result.json` by ~50% budget; run deterministic back-verification before finishing.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/segment_and_glossary.py` | Ingests PDF/JSON/Markdown/TXT in `/input/`, segments into numbered paragraphs (`para_id`), extracts candidate terms/acronyms (`Full Name (ACR)`), protected tokens (numbers, units, citations, Fig/Table refs, formulas), and outputs `segments.json` + `glossary_draft.json`. | Stdlib + optional `pymupdf`/`pypdf` |
| `scripts/verify_translation_fidelity.py` | Deterministically audits bilingual alignment (0 dropped/duplicate `para_id`), glossary consistency across all paragraphs, numeric/citation/figure/table preservation, negation & hedge retention, and Harbor `output_contract` + `case_id` + `status`/`sources`/`uncertainty`/`change_records`. | Python 3.8+ stdlib |
| `references/translation_rubric_and_glossary_spec.md` | Glossary schema, bilingual alignment conventions, negation/hedge preservation rules, and exception handling. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative input, commands, and clearly labeled example output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end verification suite testing segmentation, glossary locking, numeric/negation drift detection, and contract validation. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Inspect Digest & Segment Source Document (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/trans /app/output
python3 "$SKILL_DIR/scripts/segment_and_glossary.py" \
  --input-dir /input \
  --out-dir /app/work/trans
```
Read `/app/work/trans/translation_digest.md` FIRST (~1.5–3 KB) instead of dumping giant raw JSON:
- Verify total paragraph count, section map (`P0001..Pxxxx`), target language, `output_contract` fields, any scanned/encrypted warnings, and inherited `input_provided` glossary terms.
- Read `/app/work/trans/segments.json` and `glossary_draft.json` only in structured batches.

### Step 2 — Finalize Locked Glossary (`/app/work/trans/glossary_locked.json`)
Assign one unambiguous target translation for every recurring domain term and acronym (e.g., `"rylenecarboximide (RI)" -> "轮烯羧酰亚胺（RI）"`), specifying:
- `source_term`, `target_term`, `acronym` (keep standard international acronyms in parentheses on first occurrence), `do_not_translate` (bool for chemical codes/model names), and `notes`.

### Step 3 — Segmented Context-Aware Translation
Translate paragraphs in ordered batches (e.g., 8–15 paragraphs per batch), carrying the locked glossary and previous paragraph's closing sentence for cross-page/cross-column coherence:
- Output `/app/work/trans/bilingual_aligned.json` containing `segments[]` with exact `para_id`, `section`, `location` (`page` or `paragraph_id`), `source_text`, `translated_text`, `translation_notes` (rationale for tricky terms/syntax), and `needs_human_review` (bool + reason).
- Also write a clean human-readable `/app/output/bilingual_translation.md` with paragraph anchors `[para_id | location]`.

### Step 4 — Deterministic Back-Verification Gate (Mandatory)
Assemble `/app/output/result.json` covering **all fields declared in `/input/case.json`'s `output_contract`** plus `case_id`, `status`, `sources`, `uncertainty`, `change_records`, `glossary`, and `aligned_segments`, then run:
```bash
python3 "$SKILL_DIR/scripts/verify_translation_fidelity.py" \
  --segments /app/work/trans/segments.json \
  --translation /app/work/trans/bilingual_aligned.json \
  --glossary /app/work/trans/glossary_locked.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/trans/fidelity_report.json
```
- Fix EVERY reported error: missing paragraphs, dropped/altered numbers or citations, inconsistent glossary translations, lost negations, or missing `output_contract` keys.
- Re-run until `passed: true` and `error_count: 0`.

---

## Exception & Boundary Handling
- **Scanned/Encrypted PDF**: If `segment_and_glossary.py` flags missing text layer or encryption, do not invent translations; render/OCR if tools allow, otherwise return honest `status: "partial"` or `"refused"` with exact page anchors.
- **Image-Only Tables / Unreadable Formulas**: Preserve original equation/figure labels (`Eq. (1)`, `Fig. 2`) verbatim and log `[IMAGE/FORMULA_NOT_IN_TEXT_LAYER]` in `uncertainty`.
- **Untranslatable / Ambiguous Polysemy**: Keep original term in parentheses beside the best context-grounded rendering and add to `human_review_items[]`.
