---
name: literature-pdf-parser
description: Fast, context-efficient scientific PDF parsing pipeline with one-command orchestration (multi-column reading order, header/footer/watermark separation, academic structure extraction, targeted-page complex/booktabs/cross-page table reconstruction, quality-gated visual/OCR fallback, compact agent_digest.md generation) and deterministic Harbor output_contract validation. Use for parsing any scientific PDF into structured, page-anchored JSON/Markdown/HTML outputs.
---

# Literature PDF Parser Skill (Reading 01 — v3)

Delivers **complete extraction**, **verified multi-column reading order**, **clean tables/formulas/references**, and **page/block provenance** in **3 compact steps** tuned to stay fast and lean inside Harbor's token & turn budget.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Actual Files First**: Read `/input/task.md` and `/input/case.json` completely. Identify `case_id`, PDF path(s), and EVERY required key in `output_contract`. Never assume PDF contents from filenames or labels.
2. **Verbatim Fidelity + Anchors**: Keep `text_verbatim` alongside `text_normalized` (ligature & soft hyphenation cleanup only). Anchor every extracted section, table, equation, figure, and reference to 1-based `page` and `block_id` (plus `bbox` when available).
3. **Never Read Giant Raw JSON Blindly**: Always read `/app/work/parse/agent_digest.md` first (~1–3 KB overview), then inspect targeted sections of `reading_order.md` or `tables.json` only where the task contract requires detail.
4. **Honesty Over Hallucination**: Encrypted (`status: "refused"`), corrupt (`status: "unparseable"`), scanned without OCR, or garbled/unreadable glyphs MUST be reported honestly in `status` and `uncertainty` — NEVER invent cells, equations, or missing text.
5. **Save Early, Validate Deterministically**: Write `/app/output/result.json` as soon as parsing completes and pass `validate_contract.py` (`passed: true`, `error_count: 0`) before finishing.

---

## Bundled Scripts (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/parse_scientific_pdf.py` | **Unified 1-command orchestrator**: auto-discovers PDF(s), runs layout parser + targeted-page table reconstructor + conditional OCR/rendering, writes compact `agent_digest.md`, and mirrors companion artifacts to `--export-dir`. | Stdlib + auto-uses `pymupdf`/`pdfplumber`/`pdftotext`/`tesseract` |
| `scripts/pdf_layout_parser.py` | Multi-column gutter & spanning-band reading order, header/footer/margin watermark stripping, academic structure classifier, fidelity/OCR audit. | Stdlib + auto-detects PDF backends |
| `scripts/table_reconstructor.py` | Targeted-page dual-strategy (`ruled_lines` + `booktabs_hybrid`) extractor, multi-level header & `colspan`/`rowspan` inference, cross-page stitching, Markdown/HTML export. | Stdlib + `pdfplumber` / `pymupdf` |
| `scripts/ocr_and_render.py` | Quality-gated PNG renderer (220–260 DPI) & Tesseract TSV confidence-filtered OCR for scanned pages, garbled crops, or unmatched table captions. | Stdlib + `pymupdf`/`pdftoppm`/`tesseract` |
| `scripts/validate_contract.py` | Validates `/app/output/result.json` against `/input/case.json` (`case_id`, `output_contract`, `status`, `sources`, `uncertainty`, page bounds, unflagged garble, previews). | Python 3.8+ stdlib |
| `scripts/env_probe.py` | Optional runtime tool/backend capability probe. | Python 3.8+ stdlib |
| `references/output_schema.md` | Field definitions & `output_contract` mapping guide. | Reference |
| `references/edge_cases_playbook.md` | Playbook for encrypted, scanned, CID-garbled, and image-table PDFs. | Reference |
| `examples/self_test.py` | Zero-dependency end-to-end verification suite (synthetic 2-column + encrypted PDFs). | Python 3.8+ stdlib |

---

## Fast 3-Step Workflow

### Step 1 — Run Unified One-Command Parse (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/parse /app/output
python3 "$SKILL_DIR/scripts/parse_scientific_pdf.py" \
  --input-dir /input \
  --out-dir /app/work/parse \
  --export-dir /app/output
```
*(Or pass `--pdf <path> --case /input/case.json` directly.)*
- **If `status` is `"refused"` or `"unparseable"`** (exit code 2): Do NOT guess content. Follow `references/edge_cases_playbook.md`, write an honest `result.json`, and jump directly to Step 3.

### Step 2 — Inspect Compact Digest & Assemble `/app/output/result.json`
1. Read `/app/work/parse/agent_digest.md` first.
2. Pull exact quotes, section text, or full table Markdown/HTML from `/app/work/parse/reading_order.md` and `/app/work/parse/tables.json` as required by `/input/task.md`.
3. If `ocr_and_renders.json` was generated (for scanned pages, CID garble, or `unmatched_table_captions`), incorporate high-confidence OCR (`mean_confidence >= 65`) with `extraction_method: "tesseract_ocr"` and log low-confidence tokens (`< 60`) or `[UNREADABLE]` glyphs in `uncertainty`.
4. Write `/app/output/result.json` containing:
   - Exact `case_id` + EVERY key declared in `/input/case.json`'s `output_contract`
   - Honest `status` (`"success"` | `"partial"` | `"refused"` | `"unparseable"`)
   - `sources` (PDF filename, SHA-256/size, page count, backend, page/block anchors)
   - `uncertainty` (any OCR low-confidence tokens, unmatched table captions, inferred spans, or unreadable symbols)
   - `change_records` (header/footer/watermark counts removed, ligature/hyphen normalization, table stitches, OCR fixes)

### Step 3 — Deterministic Contract Validation (1 call)
```bash
python3 "$SKILL_DIR/scripts/validate_contract.py" \
  --result /app/output/result.json \
  --case /input/case.json \
  --parsed-doc /app/work/parse/parsed_document.json \
  --out /app/work/validation_report.json
```
Fix any reported `errors` until `passed: true` and `error_count: 0`.
