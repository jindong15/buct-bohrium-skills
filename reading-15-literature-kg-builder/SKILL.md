---
name: literature-kg-builder
description: Multi-paper scientific literature knowledge graph construction, conservative cross-paper entity alignment, JATS XML formula & verbatim provenance grounding, incremental graph updates, executable multi-hop & conflict-aware querying, and multi-format export (JSON, GraphML, Mermaid, Markdown). Designed for evidence-anchored scientific corpora with corpus-manifest.json, primary/secondary-material.json, and secondary-publisher.xml. Use whenever constructing, aligning, verifying, or querying scientific literature knowledge graphs.
---

# Literature Knowledge Graph Builder Skill

A deterministic, evidence-anchored workflow for building **multi-paper scientific knowledge graphs** with strict provenance grounding (`source_id`, JATS `paragraph_id`, verbatim quotes), conservative cross-paper entity alignment (explicit merge justifications AND non-merge conflict registries), incremental update stability, and real executable graph queries.

---

## When to Use This Skill

Invoke this Skill for any task requiring:
- Extracting typed scientific entities (`Researcher`, `Material`, `Method`, `Task`, `Dataset`, `Metric`, `Finding`, `Condition`, `Model_or_System`, `Software_or_Tool`, `Concept`) and directional, condition-qualified relations from one or more papers.
- Handling multi-paper corpora (`corpus-manifest.json`, `primary-material.json`, `secondary-material.json`, `material.json`, `secondary-publisher.xml`) while strictly isolating each paper's DOI/title/authors and verifying linearized inline formulas against original JATS XML.
- Conservative cross-paper entity alignment that merges ONLY verified canonical/acronym matches while explicitly blocking and logging generic-term, physical-instance, experimental-condition, and homonym conflicts.
- Running `>= 3` real, reproducible graph queries returning matched subgraphs, verbatim supporting evidence, and explicit `indeterminable` relations.
- Incremental graph updates preserving existing node IDs and exporting readable GraphML, Mermaid, JSON, and Markdown audit reports.

---

## Non-Negotiable Grounding & Scientific Integrity Rules

1. **Read Actual Corpus Files First**: Always run `scripts/ingest_corpus.py` on `/input` before extracting a single entity. Root `doi`/`title`/`authors` in `/input/case.json` belong ONLY to the primary paper — NEVER copy them onto the secondary paper.
2. **No Fabricated PDF Page Numbers**: When `input_boundaries.has_pdf_pages` is `false` (the standard JATS multi-paper package), locations MUST use `(source_id, paragraph_id, quote)`. **NEVER** invent `"page 1"` or attach `"page"`/`"page_number"` fields.
3. **Every Node & Edge Must Be Verbatim-Grounded**: Every substantive node and edge MUST have at least one provenance record whose `(source_id, paragraph_id)` exists in `corpus_index.json` and whose `quote` is a real verbatim substring of that paragraph. Never hallucinate concepts from background knowledge.
4. **Distinguish Author Claims from Cited Work**: Set `claim_origin` (`"author_self_report"` | `"cited_work"` | `"cross_paper_comparison"`) and `evidence_strength` (`"direct"` | `"comparative"` | `"indirect_cited"` | `"uncertain"`). Cited work MUST NOT be marked `"direct"`.
5. **Conservative Merging — Never Collapse Distinct Experiments**:
   - Generic terms (`model`, `method`, `baseline`, `sample`, `catalyst`, `dataset`, `experiment`, `accuracy`, etc.) across two papers MUST NOT be merged — identical generic words do not imply the same physical sample, model instance, dataset, or experimental setup.
   - Never collapse numeric findings or experimental conditions from two different papers into one conclusion.
   - Multiple file formats of the same paper (`JSON` + `Markdown`) do NOT count as cross-paper evidence; verify distinct `source_id`/DOI/content fingerprints via `corpus_index.json`.
6. **Respect Missing Modalities**: When image pixels, supplementary files, or raw clinical/experimental tables are not provided in `/input`, do NOT infer numbers from them — record the boundary honestly in `uncertainty` and `indeterminable_relations`.

---

## Bundled Scripts & Resources

