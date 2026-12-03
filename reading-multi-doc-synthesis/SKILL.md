---
name: reading-multi-doc-synthesis
description: Structured multi-document comparison and evidence-anchored synthesis workflow. Ingests /input/comparison-workorder.json and all corpus papers with exact source_document_id and paragraph_id provenance, runs pre-synthesis comparability tests (task, metric, units, material, pollutant, budget), prevents pooling incompatible datasets/dyes, and deterministically validates matrix completeness and Harbor output_contract compliance.
---

# Multi-Document Comparison & Synthesis (`challenge-95061011`)

Produces **cell-anchored, comparability-gated synthesis matrices** across multiple scientific papers so every number, unit, conflict, and non-comparable condition traces directly back to `(source_document_id, paragraph_id)`.

---

## Core Operating Rules (Non-Negotiable)

1. **Read Workorder & Full Corpus First**: Inspect `/input/comparison-workorder.json`, `/input/case.json`, `/input/task.md`, and EVERY supplied corpus document. A single-paper summary never satisfies multi-document comparison.
2. **Test Comparability BEFORE Quantitative Synthesis**: Before ranking or pooling values, test comparability across:
   - **Task / objective**
   - **Evaluation metric & definition**
   - **Units** (log explicit unit-conversion records; never compare unnormalized mg/g vs %)
   - **Material / substrate / catalyst**
   - **Pollutant / dye / target analyte** (NEVER pool unlike datasets or dyes!)
   - **Budget / time / dosage / operating conditions**
3. **Cell-Level Provenance & Honest Nulls**: Every matrix cell MUST carry `(source_document_id, paragraph_id, quote)` (or exact table anchor). Distinguish `"not_reported"` explicitly from numeric `0` or negative results.
4. **Conflict Attribution Over Averaging**: When papers disagree in direction or magnitude, record explicit conflict items attributing the discrepancy to method, sample, dye/pollutant, unit, or experimental condition differences.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/ingest_multi_docs.py` | Discovers `comparison-workorder.json` + all corpus docs (JSON/DOCX/MD/TXT/PDF), indexes `(source_document_id, paragraph_id)`, extracts candidate metrics/units/materials/pollutants/tasks/budgets, flags cross-doc unit/condition mismatches, and emits compact `multi_doc_digest.md` (`<= 3 KB`). | Python 3.8+ stdlib (+ optional `pymupdf`) |
| `scripts/verify_synthesis_matrix.py` | Enforces 100% corpus document coverage, valid `(source_document_id, paragraph_id)` cell provenance, comparability gate before pooling, `"not_reported"` vs `0` discipline, and Harbor `output_contract` compliance. | Python 3.8+ stdlib |
| `references/synthesis_schema.md` | Common-field dictionary, 6-axis comparability test rules, and unit/conflict logging format. | Reference |
| `examples/self_test.py` | Zero-dependency test suite verifying workorder ingestion, incomparable-dye pooling rejection, provenance checks, and matrix completeness. | Python 3.8+ stdlib |

---

## Fast 3-Step Workflow

### Step 1 — Ingest Workorder & Corpus Into Compact Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/synth /app/output
python3 "$SKILL_DIR/scripts/ingest_multi_docs.py" \
  --input-dir /input \
  --out-dir /app/work/synth
```
Read `/app/work/synth/multi_doc_digest.md` (`<= 3 KB`) first, then inspect `corpus_paragraphs.json` for exact evidence spans.

### Step 2 — Run 6-Axis Comparability Gate & Assemble `/app/output/result.json`
Write `/app/output/result.json` with `case_id`, all declared `output_contract` keys, unified `comparison_matrix[]`, `comparability_checks[]` (explicitly partitioning comparable subsets vs noncomparable/excluded pairs), `conflict_analyses[]`, `status`, `sources`, `uncertainty`, and `change_records` (including unit normalization steps). Mirror a readable table to `/app/output/comparison_report.md`.

### Step 3 — Deterministic Matrix & Contract Validation (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_synthesis_matrix.py" \
  --index /app/work/synth/corpus_paragraphs.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/synth/validation_report.json
```
Fix all errors until `passed: true` and `error_count: 0`.
