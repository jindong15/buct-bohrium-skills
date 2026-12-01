# Minimal Illustrative Example (Reading 01 — v3)

> Note: Illustrative synthetic example only (not formal test case data).

## 1. Single-Command Unified Parse
```bash
python3 scripts/parse_scientific_pdf.py \
  --input-dir /input \
  --out-dir /app/work/parse \
  --export-dir /app/output
```

## 2. Inspect Compact Digest (`/app/work/parse/agent_digest.md`)
```markdown
# Scientific PDF Parse Digest: `synthetic_paper.pdf`
- **Status**: `success` | **Backend**: `pymupdf` | **Pages**: `3` | **Health**: `clean` | **Elapsed**: `0.18s`
- **Case ID**: `self-test-reading-01-v3` | **Required `output_contract` fields**: `['equations', 'references', 'sections', 'tables', 'title']`

## Section Outline (3 headings, 10 body blocks, 6 headers/footers separated)
- `[p.1 | p001_z02_c01_b001]` 1. Introduction
- `[p.1 | p001_z02_c02_b001]` 2. Methodology
- `[p.2 | p002_z01_c00_b001]` 3. Results and Discussion
```

## 3. Validate `/app/output/result.json`
```bash
python3 scripts/validate_contract.py \
  --result /app/output/result.json \
  --case /input/case.json \
  --parsed-doc /app/work/parse/parsed_document.json \
  --out /app/work/validation_report.json
```