Locate `SKILL_DIR` (`/skills/weekly-skill` in Harbor evaluation, or this file's parent directory):

| Relative Path | Purpose | Dependencies |
|---|---|---|
| `scripts/ingest_corpus.py` | Ingests `corpus-manifest.json`, `primary-material.json`, `secondary-material.json`, `material.json`, and JATS XML (`secondary-publisher.xml`) into canonical `corpus_index.json` + `corpus_digest.md`, isolating paper metadata and checking independent fingerprints & XML formulas. | Python 3.8+ stdlib |
| `scripts/kg_schema.py` | Canonical node/edge ontology, acronym parser, generic non-merge guardrail list, and fabricated-page regex. | Python 3.8+ stdlib |
| `scripts/kg_verify_grounding.py` | Deterministic verifier checking every node/edge `source_id`, `paragraph_id`, verbatim `quote`, dangling endpoints, fabricated PDF pages, multi-paper coverage, and `cited_work` integrity. | Python 3.8+ stdlib |
| `scripts/kg_align_and_merge.py` | Conservative cross-paper entity alignment & incremental-update engine (`--base-graph`), emitting `merge_decisions[]`, `non_merge_conflicts[]`, `uncertain_alignments[]`, and `relation_conflicts[]`. | Python 3.8+ stdlib |
| `scripts/kg_query_engine.py` | Real executable graph query engine running `>= 4` scientific queries (or custom `--queries`), returning subgraphs, multi-hop paths, verbatim evidence, and `indeterminable_relations[]`. | Python 3.8+ stdlib |
| `scripts/kg_export_and_validate.py` | Exports `knowledge_graph.graphml`, `knowledge_graph.mmd`, `kg_report.md`, optional `kg_preview.png`, and validates `/app/output/result.json` against `/input/case.json`. | Stdlib + optional `matplotlib` |
| `references/ontology_and_schema.md` | Complete node/edge JSON schema, provenance format, and Harbor `output_contract` mapping guide. | Reference doc |
| `references/alignment_and_conflict_rules.md` | Formal rules for safe merges, non-merge conflicts, relation polarity conflicts, and incremental ID stability. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative two-paper input, commands, and clearly labeled example output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test suite exercising all 6 scripts (including incremental update & negative tests). | Python 3.8+ stdlib |

---

## Step-by-Step Execution Workflow

Work inside `/app/work` and deliver final outputs to `/app/output`.

### Step 1 — Ingest Corpus, Isolate Metadata & Audit JATS XML (1 call)

1. Read `/input/task.md` and `/input/case.json` completely to confirm `case_id`, required `output_contract` fields, and any topic-specific queries or entity types.
2. Run deterministic corpus ingestion:
   ```bash
   SKILL_DIR="/skills/weekly-skill"
   mkdir -p /app/work/kg /app/output
   python3 "$SKILL_DIR/scripts/ingest_corpus.py" \
     --input-dir /input \
     --out-dir /app/work/kg
   ```
3. Inspect `/app/work/kg/corpus_index.json` and `/app/work/kg/corpus_digest.md`:
   - Confirm each paper's distinct `source_id`, `doi`, `title`, `authors`, `license`, and `distinct_paper_count`.
   - Confirm `input_boundaries.has_pdf_pages` and `location_scheme` (`jats_paragraph_id`).
   - Check `xml_formula_audits[]` whenever `secondary-publisher.xml` contains formulas/subscripts/superscripts that were linearized in JSON.

### Step 2 — Extract Evidence-Anchored Per-Paper Candidate KG

Read `/app/work/kg/corpus_digest.md` carefully (and consult `xml_formula_audits` for formula fidelity), then author `/app/work/kg/candidate_kg.json` following `references/ontology_and_schema.md`:
- Keep per-paper extracted nodes distinct first (prefixing IDs by paper, e.g., `p1_m_gnn`, `p2_m_gnn`, `p1_mat_cat`, `p2_mat_cat`) so `kg_align_and_merge.py` can transparently audit every cross-paper merge vs. non-merge decision!
- Include paper-specific `Condition`, `Finding`, `Metric`, `Dataset`/`Material`, `Method`/`Model_or_System`, `Task`, and `Researcher` nodes for **BOTH** independent papers.
- Set `instance_scope` on physical samples, custom experimental setups, or paper-specific baselines (e.g., `"paper1_sample_batch_A"`) so they are explicitly protected against accidental merging.
- Attach exact verbatim short quotes (copied verbatim from `corpus_digest.md`) with `(source_id, paragraph_id, quote)` to **every** node and edge.
- Distinguish `claim_origin: "author_self_report"` vs. `"cited_work"`, and attach `conditions` to every quantitative `ACHIEVES` / `OUTPERFORMS` / `CONTRADICTS` edge.

### Step 3 — Run Verbatim Grounding Verification (Zero-Hallucination Gate)

```bash
python3 "$SKILL_DIR/scripts/kg_verify_grounding.py" \
  --kg /app/work/kg/candidate_kg.json \
  --corpus-index /app/work/kg/corpus_index.json \
  --out /app/work/kg/grounding_check_raw.json
```
- Fix every single reported error (misspelled `paragraph_id`, inaccurate quote, dangling edge, or missing paper coverage) until `passed: true` and `quote_verification_rate == 1.0`.

### Step 4 — Conservative Cross-Paper Alignment & Conflict Registry

Run `kg_align_and_merge.py` (or incremental mode with `--base-graph` when adding a new paper to an existing KG):
```bash
python3 "$SKILL_DIR/scripts/kg_align_and_merge.py" \
  --incoming /app/work/kg/candidate_kg.json \
  --out /app/work/kg/knowledge_graph.json
```
Inspect `merge_decisions[]`, `non_merge_conflicts[]`, `uncertain_alignments[]`, and `relation_conflicts[]` in `/app/work/kg/knowledge_graph.json`. Re-verify grounding on the aligned graph:
```bash
python3 "$SKILL_DIR/scripts/kg_verify_grounding.py" \
  --kg /app/work/kg/knowledge_graph.json \
  --corpus-index /app/work/kg/corpus_index.json \
  --out /app/work/kg/grounding_check_aligned.json
```

### Step 5 — Execute Real Graph Queries (`>= 3` Verifiable Queries)

If `/input/task.md` or `/input/case.json` asks specific questions, encode them into `/app/work/kg/custom_queries.json` (plus keep our 4 standard structural/conflict/indeterminable queries); otherwise run the built-in 4-query suite directly:
```bash
python3 "$SKILL_DIR/scripts/kg_query_engine.py" \
  --kg /app/work/kg/knowledge_graph.json \
  --out /app/work/kg/query_results.json
```
Verify that every query has a non-empty executable `query_spec`, real matched `subgraph`, verbatim `supporting_evidence[]`, and honest `indeterminable_relations[]` wherever the corpus does not support a conclusion.

### Step 6 — Export Readable Formats, Assemble `/app/output/result.json` & Validate

1. Copy `/app/work/kg/knowledge_graph.json` and `/app/work/kg/query_results.json` to `/app/output/`.
2. Assemble `/app/output/result.json` satisfying **every key in `/input/case.json`'s `output_contract`** plus `case_id`, `status`, `documents` (per-paper isolated metadata), `knowledge_graph` (or node/edge/alignment/conflict sections per contract), `queries` (`>= 3` executed results), `sources` (with `location_scheme: "jats_paragraph_id"`), `uncertainty` (missing images/supplements/raw data, `uncertain_alignments`, unreported items), and `change_records` (alignment merges, non-merge blocks, XML formula checks).
3. Export GraphML, Mermaid, Markdown report, optional PNG preview, AND run the final deterministic validation gate in one command:
   ```bash
   python3 "$SKILL_DIR/scripts/kg_export_and_validate.py" \
     --kg /app/output/knowledge_graph.json \
     --corpus-index /app/work/kg/corpus_index.json \
     --queries /app/output/query_results.json \
     --export-dir /app/output \
     --result /app/output/result.json \
     --case /input/case.json \
     --report-out /app/work/kg/validation_report.json
   ```
   Iterate on any error until `passed: true` and `error_count: 0`.

---

## Limitations & Failure Boundaries

- **Text-Only JATS Corpora**: Images, supplementary tables, and raw underlying experimental datasets are absent when `has_image_pixels == false`; no values are inferred from unprovided artifacts.
- **Unverified Bare Acronyms**: Two papers sharing a short acronym (e.g., `DFT`, `CNN`) without matching full definitions are placed in `uncertain_alignments[]` rather than silently merged.
- **Single-Paper or Duplicate-Format Inputs**: `ingest_corpus.py` fingerprints normalized paragraph text per document; if two files are merely different formats of the same paper, `has_independent_multi_paper` is set to `false` and flagged honestly in `uncertainty`.
