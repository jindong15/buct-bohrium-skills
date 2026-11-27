---
name: literature-pdf-parser
description: Layout-aware scientific PDF parsing workflow with multi-column reading-order reconstruction, running header/footer separation, academic structure extraction (title, authors, abstract, sections, figures, equations, footnotes, references), complex/booktabs/cross-page table reconstruction, quality-gated visual rendering & Tesseract OCR fallback, and deterministic Harbor output_contract validation. Use whenever parsing scientific PDFs into structured, evidence-anchored JSON/Markdown/HTML outputs.
---

# Literature PDF Parser Skill

A deterministic, layout-aware scientific PDF parsing pipeline designed to deliver **complete extraction**, **correct multi-column reading order**, **clean structural decomposition** (sections, complex tables, formulas, figures, references), and **page/block-level provenance** while remaining fast and resilient within strict execution budgets (64 model calls / 900s).

---

## When to Use This Skill

Invoke this Skill for any task requiring:
- Scientific PDF text extraction from single-, double-, or triple-column papers without column scrambling or header/footer contamination.
- Structural decomposition into title, authors/affiliations, abstract, numbered/unnumbered section hierarchy, figure/table captions, display equations, footnotes, and bibliography entries.
- Complex table reconstruction (full-grid ruled tables, academic three-line `booktabs` tables, multi-level headers, merged cells, and cross-page continued tables) into structured JSON, Markdown, and HTML.
- Quality-gated OCR and visual verification for scanned pages, image-based tables, display formulas, or garbled CID/custom-font glyphs.
- Verifiable outputs anchored to exact 1-based page numbers, block IDs, and bounding boxes, with honest `unreported` / `uncertain` / `unreadable` flags.

---

## Core Operating Principles (Non-Negotiable)

1. **Read Actual Inputs First**: Always inspect `/input/case.json`, `/input/task.md`, and the actual PDF files on disk before deciding extraction targets. Never infer scientific content or schema fields from labels alone.
2. **Verbatim Fidelity + Clean Normalization**: Preserve `text_verbatim` alongside `text_normalized` (ligature repair and soft line-break de-hyphenation only). Never rewrite, summarize away, or guess illegible text.
3. **Strict Provenance Anchoring**: Every extracted paragraph, heading, table, equation, figure caption, footnote, and reference MUST retain `page` (1-based within actual PDF bounds), `block_id`, and `bbox` (when the backend provides coordinates).
4. **Honesty Over Hallucination**: If a PDF is encrypted, corrupt, scanned without OCR tools, or contains unreadable symbols/cells, record the exact limitation in `status` and `uncertainty` (e.g., `"unreadable"`, `"uncertain"`, `"unreported"`). Never fabricate numbers, cells, or missing text.
5. **Save Early, Verify Deterministically**: Write a valid checkpoint to `/app/output/result.json` as soon as the core parse succeeds, then refine tables/formulas/OCR and pass `validate_contract.py` before finishing.

---

## Bundled Scripts & Resources

