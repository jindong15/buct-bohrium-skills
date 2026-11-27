# Output Schema & Harbor `output_contract` Mapping Guide

This reference explains how to map parsed outputs from `scripts/pdf_layout_parser.py`, `scripts/table_reconstructor.py`, and `scripts/ocr_and_render.py` into `/app/output/result.json` so that **both** case-specific `output_contract` fields and Harbor's provenance/honesty requirements are strictly satisfied.

---

## 1. Required Top-Level Structure of `/app/output/result.json`

Always inspect `/input/case.json` first and include **every key declared in `output_contract`** alongside these canonical fields:

```json
{
  "case_id": "<exact case_id from /input/case.json>",
  "status": "success | partial | unparseable | refused",
  "status_reason": "Concise factual explanation of completion scope or limitations",
  "document_metadata": {
    "source_pdf": "paper.pdf",
    "num_pages": 10,
    "extraction_backends": ["fitz", "pdfplumber:booktabs_hybrid"],
    "detected_layout": "two_column_with_spanning_title"
  },
  "parsed_structure": {
    "title": {"text": "...", "page": 1, "block_id": "p001_z01_c00_b001", "bbox": [72.0, 64.0, 540.0, 96.0]},
    "authors_affiliations": [],
    "abstract": {"text": "...", "pages": [1], "block_ids": ["p001_z02_c00_b001"]},
    "sections": [],
    "tables": [],
    "figures": [],
    "equations": [],
    "footnotes": [],
    "references": [],
    "headers_footers": []
  },
  "sources": [
    {
      "file": "paper.pdf",
      "page": 1,
      "block_id": "p001_z03_c01_b001",
      "bbox": [54.0, 210.0, 290.0, 340.0],
      "extraction_method": "fitz",
      "verbatim_snippet": "..."
    }
  ],
  "uncertainty": [
    {
      "category": "unreported | uncertain | unreadable | inferred_span | low_ocr_confidence",
      "page": 4,
      "block_id": "p004_z02_c02_b003",
      "description": "What could not be verified verbatim and why",
      "recommended_human_check": "Inspect /app/output/previews/crop_01_p004.png"
    }
  ],
  "change_records": [
    {
      "action": "header_footer_separation",
      "count": 18,
      "detail": "Moved repeating top/bottom running headers and page numbers into headers_footers[]"
    },
    {
      "action": "line_dehyphenation_and_ligature_repair",
      "detail": "Preserved text_verbatim verbatim; repaired fi/fl ligatures and soft line-break hyphens in text_normalized"
    }
  ],
  "artifacts": [
    {"path": "reading_order.md", "description": "Full text in reconstructed reading order with page/block anchors"},
    {"path": "parsed_document.json", "description": "Complete structured block-level parse"},
    {"path": "tables.json", "description": "Structured JSON + Markdown + HTML tables"}
  ]
}
```

> **Important**: If `/input/case.json` defines specific `output_contract` fields (for example `answers`, `sections`, `tables`, `full_text`, `extracted_fields`, `evidence`, `reading_order_text`, etc.), populate **those exact key names** with the exact types expected, using the verified data from `/app/work/parse/parsed_document.json` and `/app/work/parse/tables.json`. Never rename or omit a contract field.

---

## 2. Provenance Anchor Standard

Every substantive extracted element MUST carry a verifiable anchor:
- `page`: 1-based integer (`1 <= page <= num_pages`). Never emit `0` or out-of-range page indices.
- `block_id`: deterministic ID emitted by `pdf_layout_parser.py` (`p{page:03d}_z{zone:02d}_c{col:02d}_b{idx:03d}`, where `c00` means a full-width spanning band).
- `bbox`: `[x0, y0, x1, y1]` in PDF points (top-down origin), or `null` ONLY if the fallback backend (`pypdf`) cannot expose coordinates (in which case note `bbox_available: false` in `uncertainty`).
- `extraction_method`: `"fitz"` | `"pdfplumber:ruled_lines"` | `"pdfplumber:booktabs_hybrid"` | `"pdftotext_bbox"` | `"tesseract_ocr"` | `"visual_crop_verified"`.

---

## 3. Honesty Taxonomy (`uncertainty[].category`)

| Category | Meaning | Action |
|---|---|---|
| `unreported` | Requested field/element genuinely does not exist in the source PDF (e.g., no equations or no footnotes). | Set field to `null` or `[]` and log `"unreported"` — never invent content. |
| `unreadable` | Glyphs corrupted (`(cid:...)`/`\ufffd`), extreme scan blur, or missing OCR backend. | Emit `[UNREADABLE]` placeholder + crop path + page/bbox anchor. |
| `uncertain` | Ambiguous reading order, borderline header/paragraph split, or OCR confidence `< 65%`. | Keep best grounded text, attach confidence/crop path, flag for human review. |
| `inferred_span` | `colspan`/`rowspan` inferred from blank adjacent cells in a borderless/booktabs table. | Retain raw grid alongside inferred span and note inference explicitly. |
| `conflict` | Source document contains internal inconsistency (e.g., mismatched table number or duplicate label). | Preserve verbatim text from both locations with anchors; never silently "fix" the paper. |
