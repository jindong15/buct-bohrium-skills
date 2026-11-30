---
name: nanopublication-builder
description: Scientific Nanopublication authoring, atomic claim decomposition, minimal sufficient verbatim evidence binding (direct evidence vs indirect inference), full provenance metadata chaining, deterministic quality auditing (overbroad claims, missing qualifiers, subject/direction errors), and machine-readable four-graph TriG (.trig) & JSON-LD (.jsonld) serialization. Use whenever converting scientific papers into verifiable Nanopublications.
---

# Nanopublication Builder Skill (Reading 14)

Decomposes scientific literature findings into **atomic, independently verifiable Nanopublications** with minimal sufficient verbatim evidence, complete provenance chains (paper, authors, year, DOI/version, location), controlled predicates, and valid machine-readable **TriG (four named graphs: `:Head`, `:assertion`, `:provenance`, `:pubinfo`)** + **JSON-LD** exports.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Source First**: Read `/input/task.md` and `/input/case.json` completely; satisfy every exact field in `output_contract` plus `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.
2. **Atomic Claims Only**: Never dump an entire paragraph or multi-clause summary into one assertion. Split compound sentences (`and`, `whereas`, `while`, `however`, `respectively`) into single-verifiable `(subject, predicate, object, conditions, polarity)` assertions.
3. **Minimal Sufficient Verbatim Evidence**: Attach the shortest verbatim quote that strictly suffices to verify the assertion, anchored to `(source_id, paragraph_id/page)`. Explicitly distinguish `evidence_type: "direct_experimental"` vs `"statistical_analysis"` vs `"indirect_inference"` vs `"cited_claim"`.
4. **Controlled Predicate Vocabulary & Quality Checks**: Map predicates to the controlled vocabulary in `references/controlled_vocabulary_and_spec.md`, flag overbroad claims, missing conditions, conflicting assertions, or missing bibliographic metadata (`"unreported"`—never fabricate DOIs/years/authors).
5. **Deterministic Four-Graph Serialization**: Run `scripts/nanopub_build_and_validate.py` to audit every assertion against the indexed source text, generate valid `.trig` and `.jsonld` Nanopublications, and validate `/app/output/result.json`.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/ingest_paper_sources.py` | Ingests PDF/JSON/XML/Markdown/TXT from `/input/` into `source_index.json` (paragraph anchors, bibliographic metadata, `has_pdf_pages`) + `source_digest.md`. | Stdlib + optional `pymupdf` |
| `scripts/nanopub_build_and_validate.py` | Audits atomic claim granularity, controlled predicates, verbatim minimal-sufficient evidence, direct vs cited distinction, provenance completeness, deduplication; compiles valid four-graph **TriG** (`.trig`) & **JSON-LD** (`.jsonld`); validates `/app/output/result.json` against `/input/case.json`. | Python 3.8+ stdlib |
| `references/controlled_vocabulary_and_spec.md` | Controlled predicate URIs, Nanopublication 4-graph template (`np:`, `prov:`, `pav:`), atomicity & minimal-sufficiency rubric. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative input, commands, and clearly labeled example Nanopublication output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test verifying ingestion, atomicity/grounding/overbroad-claim checks, TriG/JSON-LD export, and contract validation. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Ingest Source Corpus & Bibliographic Metadata (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/np /app/output
python3 "$SKILL_DIR/scripts/ingest_paper_sources.py" \
  --input-dir /input \
  --out-dir /app/work/np
```
Inspect `/app/work/np/source_digest.md` and `/app/work/np/source_index.json` for exact `paragraph_id`s, DOI, authors, year, and `has_pdf_pages`.

### Step 2 — Decompose Atomic Claims & Bind Minimal Evidence (`/app/work/np/nanopubs_input.json`)
For each key scientific claim in the paper, create one atomic entry:
- `nanopub_id`: deterministic ID (`np_001`, `np_002`, ...)
- `assertion`: `{subject, predicate, object, conditions, qualifier, polarity ("positive"|"negative"|"neutral"), claim_text}`
- `evidence`: `{evidence_type ("direct_experimental"|"statistical_analysis"|"indirect_inference"|"cited_claim"), source_id, paragraph_id, quote, confidence_rationale}`
- `provenance`: `{paper_title, authors[], year, doi, version_or_license}` (mark missing metadata `"unreported"`)

### Step 3 — Compile TriG/JSON-LD, Run Quality Gate & Validate Contract (Mandatory)
Assemble `/app/output/result.json` with all `output_contract` fields + `case_id` + `status`/`sources`/`uncertainty`/`change_records`, then run:
```bash
python3 "$SKILL_DIR/scripts/nanopub_build_and_validate.py" \
  --source-index /app/work/np/source_index.json \
  --nanopubs /app/work/np/nanopubs_input.json \
  --export-dir /app/output \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/np/validation_report.json
```
Fix every error (unverified evidence quote, compound/overbroad assertion, missing provenance field, `cited_claim` mislabeled as direct, missing `output_contract` key) until `passed: true` and `error_count: 0`.
