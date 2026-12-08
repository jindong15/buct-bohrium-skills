---
name: intro-related-work-writer
description: Evidence-grounded academic Introduction and Related Work drafting workflow enforcing concrete research motivation (zero empty clichés), taxonomy/dimension-based Related Work grouping and synthesis (catching chronological laundry lists), multi-format citation indexing (.bib/.ris/.json/.md) with compact evidence_digest.md, citation-derived research gap formulation, 1-to-1 contribution-to-evidence alignment, zero hallucinated citations, and Harbor output_contract validation. Use when drafting or auditing Introduction and Related Work sections.
---

# Introduction & Related Work Writing Skill (Writing 08 — v2)

Drafts publication-ready **Introduction** and **Related Work** sections anchored strictly to provided research materials, enforcing **thematic taxonomy grouping** (never chronological laundry lists), **evidence-derived research gaps**, **1-to-1 verifiable contributions**, and **100% real citation grounding**.

---

## Core Operating Rules (Non-Negotiable)

1. **Index & Read Digest First**: Read `/input/task.md` and `/input/case.json`, run `scripts/intro_evidence_auditor.py --mode index`, and read `evidence_digest.md` first for all `available_citation_keys[]`, indexed figures/tables, and `contract_keys_hint`.
2. **Concrete Motivation, Zero Empty Fillers**: Ground the opening in concrete technical constraints, trade-offs, or unresolved scientific failures—avoid generic filler openings (e.g., *"In recent years, X has attracted widespread attention"*).
3. **Taxonomy-Grouped Related Work**: Organize prior literature into `>= 2` explicit methodological or problem-setting routes/dimensions and compare their trade-offs, applicability conditions, and limitations on common axes. Never dump a chronological *"In 2019... In 2020... In 2021..."* laundry list.
4. **Evidence-Derived Research Gap**: Derive the research gap explicitly from documented shared limitations, uncovered regimes, or conflicting findings in cited prior works; label any interpretive author judgment explicitly.
5. **1-to-1 Contribution Alignment & Zero Fabricated Citations**: Every contribution bullet MUST map to an actual method, dataset, figure, or quantitative result present in `/input/`. Every citation key MUST exist in `evidence_bank.json`. Write `/app/output/intro_and_related_work.md` once and pass `--manuscript` to `--mode verify`.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/intro_evidence_auditor.py` | `--mode index` harvests `.bib`/`.ris`/`.json`/`.md`/`.txt` citations plus figure/table & quantitative artifacts into `evidence_bank.json` and compact `evidence_digest.md` (`<= 3 KB`). `--mode verify` audits `--manuscript` + taxonomy matrix + gap derivation + contribution-to-evidence map against Harbor `output_contract`, flagging chronological laundry lists & hallucinated keys. | Python 3.8+ stdlib |
| `references/synthesis_and_gap_templates.md` | Reusable Related Work taxonomy matrix template, gap derivation pattern, and contribution-evidence mapping rubric. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative input, commands, and clearly labeled example output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test verifying `.bib`/`.ris`/`.md` indexing, `--manuscript` verification, chronological-list warnings, and hallucinated-citation rejection. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Index Provided Literature & Read Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/intro /app/output
python3 "$SKILL_DIR/scripts/intro_evidence_auditor.py" \
  --mode index \
  --input-dir /input \
  --digest-out /app/work/intro/evidence_digest.md \
  --out /app/work/intro/evidence_bank.json
```
Read `/app/work/intro/evidence_digest.md` to confirm `available_citation_keys[]`, `indexed_artifacts[]`, and `contract_keys_hint`.

### Step 2 — Draft Manuscript & Assemble `/app/output/result.json`
1. Write the editable manuscript `/app/output/intro_and_related_work.md` covering all 4 cohesive parts (Motivation, Taxonomy-Grouped Related Work, Evidence-Derived Gap, Contributions) with claim-level citations `[@key]` or `[N]`.
2. Populate `/app/output/result.json` covering all `output_contract` keys (including `related_work_taxonomy[]`, `gap_derivation`, `contributions_map[]`) plus `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Citation & Contribution Audit (Mandatory Gate)
```bash
python3 "$SKILL_DIR/scripts/intro_evidence_auditor.py" \
  --mode verify \
  --evidence-bank /app/work/intro/evidence_bank.json \
  --manuscript /app/output/intro_and_related_work.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/intro/audit_report.json
```
*(Or pass `--bundle /app/work/intro/draft_bundle.json` if keeping a separate bundle JSON.)* Resolve every error/warning until `passed: true` and `error_count: 0`.
