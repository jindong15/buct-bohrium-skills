---
name: literature-structured-notes
description: Section-aligned scientific paper summarization, standardized comparable paper cards, searchable knowledge-point extraction with alias/acronym deduplication, fine-grained verbatim source back-linking, machine-verifiable vs human-confirmation separation, multi-format parsing (PDF via PyMuPDF/pypdf/pdftotext, JATS XML, LaTeX, JSON, Markdown) with compact agent_digest.md, and Harbor output_contract validation. Use whenever converting papers into structured, traceable, reusable research notes.
---

# Literature Structured Notes Skill (Reading 10 — v2)

Transforms real scientific papers into **section-aligned summaries**, **standardized paper cards**, and **searchable knowledge-point notes** where every claim, number, condition, and limitation traces verbatim back to its source section and paragraph/page.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Digest First**: Read `/input/task.md`, `/input/case.json`, and `/app/work/notes/agent_digest.md` first; match every key in `output_contract` plus `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.
2. **Follow the Paper's Own Skeleton**: Run `scripts/index_paper_structure.py` FIRST so section summaries strictly follow the paper's actual section sequence and logical transitions rather than forcing a generic template.
3. **Preserve Preconditions & Limitations**: Every main finding MUST record the experimental/data conditions under which it holds (dataset, sample size, regime, baseline) and stated limitations.
4. **Fine-Grained Verbatim Back-Links**: Every card field, section summary claim, and knowledge-point entry MUST carry `{section, paragraph_id, quote}` (plus `page` ONLY when `has_pdf_pages=true`) verified against `paper_index.json`. Never fabricate page numbers on JATS XML/JSON/LaTeX inputs.
5. **Deduplicate Aliases & Separate Verification Boundary**: Merge acronym/alias variants under one canonical `knowledge_points` entry (zero canonical-vs-alias collisions), distinguish `machine_verifiable` vs `human_confirmation_items`, and mark missing fields `"unreported"`.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/index_paper_structure.py` | Ingests PDF (`pymupdf`/`pypdf`/`pdftotext`), JATS/PMC XML, LaTeX, JSON, Markdown/TXT into `paper_index.json` + bounded `paper_outline.md` + `<= 3 KB` `agent_digest.md`. | Stdlib + optional PDF backends |
| `scripts/verify_notes_grounding.py` | Deterministically validates section-order alignment, verbatim quote grounding, alias-collision deduplication, `machine_verifiable` vs `human_confirmation` separation, no fabricated PDF pages, and Harbor `output_contract` directly on `/app/output/result.json` (or `--notes`); exports `/app/output/structured_notes.md`. | Python 3.8+ stdlib |
| `references/paper_card_and_note_schema.md` | Field dictionary for paper cards, section summaries, searchable knowledge points, and anchor specification. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative input, commands, and clearly labeled example note output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test verifying JATS XML ingestion, `agent_digest.md`, alias-collision rejection, direct `--result` verify, and fabricated-quote/page rejection. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Index Actual Paper Structure & Read Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/notes /app/output
python3 "$SKILL_DIR/scripts/index_paper_structure.py" \
  --input-dir /input \
  --out-dir /app/work/notes
```
Read `/app/work/notes/agent_digest.md` first (then inspect `/app/work/notes/paper_outline.md` / `paper_index.json` for exact verbatim `paragraph_id` anchors and `quote`s).

### Step 2 — Write `/app/output/result.json` Directly
Following `references/paper_card_and_note_schema.md`, populate `/app/output/result.json` with `case_id`, `status`, `sources`, `uncertainty`, `change_records`, and EVERY `output_contract` field including `paper_card`, `section_summaries[]`, and `knowledge_points[]`.

### Step 3 — Verify Grounding & Export Markdown (Mandatory Gate)
```bash
python3 "$SKILL_DIR/scripts/verify_notes_grounding.py" \
  --index /app/work/notes/paper_index.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --export-md /app/output/structured_notes.md \
  --out /app/work/notes/verification_report.json
```
*(Pass `--notes /app/work/notes/notes_bundle.json` as well if maintaining a separate bundle file.)* Fix every error until `passed: true` and `error_count: 0`.
