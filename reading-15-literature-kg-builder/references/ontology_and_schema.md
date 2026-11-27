# Ontology, Provenance Schema & Harbor Contract Mapping

This reference defines the exact JSON structures used across `ingest_corpus.py`, `kg_verify_grounding.py`, `kg_align_and_merge.py`, `kg_query_engine.py`, and `kg_export_and_validate.py`.

---

## 1. Node Schema (`nodes[]`)

```json
{
  "id": "p1_method_dft",
  "name": "Density Functional Theory (DFT)",
  "type": "Method",
  "aliases": ["DFT", "density functional theory"],
  "instance_scope": null,
  "description": "Concise grounded description strictly from text",
  "provenance": [
    {
      "source_id": "paper_primary",
      "paragraph_id": "p0012",
      "section": "Methods",
      "quote": "Electronic structures were calculated using Density Functional Theory (DFT) with PBE functional."
    }
  ]
}
```

### Allowed Node Types (`ALLOWED_NODE_TYPES`)
- `Researcher` — paper authors or explicitly cited investigators
- `Material` — chemical compounds, polymers, catalysts, biological specimens
- `Method` — experimental, computational, or analytical procedures
- `Task` — scientific problem or application task
- `Dataset` — named datasets, corpora, benchmarks, or cohorts
- `Metric` — quantitative evaluation criteria or physical observables
- `Finding` — concrete paper-scoped empirical result or conclusion (NEVER merged across papers)
- `Condition` — temperature, pressure, hyperparameters, sample size, hardware, protocol constraints (NEVER merged across papers)
- `Model_or_System` — named computational models, architectures, or engineered systems
- `Software_or_Tool` — named software packages, simulators, instruments
- `Concept` — scientific phenomenon, physical law, or domain concept

---

## 2. Edge Schema (`edges[]`)

```json
{
  "id": "e_p1_001",
  "source": "p1_method_dft",
  "relation": "ACHIEVES",
  "target": "p1_finding_bandgap",
  "conditions": "PBE functional, 500 eV cutoff, 300 K",
  "claim_origin": "author_self_report",
  "evidence_strength": "direct",
  "provenance": [
    {
      "source_id": "paper_primary",
      "paragraph_id": "p0019",
      "section": "Results",
      "quote": "DFT-PBE calculations achieved a predicted band gap of 2.14 eV at 500 eV cutoff."
    }
  ]
}
```

### Allowed Relation Types (`ALLOWED_EDGE_TYPES`)
`USES`, `EVALUATES_ON`, `MEASURED_BY`, `ACHIEVES`, `COMPARES_WITH`, `OUTPERFORMS`, `SUPPORTS`, `CONTRADICTS`, `EXTENDS`, `DERIVES_FROM`, `PART_OF`, `APPLIES_TO`, `REPORTS`, `AUTHORED_BY`, `UNDER_CONDITION`, `CITED_CLAIM`.

### `claim_origin` vs. `evidence_strength` Matrix

| `claim_origin` | Valid `evidence_strength` | Meaning |
|---|---|---|
| `author_self_report` | `direct` / `comparative` / `uncertain` | Directly reported or measured in the paper's own experiments/methods. |
| `cited_work` | `indirect_cited` / `uncertain` | Summarized or attributed to a prior reference (**NEVER** label `direct`). |
| `cross_paper_comparison` | `comparative` / `uncertain` | Explicitly documented cross-paper relation supported by anchors from both papers. |

---

## 3. Provenance Location Rule (JATS vs. PDF)
- For the Harbor multi-paper package (`corpus-manifest.json` + `primary/secondary-material.json` + `secondary-publisher.xml`), `input_boundaries.has_pdf_pages` is `false`.
- Every provenance item MUST contain `source_id`, `paragraph_id` (exact JATS paragraph ID), and verbatim `quote`.
- **Forbidden fields when `has_pdf_pages == false`**: `page`, `page_number`, `pdf_page`, or text strings claiming `"page 1"` / `"第1页"`.

---

## 4. Mapping to `/app/output/result.json`
Always read `/input/case.json` and include:
1. `case_id`: exact value from `/input/case.json`
2. **Every key listed in `output_contract`** with exact expected types
3. `status`: `"success"` | `"partial"` | `"unable_to_determine"` | `"refused"`
4. `documents`: distinct per-paper metadata from `corpus_index.json` (DOI, title, authors, license, hash isolated per paper)
5. `knowledge_graph` (nodes, edges, `merge_decisions`, `non_merge_conflicts`, `uncertain_alignments`, `relation_conflicts`)
6. `queries`: `>= 3` executed query objects from `query_results.json`
7. `sources`, `uncertainty`, `change_records`, and `artifacts` (pointing to `knowledge_graph.json`, `knowledge_graph.graphml`, `knowledge_graph.mmd`, `kg_report.md`, and optional `kg_preview.png`)
