# Writing Defensive Hedging Cleaner (`writing-defensive-hedging-cleaner`)

Reusable academic writing Skill for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`challenge-44dab433`, *科研写作·去除稿件中的冗余防御性表达*).

## Problem & Design Rationale
After multiple AI or human polishing rounds, manuscript Discussion sections often accumulate **redundant defensive hedging**:
1. **Strawman Overclaim-then-Retract**: Expanding a bounded finding into *"applicable to all situations"* only to immediately disclaim it.
2. **Ungrounded Speculative Confounders**: Inserting generic unmeasured-confounder warnings not present in the actual study records.
3. **Stacked Boilerplate Retreats**: Wrapping well-supported results in repeated timid qualifiers (*"remains uncertain whether..."*, *"must be interpreted with extreme caution"*).

Naively deleting every negative word or hedge destroys **mandatory scientific boundaries** (non-randomized designs, negative/null results, explicitly reported limitations, out-of-scope locked text). This Skill solves both failure modes via pre-revision boundary anchoring and post-revision deterministic verification.

## Architecture
- `scripts/analyze_defensive_hedging.py`: Zero-dependency parser for `/input/case.json` and `/input/materials/*` (`.json`, `.md`, `.txt`, `.docx`). Extracts numerical/unit anchors, study design & negative-result invariants, explicitly reported limitations, locked spans, and candidate defensive-hedging patterns into a compact `hedging_digest.md` (`<= 3 KB`) + `analysis.json`.
- `scripts/verify_revision_boundaries.py`: Deterministic post-edit auditor enforcing zero loss of numbers/units/p-values/negatives/design constraints, locked-span exact match, rationale traceability (`evidence` / `change_records`), valid honest no-op preservation, and Harbor DW01/DW02 `output_contract` compliance.
- `references/hedging_taxonomy_and_boundaries.md`: Clear decision matrix separating removable redundant hedging from non-negotiable scientific caveats.

## Installation & Usage
Requires only **Python 3.8+ standard library** (no external dependencies, no network calls, no personal credentials).

```bash
# 1. Analyze input manuscript, study records, and boundaries
python3 scripts/analyze_defensive_hedging.py --input-dir /input --out-dir /app/work/hedge

# 2. Verify candidate revision before finalizing output
python3 scripts/verify_revision_boundaries.py \
  --analysis /app/work/hedge/analysis.json \
  --revision /app/work/hedge/revision_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/hedge/verification_report.json
```

## Verification & Applicability
- **Self-Test**: Run `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py` (100% deterministic verification of redundant hedge detection, boundary preservation, clean no-op handling, and unsafe-deletion blocking).
- **Applicability**: Scientific Discussion / Results / Abstract revisions (Chinese and English). Not intended for statistical re-analysis, citation formatting, or full-paper translation.
- **Failure Handling**: Missing/corrupt materials or ambiguous editing boundaries are logged in `uncertainties` with `status: "partial"` rather than fabricated.
