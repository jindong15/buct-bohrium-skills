# Literature Translator (`reading-03-literature-translator`)

Glossary-locked, paragraph-aligned scientific literature translation Skill for **Bohrium Playground · Product Arena Reading 03 (文献翻译)**.

## Highlights
- **1-Command Segmentation & Term Harvesting (`scripts/segment_and_glossary.py`)**: Extracts numbered paragraphs across PDF/JSON/Markdown/TXT, auto-detects `Full Term (ACR)` definitions, and inventories numbers, units, citations, Fig/Table refs, and negation/hedge cues.
- **Deterministic Back-Verification (`scripts/verify_translation_fidelity.py`)**: Enforces 1-to-1 paragraph alignment, glossary consistency across the full document, numeric/citation invariance, hedge/negation preservation, and Harbor `output_contract` compliance.
- **Zero-Dependency Self-Test**: `python3 examples/self_test.py`

## License
MIT License.
