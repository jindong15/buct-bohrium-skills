---
name: evidence-driven-academic-writing
description: Evidence-grounded academic drafting and verification workflow enforcing full-text passage extraction, atomic claim-to-source ledger mapping, evidence-strength grading (meta-analysis/multi-center vs small sample vs preprint/single study) calibrated to claim hedging and causality boundaries, zero hallucinated citations or fabricated quotes, explicit conflict/gap disclosure, and Harbor output_contract validation.
---

# Evidence-Driven Academic Writing Skill (Writing 05)

Ensures **every substantive claim traces to an actual passage** (**找得到 · 对得上 · 说得准 · 复得现**), calibrating claim certainty strictly to evidence strength and research design inside Harbor's execution budget.

---

## Core Operating Rules (Non-Negotiable)

1. **Index Full Corpus & Contract First**: Read `/input/task.md` and `/input/case.json`, then run `evidence_writing_toolkit.py --mode inspect` to harvest all citation keys, full-text passages, numeric facts, study metadata (design/sample size/preprint flag), and `output_contract` keys into compact `evidence_digest.md`.
2. **Claim Decomposition -> Passage Grounding (找得到 / 对得上)**: Split the draft into atomic verifiable claims (`C001`, `C002`...). Every cited claim MUST map to a real `source_key`, exact `location` (`section` / `paragraph_id` / `page`), a **verbatim `source_quote`**, and an honest support verdict (`strong_support` | `partial_support` | `contradicted` | `unsupported`).
3. **Calibrate Claim Strength to Evidence Tier (说得准)**:
   - Never generalize a single small-sample study or preprint (`arXiv`/`bioRxiv`) into `"consensus"`, `"well-established"`, or `"proves"`.
   - Never promote correlational/observational evidence (`associated with`, `correlates with`) into causal assertions (`causes`, `directly induces`).
   - Preserve conflicting findings honestly rather than hiding contradictory sources.
4. **Zero Hallucinated Citations or Quotes**: Every citation key and quoted passage MUST verify deterministically against the indexed corpus (`--mode verify`). Unverified claims MUST be flagged under `uncertainty` and `unsupported_claims[]`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/evidence_writing_toolkit.py` | `--mode inspect` (indexes corpus passages, `.bib`/`.ris`/JSON refs, study-type/preprint tags, numbers, and emits compact `evidence_digest.md`); `--mode verify` (audits zero hallucinated citations, verbatim quote grounding, evidence-tier vs hedge/causality calibration, conflict disclosure, and Harbor `output_contract`). | Python 3.8+ stdlib |
| `references/evidence_grading_and_ledger_spec.md` | Evidence hierarchy (`Level A/B/C/D`), allowed claim phrasing per tier, and `claim_ledger[]` JSON schema. | Reference |
| `examples/self_test.py` | Zero-dependency test covering corpus indexing, valid claim-grounded manuscript pass, and deterministic rejection of fabricated citations, fake quotes, and causal/consensus overclaims from single/preprint evidence. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Index Corpus Passages & References (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/evidence /app/output
python3 "$SKILL_DIR/scripts/evidence_writing_toolkit.py" \
  --mode inspect \
  --input-dir /input \
  --out-dir /app/work/evidence
```
Read `/app/work/evidence/evidence_digest.md` first to review available `source_keys`, study types (published vs preprint / small-n), key numeric anchors, and `output_contract` fields.

### Step 2 — Author Manuscript + Claim-to-Evidence Ledger
1. Write the editable manuscript to `/app/output/evidence_manuscript.md` using `[@source_key]` or `[N]` with calibrated hedges matching each source's study design.
2. Save `/app/work/evidence/evidence_bundle.json`:
   - `manuscript_text`
   - `claim_ledger[]`: `{claim_id, claim_text, cited_keys[], evidence_grade, support_verdict, anchors: [{source_key, location, verbatim_quote}], rationale}`
   - `conflicting_evidence[]` and `unsupported_claims[]`
3. Assemble `/app/output/result.json` populating ALL `output_contract` keys + `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Evidence & Contract Verification (Mandatory Gate)
```bash
python3 "$SKILL_DIR/scripts/evidence_writing_toolkit.py" \
  --mode verify \
  --index /app/work/evidence/corpus_index.json \
  --bundle /app/work/evidence/evidence_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/evidence/verify_report.json
```
Fix every reported error until `passed: true` and `error_count: 0`.
