---
name: literature-structured-notes
description: Section-aligned scientific paper summarization, standardized comparable paper cards, searchable knowledge-point extraction with alias/acronym normalization, fine-grained verbatim source back-linking, machine-verifiable vs human-confirmation separation, and Harbor output_contract validation. Use whenever converting papers into structured, traceable, reusable research notes.
---

# Literature Structured Notes Skill (Reading 10)

Transforms real scientific papers into **section-aligned summaries**, **standardized paper cards**, and **searchable knowledge-point notes** where every claim, number, condition, and limitation traces verbatim back to its source section and paragraph/page.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Structure First**: Read `/input/task.md` and `/input/case.json` completely; match every exact key in `output_contract` plus `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.
2. **Follow the Paper's Own Skeleton**: Run `scripts/index_paper_structure.py` FIRST so section summaries strictly follow the paper's actual section sequence and logical transitions rather than forcing a generic template.
3. **Preserve Preconditions & Limitations**: Every main finding MUST record the experimental/data conditions under which it holds (dataset, sample size, temperature/regime, baseline) and any stated limitations or failure boundaries.
4. **Fine-Grained Verbatim Back-Links**: Every card field, section summary claim, and knowledge-point entry MUST carry `{section, location (paragraph_id or page), quote}` verified against `paper_index.json`. Never fabricate page numbers when input is JATS/JSON without PDF pages.
5. **Explicit Verification Boundary**: Separate `machine_verifiable` fields (verbatim numbers, dataset names, equations, citations) from `human_confirmation_items` (author interpretation, implicit scope, conflicting claims) and mark genuinely missing fields as `"unreported"`.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/index_paper_structure.py` | Ingests PDF/JSON/Markdown/TXT from `/input/` into `paper_index.json` (ordered sections, paragraph anchors, figure/table mentions, acronym definitions) + compact `paper_outline.md`. | Stdlib + optional `pymupdf`/`pypdf` |
| `scripts/verify_notes_grounding.py` | Deterministically validates section-order alignment, verbatim quote grounding against `paper_index.json`, alias deduplication, `machine_verifiable` vs `human_confirmation` separation, no fabricated PDF pages, and Harbor `output_contract` compliance; also renders clean reusable `/app/output/structured_notes.md`. | Python 3.8+ stdlib |
| `references/paper_card_and_note_schema.md` | Field dictionary for paper cards, section summaries, searchable knowledge points, and anchor specification. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative input, commands, and clearly labeled example note output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test suite verifying indexing, section alignment, verbatim back-linking, fabricated-quote rejection, and Markdown export. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Index Actual Paper Structure (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/notes /app/output
python3 "$SKILL_DIR/scripts/index_paper_structure.py" \
  --input-dir /input \
  --out-dir /app/work/notes
```
Read `/app/work/notes/paper_outline.md` and `/app/work/notes/paper_index.json` to inspect the exact section order, paragraph IDs/pages, `has_pdf_pages`, and detected acronyms.

### Step 2 — Author Grounded Structured Notes (`/app/work/notes/notes_bundle.json`)
Following `references/paper_card_and_note_schema.md`, construct:
1. **`paper_card`**: standardized comparable card (`research_question`, `data_and_materials`, `method_and_conditions`, `key_findings`, `limitations_and_preconditions`, `verification_boundary` distinguishing `machine_verifiable` vs `human_confirmation_required` vs `unreported`).
2. **`section_summaries[]`**: strictly in the paper's observed section order (`section_id`, `heading`, `purpose`, `key_points[]`, `transition_to_next`, `evidence[]`).
3. **`knowledge_points[]`**: deduplicated, searchable concepts/methods/variables/metrics/conclusions with `canonical_term`, `aliases[]`, `category`, `statement`, `preconditions`, `evidence[]`.

### Step 3 — Assemble `/app/output/result.json`, Export Markdown & Verify (Mandatory Gate)
Populate EVERY required field of `/input/case.json`'s `output_contract` plus `case_id`, `status`, `sources`, `uncertainty`, and `change_records` in `/app/output/result.json`, then run:
```bash
python3 "$SKILL_DIR/scripts/verify_notes_grounding.py" \
  --index /app/work/notes/paper_index.json \
  --notes /app/work/notes/notes_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --export-md /app/output/structured_notes.md \
  --out /app/work/notes/verification_report.json
```
Fix every error (unverified quote, missing section coverage, duplicate canonical knowledge point, fabricated page, missing contract key) until `passed: true` and `error_count: 0`.
