---
name: literature-kg-builder
description: Multi-paper scientific literature knowledge graph construction, conservative cross-paper entity alignment, JATS XML formula & verbatim provenance grounding, incremental updates, executable multi-hop/conflict querying, and multi-format export (JSON, GraphML, Mermaid, Markdown). Orchestrated via a lean 2-phase pipeline tailored for Harbor's token & turn budget.
---

# Literature Knowledge Graph Builder (`reading-15` v2)

Builds **evidence-anchored, multi-paper scientific knowledge graphs** with isolated paper metadata, conservative entity alignment, non-merge conflict registries, real executable graph queries, and full provenance in **3 compact steps**.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Metadata Isolation**: Read `/input/task.md` and `/input/case.json`. Root `doi`/`title`/`authors` belong ONLY to Paper 1—never copy them onto Paper 2.
2. **Never Read Giant Raw JSON First**: Read `/app/work/kg/kg_digest.md` (`<= 3 KB`) before inspecting `corpus_digest.md`.
3. **Zero Fabricated Page Numbers or Missing Data**: When `has_pdf_pages` is `false`, cite `(source_id, paragraph_id, quote)`—NEVER invent `"page 1"`. Log unprovided images, supplements, or raw datasets in `uncertainty`.
4. **Verbatim Grounding & Origin Separation**: Every node/edge MUST carry exact `(source_id, paragraph_id, quote)`. Set `claim_origin` (`author_self_report` vs `cited_work`) and `evidence_strength` accurately.
5. **Conservative Merging**: Keep paper-prefixed IDs (`p1_*`, `p2_*`) in `candidate_kg.json` so `kg_align_and_merge.py` transparently merges verified acronym/canonical pairs while blocking generic-term (`baseline model`) and homonym (`DFT`) clashes.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/kg_pipeline.py` | **Unified 2-phase orchestrator** (`--phase prep` & `--phase finish`) automating ingestion, `kg_digest.md`, raw/aligned grounding verification, alignment, 4+ executable queries, GraphML/Mermaid/MD/PNG export, and Harbor `output_contract` check. |
| `scripts/ingest_corpus.py`, `kg_schema.py`, `kg_verify_grounding.py`, `kg_align_and_merge.py`, `kg_query_engine.py`, `kg_export_and_validate.py` | Modular engines invoked automatically by `kg_pipeline.py` (or standalone when needed). |
| `references/ontology_and_schema.md`, `alignment_and_conflict_rules.md` | Exact JSON schemas, alignment/conflict rules, and `output_contract` guide. |
| `examples/self_test.py` | Zero-dependency end-to-end verification suite. |

---

## Fast 3-Step Workflow

### Step 1 — Run Unified Corpus Prep & Inspect Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/kg /app/output
python3 "$SKILL_DIR/scripts/kg_pipeline.py" --phase prep --input-dir /input --out-dir /app/work/kg
```
Read `/app/work/kg/kg_digest.md` (`<= 3 KB`), then inspect `corpus_digest.md` / `xml_formula_audits` as needed.

### Step 2 — Extract `candidate_kg.json` & Initial `/app/output/result.json`
Write `/app/work/kg/candidate_kg.json` (paper-prefixed nodes/edges with exact verbatim quotes per `references/ontology_and_schema.md`). Note that `kg_pipeline.py --phase finish` produces aligned `/app/output/knowledge_graph.json` and `/app/output/query_results.json`, then validates `/app/output/result.json`.

### Step 3 — Run Unified Verify + Align + Query + Export + Validate (1 call)
First run alignment & queries once or write `/app/output/result.json` referencing aligned outputs after an initial `--phase finish` pass (if `result.json` omits final aligned sections, assemble `result.json` from `/app/output/knowledge_graph.json` + `/app/output/query_results.json` and re-run `--phase finish`):
```bash
python3 "$SKILL_DIR/scripts/kg_pipeline.py" --phase finish \
  --kg /app/work/kg/candidate_kg.json \
  --corpus-index /app/work/kg/corpus_index.json \
  --work-dir /app/work/kg \
  --export-dir /app/output \
  --case /input/case.json \
  --result /app/output/result.json
```
Fix any reported grounding or contract errors until `passed: true` and `error_count: 0`.
