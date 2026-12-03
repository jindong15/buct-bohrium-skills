# Reading 01 — Literature PDF Parser Skill (v4)

Layout-aware, context-efficient scientific PDF parsing Skill for **Bohrium Playground · Product Arena & 2026-12 Academic Efficiency Challenge** (`product-arena-08-3027d350`).

## Core Value & Design
1. **Single-Command Unified Orchestrator (`scripts/parse_scientific_pdf.py`)**: Auto-discovers PDFs in `/input/`, runs multi-column gutter layout ordering, strips repeating headers/footers/watermarks, reconstructs complex/booktabs/cross-page tables on targeted candidate pages, invokes quality-gated PNG rendering & Tesseract OCR only when needed, and mirrors companion deliverables into `--export-dir`.
2. **Compact Agent Digest (`agent_digest.md`, <= 3 KB)**: Surfaces document metadata, section TOC anchors, table Markdown previews, up to 10 equations, bibliography style/counts (`[N]` vs author-year), OCR health alerts, and `/input/case.json`'s `output_contract` fields so DeepSeek Harness avoids exhausting its 16,384-token window on giant JSON dumps.
3. **Deterministic Contract & Provenance Gate (`scripts/validate_contract.py`)**: Verifies `case_id`, all `output_contract` keys, mandatory honesty fields (`status`, `sources`, `uncertainty`, `change_records`), 1-based page bounds, and unflagged CID/PUA corruption.
4. **Refusal & Failure Honesty**: Encrypted PDFs return exit code `2` with `status: "refused"`, `error_code: "encrypted_pdf"`; corrupt PDFs return `status: "unparseable"` without fabricated text.

## Installation & Quick Usage
No third-party packages are required for basic layout parsing and validation (`Python 3.8+ stdlib`); `pymupdf`, `pdfplumber`, `pdftotext`, and `tesseract` are auto-detected when available.

```bash
python3 scripts/parse_scientific_pdf.py \
  --input-dir /input \
  --out-dir /app/work/parse \
  --export-dir /app/output

python3 scripts/validate_contract.py \
  --result /app/output/result.json \
  --case /input/case.json \
  --parsed-doc /app/work/parse/parsed_document.json \
  --out /app/work/validation_report.json
```

## Verification & Applicability
- **Verified offline**: Run `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py` (tests multi-column ordering on out-of-order streams, header/footer separation, table extraction, encrypted refusal, `agent_digest.md <= 3 KB`, and `validate_contract.py`).
- **Boundaries**: Does not crack password-protected PDFs or fabricate text on un-OCRed scanned images without Tesseract; flags gaps explicitly in `uncertainty`.
