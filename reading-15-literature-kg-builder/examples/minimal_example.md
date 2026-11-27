# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**
> The two-paper synthetic corpus and outputs below are minimal examples created purely to illustrate the directory contract, script invocations, and JSON/GraphML/Mermaid artifacts. They do not represent official hidden test cases or formal evaluation scores.

---

## 1. Illustrative Input Directory (`/input/`)

- `/input/case.json`: `{"case_id": "example-kg-001", "output_contract": {"required_fields": ["documents", "knowledge_graph", "queries", "merge_decisions", "non_merge_conflicts"]}}`
- `/input/corpus-manifest.json`: lists two distinct papers (`paper_p1` with DOI `10.0000/demo.p1` and `paper_p2` with DOI `10.0000/demo.p2`, distinct authors, hashes, licenses)
- `/input/primary-material.json`: Paper 1 JATS paragraphs (`p1_001`, `p1_002`, ...)
- `/input/secondary-material.json`: Paper 2 JATS paragraphs (`p2_001`, `p2_002`, ...)
- `/input/material.json`: Combined paragraph index
- `/input/secondary-publisher.xml`: Original JATS XML preserving `<sub>`/`<sup>`/`<inline-formula>`

---

## 2. Complete Invocation Commands

```bash
SKILL_DIR="/skills/weekly-skill"   # or local path to reading-15-literature-kg-builder
mkdir -p /app/work/kg /app/output

# 1. Ingest multi-paper corpus, isolate metadata, and audit JATS XML formulas
python3 "$SKILL_DIR/scripts/ingest_corpus.py" \
  --input-dir /input \
  --out-dir /app/work/kg

# 2. (Agent builds /app/work/kg/candidate_kg.json strictly from /app/work/kg/corpus_digest.md)

# 3. Verify 100% verbatim provenance grounding & zero fabricated PDF page numbers
python3 "$SKILL_DIR/scripts/kg_verify_grounding.py" \
  --kg /app/work/kg/candidate_kg.json \
  --corpus-index /app/work/kg/corpus_index.json \
  --out /app/work/kg/grounding_raw.json

# 4. Run conservative cross-paper alignment & conflict registry
python3 "$SKILL_DIR/scripts/kg_align_and_merge.py" \
  --incoming /app/work/kg/candidate_kg.json \
  --out /app/output/knowledge_graph.json

# 5. Execute >= 4 real verifiable graph queries (subgraphs + evidence + indeterminable)
python3 "$SKILL_DIR/scripts/kg_query_engine.py" \
  --kg /app/output/knowledge_graph.json \
  --out /app/output/query_results.json

# 6. Export GraphML, Mermaid, Markdown report, optional PNG, and validate /app/output/result.json
python3 "$SKILL_DIR/scripts/kg_export_and_validate.py" \
  --kg /app/output/knowledge_graph.json \
  --corpus-index /app/work/kg/corpus_index.json \
  --queries /app/output/query_results.json \
  --export-dir /app/output \
  --result /app/output/result.json \
  --case /input/case.json \
  --report-out /app/work/kg/validation_report.json
```

---

## 3. Illustrative Output Excerpt (`/app/output/result.json`) — `[EXAMPLE]`

```json
{
  "case_id": "example-kg-001",
  "status": "success",
  "documents": [
    {"source_id": "paper_p1", "doi": "10.0000/demo.p1", "title": "Graph Neural Networks for CO2 Adsorption Screening"},
    {"source_id": "paper_p2", "doi": "10.0000/demo.p2", "title": "GNN Surrogates for MOF Separation under Humid Flue Gas"}
  ],
  "merge_decisions": [
    {
      "canonical_id": "p1_method_gnn",
      "canonical_name": "Graph Neural Network (GNN)",
      "merged_surface_name": "GNN",
      "sources_combined": ["paper_p1", "paper_p2"],
      "rationale": "Acronym 'GNN' matches explicit expansion in peer node"
    }
  ],
  "non_merge_conflicts": [
    {
      "node_a": {"id": "p1_mat_catalyst", "name": "catalyst", "sources": ["paper_p1"]},
      "node_b": {"id": "p2_mat_catalyst", "name": "catalyst", "sources": ["paper_p2"]},
      "conflict_type": "generic_term_different_instance",
      "decision": "kept_separate"
    }
  ],
  "queries": [
    {
      "query_id": "Q1_cross_paper_shared_concepts",
      "status": "answered",
      "answer_summary": "Found 1 evidence-backed canonical concept(s) shared across independent papers: Graph Neural Network (GNN) (Method)."
    },
    {
      "query_id": "Q4_cross_paper_direct_comparison",
      "status": "indeterminable",
      "answer_summary": "Indeterminable: No direct head-to-head comparative evidence links Paper 1's and Paper 2's methods/materials under identical experimental conditions, datasets, or samples."
    }
  ],
  "sources": {"location_scheme": "jats_paragraph_id", "has_pdf_pages": false},
  "uncertainty": ["No image pixels, supplementary tables, or raw experimental data are provided."],
  "change_records": [{"action": "jats_xml_formula_check", "detail": "Verified CO_{2} subscript from secondary-publisher.xml"}]
}
```

---

## 4. Running the Built-in Self-Test

```bash
python3 examples/self_test.py
```
