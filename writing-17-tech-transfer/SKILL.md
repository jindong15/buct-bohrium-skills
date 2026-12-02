---
name: research-translation-transfer-writer
description: Audience-adaptive scientific communication and technology-transfer writing workflow (paper -> science popularization, executive brief, technical report, or project application). Features source must-keep fact/number/acronym extraction, unexplained-jargon detection, evidence-preservation and causality-boundary verification (preventing preliminary/animal results from becoming clinical overclaims), paragraph-level keep/compress/drop rationale logs, and Harbor output_contract validation.
---

# Scientific Communication & Tech-Transfer Writing Skill (Writing 17)

Adapts scientific papers into accessible, accurate target-audience documents (**读得懂 · 留得住 · 说得准 · 接得住**) without dropping core evidence, units, or study limitations.

---

## Core Operating Rules (Non-Negotiable)

1. **Profile Audience & Extract Must-Keep Evidence First**: Read `/input/task.md` and `/input/case.json`, then run `tech_transfer_toolkit.py --mode inspect`. Identify target audience (`general_public` | `industry_partner` | `funding_reviewer` | `policy_brief`), target length, acronyms, and must-keep numbers/qualifiers in `transfer_digest.md`.
2. **Zero Unexplained Acronyms (读得懂)**: Expand EVERY retained technical acronym on first use (`Full Name (ACR)`) or replace it with a plain-language equivalent locked in `glossary[]`.
3. **Preserve Core Evidence While Compressing (留得住)**: Classify source elements into `keep` (key metrics, sample size, baseline, key limitations), `compress` (secondary method details), and `drop` (redundant notation). Never drop qualifiers (`in vitro`, `mouse model`, `pilot n=20`) when simplifying!
4. **Conserve Claim Strength (说得准)**: NEVER sensationalize preliminary/correlational/animal findings into definitive clinical cures or causal guarantees (`彻底治愈`, `完全替代`, `proves`, `cures`).
5. **Verifiable Paragraph Change Log (接得住)**: Deliver editable `/app/output/adapted_draft.md` plus `adaptation_log[]` (`source_ref`, `decision`, `rationale`) for author review.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/tech_transfer_toolkit.py` | `--mode inspect` (extracts source numbers, acronyms, qualifiers, target constraints into `source_index.json` + compact `transfer_digest.md`); `--mode verify` (checks unexplained acronyms, must-keep numeric/qualifier survival, bans sensational/causal overclaims, checks `adaptation_log[]` & glossary consistency, and validates Harbor `output_contract`). | Python 3.8+ stdlib |
| `references/audience_adaptation_playbook.md` | Audience register matrix, keep/compress/drop triage rules, and anti-sensationalism checklist. | Reference |
| `examples/self_test.py` | Zero-dependency test verifying source inspection, clean audience adaptation pass, and rejection of dropped must-keep qualifiers, unexplained acronyms, or sensational overclaims. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Inspect Source Document & Must-Keep Facts (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/transfer /app/output
python3 "$SKILL_DIR/scripts/tech_transfer_toolkit.py" \
  --mode inspect \
  --input-dir /input \
  --out-dir /app/work/transfer
```
Read `/app/work/transfer/transfer_digest.md` first.

### Step 2 — Draft Audience-Adapted Text & Triage Log
1. Write editable output to `/app/output/adapted_draft.md`.
2. Save `/app/work/transfer/transfer_bundle.json`:
   - `adapted_text`, `target_audience`, `glossary[]`
   - `must_keep_checks[]`: `[{fact, preserved_in_draft}]`
   - `adaptation_log[]`: `[{source_ref, decision, rationale}]` (`keep` | `compress` | `drop`)
3. Write `/app/output/result.json` with `case_id`, ALL `output_contract` fields, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Audience & Fidelity Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/tech_transfer_toolkit.py" \
  --mode verify \
  --index /app/work/transfer/source_index.json \
  --bundle /app/work/transfer/transfer_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/transfer/verify_report.json
```
Fix every reported error until `passed: true` and `error_count: 0`.
