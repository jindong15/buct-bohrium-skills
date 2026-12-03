# Paper to Academic PPT Skill (`ppt-paper-to-slides`)

Editable, template-preserving, evidence-anchored academic presentation Skill for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`ppt-c7b80f0d`, *论文转学术 PPT*).

## Highlights
- **Storyline, Figure/Table Registry & Template Inspector (`scripts/extract_paper_storyline.py`)**: Builds a ground-truth registry of every Figure, Table, equation, and metric in the paper AND inspects provided `.pptx` templates/starting decks (slide dimensions, master layouts, placeholder indices, existing slides) via `python-pptx` or pure stdlib OOXML XML parsing, emitting `storyline_digest.md` (`<= 3 KB`).
- **Editable Builder & Grounding Gate (`scripts/build_and_verify_deck.py`)**: Generates or updates editable `.pptx` decks preserving template masters, validates every slide Figure/Table ID against the paper registry, checks text overflow risk, rejects copy-pasted speaker notes, optionally exports real LibreOffice/PNG previews, and validates Harbor `output_contract`.

## Usage & Verification
Works on Python 3.8+ standard library (`python-pptx`, `pymupdf`, and LibreOffice `soffice` auto-detected when available).
```bash
python3 scripts/extract_paper_storyline.py --input-dir /input --out-dir /app/work/ppt
python3 scripts/build_and_verify_deck.py \
  --registry /app/work/ppt/paper_registry.json \
  --plan /app/work/ppt/slide_plan.json \
  --out-pptx /app/output/presentation.pptx \
  --result /app/output/result.json \
  --case /input/case.json
```
Run offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
