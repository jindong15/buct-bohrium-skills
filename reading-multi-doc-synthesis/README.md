# Multi-Document Comparison & Synthesis (`reading-multi-doc-synthesis`)

Evidence-anchored multi-paper synthesis Skill for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`challenge-95061011`, *多文档比较与整合*).

## Highlights
- **Workorder & Corpus Indexer (`scripts/ingest_multi_docs.py`)**: Reads `/input/comparison-workorder.json` and all corpus files (`JSON`/`DOCX`/`MD`/`TXT`/`PDF`), anchors every sentence/paragraph by `(source_document_id, paragraph_id)`, flags cross-paper unit/pollutant/material mismatches, and outputs compact `multi_doc_digest.md` (`<= 3 KB`).
- **6-Axis Pre-Synthesis Comparability Gate (`scripts/verify_synthesis_matrix.py`)**: Enforces verification of `task`, `metric`, `units`, `material`, `pollutant`, and `budget` before pooling, preventing invalid cross-dataset or cross-dye averaging while keeping `"not_reported"` strictly distinct from numeric `0`.

## Usage & Verification
Requires only Python 3.8+ standard library (`pymupdf` auto-used for PDFs).
```bash
python3 scripts/ingest_multi_docs.py --input-dir /input --out-dir /app/work/synth
python3 scripts/verify_synthesis_matrix.py \
  --index /app/work/synth/corpus_paragraphs.json \
  --result /app/output/result.json \
  --case /input/case.json
```
Run offline self-test: `PYTHONDONTWRITEBYTE_CODE=1 python3 examples/self_test.py`
