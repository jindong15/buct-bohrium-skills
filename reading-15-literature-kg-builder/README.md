# Literature Knowledge Graph Builder (`reading-15-literature-kg-builder`)

A reusable, evidence-anchored multi-paper scientific knowledge graph Skill built for **Bohrium Playground · Product Arena Reading 15 (文献知识图谱构建)**.

## Key Capabilities
1. **Strict Multi-Paper Corpus & JATS XML Ingestion (`ingest_corpus.py`)**: Parses `corpus-manifest.json`, `primary-material.json`, `secondary-material.json`, `material.json`, and `secondary-publisher.xml`, isolating each paper's DOI/title/authors, verifying independent paper fingerprints, reconstructing JATS `<sub>`/`<sup>`/`<inline-formula>` math, and explicitly marking `location_scheme: "jats_paragraph_id"` (`has_pdf_pages: false`).
2. **Zero-Hallucination Verbatim Grounding Audit (`kg_verify_grounding.py`)**: Deterministically checks every node and edge for valid `(source_id, paragraph_id, quote)` against the actual paragraph text, blocks fabricated PDF page numbers, rejects dangling edge endpoints, enforces `cited_work != direct`, and verifies coverage of all independent corpus papers.
3. **Conservative Cross-Paper Alignment & Incremental Updates (`kg_align_and_merge.py`)**: Merges ONLY verified canonical/acronym matches while explicitly blocking & recording generic-term instances (`baseline model`, `catalyst`, `sample`), homonym acronym clashes (e.g., `DFT` = Density Functional Theory vs. Discrete Fourier Transform), distinct physical/experimental scopes, and cross-paper relation polarity conflicts. Supports `--base-graph` incremental updates preserving existing node IDs.
4. **Executable Graph Query Engine (`kg_query_engine.py`)**: Runs `>= 4` verifiable queries over `knowledge_graph.json` returning matched subgraphs, multi-hop paths, verbatim supporting evidence, and explicit `indeterminable_relations[]` (such as cross-paper head-to-head superiority when experimental conditions differ).
5. **Multi-Format Export & Harbor Contract Validation (`kg_export_and_validate.py`)**: Exports GraphML (`.graphml`), Mermaid (`.mmd`), Markdown audit report (`kg_report.md`), optional PNG preview (`kg_preview.png`), and validates `/app/output/result.json` against `/input/case.json`.

## Directory Layout
```text
reading-15-literature-kg-builder/
├── SKILL.md                         # Skill definition & agent execution workflow
├── GITHUB_URL.txt                   # Public GitHub link for competition verification
├── README.md                        # Package overview & usage guide
├── scripts/
│   ├── kg_schema.py                 # Ontology, acronym parser & generic-term guardrails
│   ├── ingest_corpus.py             # Multi-paper & JATS XML ingestion + metadata isolation
│   ├── kg_verify_grounding.py       # Verbatim quote & fabricated-page grounding verifier
│   ├── kg_align_and_merge.py        # Conservative alignment, conflict registry & incremental merge
│   ├── kg_query_engine.py           # Executable multi-hop, conflict & indeterminable query engine
│   └── kg_export_and_validate.py    # GraphML/Mermaid/Markdown/PNG export + Harbor validator
├── references/
│   ├── ontology_and_schema.md       # Node/edge JSON schemas & output_contract mapping
│   └── alignment_and_conflict_rules.md  # Merge vs. non-merge & incremental update rules
└── examples/
    ├── minimal_example.md           # Illustrative two-paper input, commands & example output
    └── self_test.py                 # Zero-dependency end-to-end verification suite
```

## Requirements & Dependencies
- **Minimum**: Python 3.8+ standard library (runs all 6 scripts and `examples/self_test.py` with zero external packages).
- **Optional**: `matplotlib` (used solely to render `kg_preview.png`; gracefully skipped if absent).

## Quick Verification
```bash
python3 examples/self_test.py
```

## License
MIT License.
