# Literature Translator (`reading-03-literature-translator` v2)

Glossary-locked, paragraph-aligned scientific literature translation Skill for **Bohrium Playground · Product Arena & 2026-12 Academic Efficiency Challenge** (`product-arena-01-5a9928c1`).

## Highlights (v2)
- **1-Command Segmentation, Glossary & Compact Digest (`scripts/segment_and_glossary.py`)**: Extracts numbered paragraphs across JSON/DOCX/PDF/Markdown/TXT, inherits any input-provided glossary with highest priority, auto-harvests `Full Term (ACR)` definitions, inventories numbers/units/citations/Fig-Table refs/negation cues, and emits `translation_digest.md` (<= 3 KB) to stay fast inside Harbor's token budget.
- **Deterministic Bidirectional Back-Verification (`scripts/verify_translation_fidelity.py`)**: Enforces 1-to-1 paragraph alignment, locked glossary consistency, exact numeric/unit/citation invariance, bidirectional EN<->ZH negation & hedge strength preservation, Harbor `output_contract` validation, and actionable `fix_hints`.
- **Zero-Dependency Self-Test**: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`

## Applicability & Boundaries
- Works offline on pure Python 3.8+ stdlib for JSON/DOCX/Markdown/TXT and auto-uses `pymupdf`/`pypdf` when translating PDFs.
- Encrypted/scanned image-only PDFs without text layers are reported honestly in `warnings` and `uncertainty` without fabricating text.
