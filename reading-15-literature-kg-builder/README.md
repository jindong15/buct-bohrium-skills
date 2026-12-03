# Literature Knowledge Graph Builder (`reading-15-literature-kg-builder` v2)

Multi-paper scientific knowledge graph Skill for **Bohrium Playground · Product Arena & 2026-12 Academic Efficiency Challenge** (`product-arena-10-760d1a0b`).

## What Changed in v2
- **Unified Two-Phase Orchestrator (`scripts/kg_pipeline.py`)**: Compresses 6 separate CLI steps into `--phase prep` and `--phase finish` so DeepSeek Harness stays well within its turn and token limits.
- **Compact `kg_digest.md` (`<= 3 KB`)**: Surfaces `location_scheme`, isolated paper metadata, paragraph anchors, JATS XML formula alerts, and `output_contract` fields before inspecting `corpus_digest.md`.
- **Lean Contract-First `SKILL.md`**: Streamlined from 144 lines to ~73 lines focused cleanly on Harbor execution.
- **Preserved Modular Rigor**: Strict DOI/author isolation across multi-paper corpora, JATS formula audit, zero-hallucination verbatim substring verification, conservative alignment with generic-term & homonym conflict guards, incremental `--base-graph` updates, 4+ executable queries, and GraphML/Mermaid/Markdown export.

## Verification
Requires only Python 3.8+ standard library (`matplotlib` optional for PNG previews).
```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py
```
