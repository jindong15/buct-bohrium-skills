---
name: intro-related-work-writer
description: Evidence-grounded academic Introduction and Related Work drafting workflow enforcing concrete research motivation (zero empty clichés), taxonomy/dimension-based Related Work grouping and synthesis, citation-derived research gap formulation, 1-to-1 contribution-to-evidence alignment, zero hallucinated citations, and Harbor output_contract validation. Use when drafting or auditing Introduction and Related Work sections.
---

# Introduction & Related Work Writing Skill (Writing 08)

Drafts publication-ready **Introduction** and **Related Work** sections anchored strictly to provided research materials, enforcing **thematic taxonomy grouping** (never chronological laundry lists), **evidence-derived research gaps**, **1-to-1 verifiable contributions**, and **100% real citation grounding**.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Evidence Bank First**: Read `/input/task.md` and `/input/case.json`, then run `scripts/intro_evidence_auditor.py --mode index` to build the authoritative `evidence_bank.json` of all provided references, methods, figures, and results.
2. **Concrete Motivation, Zero Empty Fillers**: Ground the opening in concrete technical constraints, trade-offs, or unresolved scientific failures—avoid generic filler openings (e.g., *"In recent years, X has attracted widespread attention"*).
3. **Taxonomy-Grouped Related Work**: Organize prior literature into `>= 2` explicit methodological or problem-setting routes/dimensions and compare their trade-offs, applicability conditions, and limitations on common axes. Never dump a chronological "Author A did X; Author B did Y" list.
4. **Evidence-Derived Research Gap**: Derive the research gap explicitly from documented shared limitations, uncovered regimes, or conflicting findings in cited prior works; label any interpretive author judgment explicitly.
5. **1-to-1 Contribution Alignment & Zero Fabricated Citations**: Every contribution bullet MUST map to an actual method, dataset, figure, or quantitative result present in `/input/`. Every citation key in the draft MUST exist in `evidence_bank.json`—never invent references.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/intro_evidence_auditor.py` | `--mode index` harvests all citation keys, literature records, and paper method/result artifacts from `/input/` into `evidence_bank.json`. `--mode verify` audits the drafted manuscript + taxonomy matrix + gap derivation + contribution-to-evidence map for zero hallucinated citations, four-section completeness, taxonomy synthesis, 1-to-1 contribution grounding, and Harbor `output_contract` compliance. | Python 3.8+ stdlib |
| `references/synthesis_and_gap_templates.md` | Reusable Related Work taxonomy matrix template, gap derivation pattern, and contribution-evidence mapping rubric. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative input, commands, and clearly labeled example output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test verifying corpus indexing, valid synthesis pass, and deterministic rejection of hallucinated citations or unmapped contributions. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Index Provided Literature & Method/Result Materials (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/intro /app/output
python3 "$SKILL_DIR/scripts/intro_evidence_auditor.py" \
  --mode index \
  --input-dir /input \
  --out /app/work/intro/evidence_bank.json
```
Review `/app/work/intro/evidence_bank.json` to confirm valid citation keys (`available_citation_keys[]`), key works, and the paper's actual methods/results/figures.

### Step 2 — Build Taxonomy Matrix, Draft Manuscript & Map Provenance
1. Group the provided literature into explicit routes/dimensions (`related_work_taxonomy[]`: `group_name`, `comparison_dimensions`, `cited_keys[]`, `shared_limitations`).
2. Derive the concrete `research_gap` directly referencing those `shared_limitations` and `cited_keys[]`.
3. Write the editable manuscript `/app/output/intro_and_related_work.md` covering all 4 cohesive parts (Background, Grouped Related Work, Research Gap, Contributions) with claim-level citations `[@key]` or `[N]`.
4. Save `/app/work/intro/draft_bundle.json` containing `manuscript_text`, `related_work_taxonomy[]`, `gap_derivation`, `contributions_map[]` (`contribution`, `evidence_source`, `verified_in_input`), `author_judgment_flags[]`, and `material_gaps[]`.
5. Assemble `/app/output/result.json` covering all `output_contract` keys + `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Citation & Contribution Audit (Mandatory Gate)
```bash
python3 "$SKILL_DIR/scripts/intro_evidence_auditor.py" \
  --mode verify \
  --evidence-bank /app/work/intro/evidence_bank.json \
  --bundle /app/work/intro/draft_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/intro/audit_report.json
```
Resolve every reported error (hallucinated citation key, missing taxonomy grouping, unmapped contribution, missing section, or missing `output_contract` key) until `passed: true` and `error_count: 0`.
