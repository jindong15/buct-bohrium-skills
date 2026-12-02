---
name: academic-paper-writer
description: Evidence-grounded academic paper drafting and cross-section consistency workflow featuring multi-format material indexing (CSV/JSON/Markdown/BibTeX/figures), compact material_digest.md generation, 3-way consistency auditing (Abstract vs Results vs Tables/Figures), zero hallucinated numbers or citations, required-section & declaration completeness checks, and Harbor output_contract validation.
---

# Academic Paper Writing Skill (Writing 01)

Produces editable, publication-ready academic paper drafts (**写得实 · 引得对 · 全得起来 · 改得动**) where every number, unit, sample size, figure caption, and citation traces strictly to provided materials.

---

## Core Operating Rules (Non-Negotiable)

1. **Index All Materials & Contract First**: Read `/input/task.md` and `/input/case.json`, then run `paper_writer_toolkit.py --mode inspect`. Read the compact `material_digest.md` first to see every input file, quantitative table/metric, figure label, citation key, and required `output_contract` key.
2. **Ground Every Fact & Number (写得实)**: Every numeric metric, unit, sample size, error bar, and p-value in Abstract, Methods, Results, and Captions MUST come from `/input/` — never invent missing baselines or round casually.
3. **Claim-Level Real Citations (引得对)**: Every `[@key]` / `\cite{key}` MUST exist in the indexed bibliography and genuinely support its attached sentence. Never fabricate DOIs or decorative citations.
4. **Full Structure & 3-Way Cross-Section Consistency (全得起来)**: Cover all requested sections (Title, Abstract, Introduction, Methods, Results, Discussion, Conclusion, References, Data Availability / Ethics declarations); flag genuinely missing inputs in `uncertainty[]` instead of fabricating them. Verify Abstract metrics match Results and Tables identically.
5. **Editable Delivery (改得动)**: Save clean Markdown/LaTeX draft to `/app/output/manuscript.md` alongside a verifiable claim-to-material `provenance_map[]`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/paper_writer_toolkit.py` | `--mode inspect` (indexes all `/input/` data tables, stats, refs, figures, and emits compact `material_digest.md`); `--mode verify` (audits required sections, 3-way Abstract↔Results↔Input numeric alignment, zero hallucinated citations, provenance ledger, and Harbor `output_contract`). | Python 3.8+ stdlib |
| `references/paper_structure_and_consistency.md` | IMRaD section checklist, declaration templates, and 3-way consistency rules. | Reference |
| `examples/self_test.py` | Zero-dependency test verifying indexing, valid draft pass, and rejection of fabricated metrics, hallucinated citations, or missing sections. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Index Research Materials & Read Compact Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/paper /app/output
python3 "$SKILL_DIR/scripts/paper_writer_toolkit.py" \
  --mode inspect \
  --input-dir /input \
  --out-dir /app/work/paper
```
Read `/app/work/paper/material_digest.md` first.

### Step 2 — Draft Editable Manuscript & Provenance Map
1. Write the editable manuscript to `/app/output/manuscript.md` covering all sections specified by `/input/task.md`.
2. Save `/app/work/paper/paper_bundle.json` with `manuscript_text`, `abstract_metrics[]`, `provenance_map[]` (`claim`, `source_file`, `evidence_anchor`), and `missing_materials[]`.
3. Write `/app/output/result.json` with `case_id`, ALL `output_contract` fields, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Consistency & Contract Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/paper_writer_toolkit.py" \
  --mode verify \
  --index /app/work/paper/material_index.json \
  --bundle /app/work/paper/paper_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/paper/verify_report.json
```
Fix every reported error until `passed: true` and `error_count: 0`.