Locate the Skill root directory (`SKILL_DIR`, typically `/skills/weekly-skill` in Harbor evaluation or this file's parent directory):

| Relative Path | Purpose | Dependencies |
|---|---|---|
| `scripts/env_probe.py` | Probes `environment/resources.yaml`, installed Python libs, and CLI tools (`fitz`, `pdfplumber`, `pdftotext`, `pdftoppm`, `tesseract`, `PIL`). | Python 3.8+ stdlib |
| `scripts/pdf_layout_parser.py` | Multi-backend layout parser: header/footer/margin separation, spanning-band vertical slicing, x-gutter multi-column ordering, academic structure classification, math/garble/scan fidelity audit. | Stdlib + auto-uses `fitz` / `pdfplumber` / `pdftotext` / `pypdf` |
| `scripts/table_reconstructor.py` | Dual-strategy table extractor (`ruled_lines` + academic `booktabs_hybrid`), multi-level header & `colspan`/`rowspan` inference, cross-page table stitching, caption binding, Markdown/HTML/JSON export. | Stdlib + auto-uses `pdfplumber` / `fitz` |
| `scripts/ocr_and_render.py` | Quality-gated renderer & OCR runner: renders only flagged scanned pages and complex table/equation/garbled crops to PNG (220–260 DPI), runs Tesseract TSV with word-level confidence filtering. | Stdlib + `fitz`/`pdftoppm`, optional `PIL` & `tesseract` |
| `scripts/validate_contract.py` | Validates `/app/output/result.json` against `/input/case.json` (`case_id`, all `output_contract` fields, `status`/`sources`/`uncertainty`/`change_records`, page bounds, unflagged garble, preview files). | Python 3.8+ stdlib |
| `references/output_schema.md` | Field definitions, anchor format, and mapping rules for arbitrary `output_contract` schemas. | Reference doc |
| `references/edge_cases_playbook.md` | Decision tree for encrypted PDFs, scanned PDFs, CID garbling, image tables, rotated pages, and multi-language documents. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative input, commands, and clearly labeled example output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end verification suite on synthetic multi-column + encrypted PDFs. | Python 3.8+ stdlib |

---

## Step-by-Step Execution Workflow

Set `SKILL_DIR` (in Harbor, `/skills/weekly-skill`; locally, the directory containing this `SKILL.md`) and work inside `/app/work`, writing final deliverables to `/app/output`.

### Step 1 — Inspect Case Inputs & Probe Runtime Capabilities (1–2 calls)

1. Read `/input/task.md` and `/input/case.json` completely. Identify:
   - `case_id`
   - All input PDF path(s)
   - Every field required by `output_contract` and any specific questions/targets in `task.md`
2. Probe the runtime environment in one command:
   ```bash
   SKILL_DIR="/skills/weekly-skill"
   mkdir -p /app/work /app/output
   python3 "$SKILL_DIR/scripts/env_probe.py" --out /app/work/env_manifest.json
   ```
   Check `recommended_backends` in `/app/work/env_manifest.json` (`layout_text`, `tables`, `render`, `ocr`) and available `tesseract_languages`.

### Step 2 — Layout-Aware Extraction & Fidelity Audit

Run `pdf_layout_parser.py` on each input PDF (e.g., `PDF_PATH` from `/input/case.json`):
```bash
python3 "$SKILL_DIR/scripts/pdf_layout_parser.py" \
  --pdf "$PDF_PATH" \
  --out-dir /app/work/parse
```
This produces three files under `/app/work/parse/`:
- `parsed_document.json`: full structured parse (`document_structure`, `pages`, `blocks` with `block_id`, `page`, `zone`, `column`, `bbox`, `role`, `text_verbatim`, `text_normalized`, `headers_footers`, `continuation_links`).
- `reading_order.md`: clean Markdown in reconstructed reading order with `<!-- [p.N | block_id | col=C | role=R] -->` anchors.
- `quality_audit.json`: lists `pages_needing_ocr`, `regions_for_visual_check` (garbled CID/PUA blocks, display equations, table caption zones), and `overall_text_layer_health`.

**Immediate Guard Check**:
- If `status` is `"refused"` (encrypted PDF) or `"unparseable"` (corrupt/empty/non-PDF), do NOT guess content. Follow `references/edge_cases_playbook.md` to emit an honest `result.json` recording the exact error, tool checks attempted, and manual-takeover guidance, then run Step 6 validation.

### Step 3 — Complex & Cross-Page Table Reconstruction

Run `table_reconstructor.py` using the parsed document for caption matching and cross-page stitching:
```bash
python3 "$SKILL_DIR/scripts/table_reconstructor.py" \
  --pdf "$PDF_PATH" \
  --parsed-doc /app/work/parse/parsed_document.json \
  --out-dir /app/work/parse
```
Review `/app/work/parse/tables.json`:
- Check `tables[]` for multi-level `headers`, `merged_cells` (`colspan`/`rowspan`), `is_cross_page`, `markdown`, and `html`.
- Check `unmatched_table_captions[]`: any table caption without a matched text/vector grid indicates a likely **image-based or borderless table** that must be visually inspected in Step 4.

### Step 4 — Quality-Gated Rendering & OCR Verification

Run `ocr_and_render.py` to render ONLY pages needing OCR, page 1 sanity preview, and targeted high-DPI crops of flagged equations, tables, and garbled blocks:
```bash
python3 "$SKILL_DIR/scripts/ocr_and_render.py" \
  --pdf "$PDF_PATH" \
  --audit /app/work/parse/quality_audit.json \
  --out-dir /app/work/parse \
  --dpi 240
```
- If `unmatched_table_captions` exist on additional pages, also pass `--pages <comma-list>` to render those pages for inspection.
- Inspect `/app/work/parse/ocr_and_renders.json`:
  - For scanned pages (`pages_needing_ocr`), merge high-confidence OCR text (`mean_confidence >= 65`) with `extraction_method: "tesseract_ocr"` and explicitly list `uncertain_tokens` (`conf < 60`) in `uncertainty`.
  - For garbled blocks (`(cid:...)`, `\ufffd`, PUA glyphs) or complex display equations/tables, visually verify the rendered PNG crops (if vision is available) or cross-check OCR output; mark any remaining illegible symbol explicitly as `[UNREADABLE]` and log it in `uncertainty`.
- Copy key visual verification previews (if required by the case or for complex tables/equations) into `/app/output/previews/` so reviewers can verify rendered alignment.

### Step 5 — Assemble `/app/output/result.json` & Companion Artifacts

Follow `references/output_schema.md` to synthesize the final deliverables under `/app/output/`:
1. **Always satisfy `/input/case.json`'s `output_contract` FIRST**: Populate EVERY exact key requested by `output_contract` plus `case_id` at the top level of `/app/output/result.json`.
2. **Copy/export clean structured companion artifacts** into `/app/output/`:
   - `/app/output/reading_order.md` (anchored full text in verified reading order)
   - `/app/output/parsed_document.json` (full block-level & structure-level JSON)
   - `/app/output/tables.json` (when tables exist, including Markdown & HTML)
3. **Populate mandatory Harbor honesty & traceability fields** in `/app/output/result.json`:
   - `case_id`: exact value from `/input/case.json`
   - `status`: `"success"` | `"partial"` | `"unparseable"` | `"refused"` (honest!)
   - `sources`: source PDF filename(s), SHA-256 or file size, page count, extraction backend(s) used, and page/block anchors for every major section/table/answer
   - `uncertainty`: explicit list of `unreported`, `uncertain`, `unreadable`, OCR low-confidence tokens, unmatched table captions, or inferred merged-cell spans
   - `change_records`: concise log of automated post-processing steps performed (e.g., header/footer separation count, ligature/hyphen normalization, cross-page table stitches, OCR substitutions) — proving zero silent edits!
4. **Budget Checkpoint Rule**: If approaching 60% of the request or time budget on a very large PDF, immediately write a complete, schema-valid `/app/output/result.json` with honest `status: "partial"` and remaining pages listed in `uncertainty`, then refine incrementally.

### Step 6 — Deterministic Contract Validation (Mandatory Gate)

Before ending the run, execute:
```bash
python3 "$SKILL_DIR/scripts/validate_contract.py" \
  --result /app/output/result.json \
  --case /input/case.json \
  --parsed-doc /app/work/parse/parsed_document.json \
  --out /app/work/validation_report.json
```
- If `passed` is `false`, inspect `errors` in `/app/work/validation_report.json`, fix every error in `/app/output/result.json`, and re-run until `passed: true` and `error_count: 0`.
- Review `warnings`: resolve any unflagged garbled glyphs or missing `change_records` before finishing.

---

## Limitations & Failure Boundaries

- **Encrypted / password-protected PDFs**: Cannot be decrypted without a user-provided password; returns honest `status: "refused"` with `error_code: "encrypted_pdf"`.
- **Handwritten or ultra-low-resolution (<100 DPI) scans**: Tesseract accuracy degrades sharply; all low-confidence regions are flagged in `uncertainty` rather than guessed.
- **Complex multi-line LaTeX formulas without vision/MathPix**: Unicode symbol extraction + visual PNG crop verification are provided; if exact TeX cannot be verified from the text layer or image, verbatim Unicode + `bbox` + rendered crop path are preserved with `uncertain` status.
- **Pure-stdlib fallback**: Only parses uncompressed PDF text streams (used for dependency-free self-tests); real scientific PDFs rely on preinstalled `fitz`, `pdfplumber`, `pdftotext`, or `pypdf`.
