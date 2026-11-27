# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**
> The input and output shown below are synthetic examples used solely to demonstrate the interface, invocation sequence, and expected JSON schema. They do not represent any official hidden evaluation case or formal test score.

---

## 1. Example Input (`/input/case.json`)

```json
{
  "case_id": "example-demo-001",
  "pdf_path": "/input/sample_two_column_paper.pdf",
  "output_contract": {
    "required_fields": [
      "title",
      "sections",
      "tables",
      "equations",
      "reading_order_text"
    ]
  }
}
```

---

## 2. Complete Invocation Commands

```bash
SKILL_DIR="/skills/weekly-skill"   # or local path to reading-01-literature-pdf-parser
mkdir -p /app/work/parse /app/output

# 1. Probe environment capabilities
python3 "$SKILL_DIR/scripts/env_probe.py" --out /app/work/env_manifest.json

# 2. Layout-aware parse (multi-column ordering, header/footer removal, structure & audit)
python3 "$SKILL_DIR/scripts/pdf_layout_parser.py" \
  --pdf /input/sample_two_column_paper.pdf \
  --out-dir /app/work/parse

# 3. Complex & cross-page table reconstruction
python3 "$SKILL_DIR/scripts/table_reconstructor.py" \
  --pdf /input/sample_two_column_paper.pdf \
  --parsed-doc /app/work/parse/parsed_document.json \
  --out-dir /app/work/parse

# 4. Quality-gated visual rendering & OCR (runs only on flagged pages/regions)
python3 "$SKILL_DIR/scripts/ocr_and_render.py" \
  --pdf /input/sample_two_column_paper.pdf \
  --audit /app/work/parse/quality_audit.json \
  --out-dir /app/work/parse \
  --dpi 240

# 5. Validate final assembled /app/output/result.json against /input/case.json
python3 "$SKILL_DIR/scripts/validate_contract.py" \
  --result /app/output/result.json \
  --case /input/case.json \
  --parsed-doc /app/work/parse/parsed_document.json \
  --out /app/work/validation_report.json
```

---

## 3. Illustrative Output (`/app/output/result.json`) — `[EXAMPLE]`

```json
{
  "case_id": "example-demo-001",
  "status": "success",
  "status_reason": "Parsed all 2 pages cleanly; separated 4 repeating headers/footers; extracted 1 table and 1 display equation.",
  "title": {
    "text": "Layout-Aware Benchmarking of Polymer Membranes for CO2 Separation",
    "page": 1,
    "block_id": "p001_z01_c00_b001",
    "bbox": [54.0, 48.0, 558.0, 74.0]
  },
  "sections": [
    {
      "section_id": "sec_01",
      "level": 1,
      "number": "1",
      "heading": "1. Introduction",
      "page": 1,
      "block_id": "p001_z03_c01_b001"
    },
    {
      "section_id": "sec_02",
      "level": 1,
      "number": "2",
      "heading": "2. Experimental Results",
      "page": 1,
      "block_id": "p001_z03_c02_b001"
    }
  ],
  "tables": [
    {
      "table_id": "table_01",
      "table_label": "1",
      "caption": "Table 1. Permeability and selectivity metrics across membrane variants.",
      "page": 2,
      "page_span": [2],
      "markdown": "| Membrane | CO2 (Barrer) | CO2/N2 |\n| --- | --- | --- |\n| PIM-1 | 3800 | 18.5 |\n| PIM-1-NH2 | 4120 | 24.1 |"
    }
  ],
  "equations": [
    {
      "equation_id": "eq_01",
      "label": "(1)",
      "page": 1,
      "block_id": "p001_z03_c02_b003",
      "text_verbatim": "P_CO2 = D_CO2 * S_CO2  (1)"
    }
  ],
  "reading_order_text": "[Illustrative anchored text matching reading_order.md]",
  "sources": [
    {
      "file": "sample_two_column_paper.pdf",
      "num_pages": 2,
      "extraction_method": "fitz"
    }
  ],
  "uncertainty": [],
  "change_records": [
    {
      "action": "header_footer_separation",
      "count": 4,
      "detail": "Separated repeating running header and bottom page numbers from body text"
    }
  ]
}
```

---

## 4. Running the Built-in Self-Test

Verify all 5 scripts locally in a temporary directory without external dependencies:

```bash
python3 examples/self_test.py
```
