# Reading 01 — Literature PDF Parser Skill (v3)

Layout-aware, context-efficient scientific PDF parsing Skill for **BUCT Bohrium Campus Challenge · Period 1**.

## What Changed in v3
- **Single-command unified orchestrator (`scripts/parse_scientific_pdf.py`)**: Replaces a 5-command manual sequence with 1 fast invocation that auto-discovers PDFs, runs layout extraction, targeted-page table reconstruction, and conditional OCR/rendering, and mirrors clean companion files into `/app/output`.
- **Compact `agent_digest.md` (~1–3 KB)**: Summarizes document metadata, TOC anchors, extracted table Markdown previews, equations, references, OCR alerts, and `/input/case.json`'s `output_contract` keys so the agent never blows its token budget reading raw 300 KB JSON dumps.
- **Targeted-page table speedup (`scripts/table_reconstructor.py`)**: On long PDFs (`>6` pages), pre-filters candidate pages via table captions and PyMuPDF vector horizontal-rule counts, avoiding slow full-document `pdfplumber` sweeps and eliminating chemical-scheme false positives.
- **Lean contract-first `SKILL.md`**: Cut from 150 lines to ~80 lines focused directly on Harbor's 3-step execution loop.

## Verification
```bash
python3 examples/self_test.py
```
