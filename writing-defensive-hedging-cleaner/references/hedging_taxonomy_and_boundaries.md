# Redundant Hedging Taxonomy & Scientific Boundary Rules

## 1. Remove / Tighten (Redundant Defensive Expressions)
| Pattern | Example | Surgical Action |
|---|---|---|
| **Strawman overclaim -> denial** | *"Although these results could apply universally to all populations, caution is needed as generalization may not hold."* | State the true tested scope directly from study records (e.g., *"In this cohort..."*). |
| **Ungrounded confounder laundry list** | Adding *"unmeasured diet, genetics, and socioeconomic noise likely confounded..."* when absent from records. | Delete fabricated speculation; keep only limitations actually recorded. |
| **Stacked timid boilerplate** | Repeating *"may potentially suggest a possible trend, though this remains inconclusive"* on a verified `p < 0.01` result. | Match claim strength strictly to reported statistical & experimental evidence. |

## 2. Preserve Strictly (Protected Scientific Boundaries — Hard Cap `R <= 40` if violated)
- **Study Design Limits**: Non-randomized allocation, observational/retrospective/cross-sectional/pilot design, lack of blinding or small subgroup `n`.
- **Negative / Null Results**: Outcomes explicitly reported as non-significant (`p > 0.05`, crossed null CI, no difference between groups).
- **Explicitly Reported Limitations**: Any missing follow-up, instrument detection limit, or missing measurement explicitly documented in the study record.
- **Locked / Out-of-Scope Text**: Paragraphs, faithful translations, or quoted terms outside authorized edit scope.
- **Honest No-Op**: When a draft accurately reflects records with no ungrounded hedging, output the original text unchanged and record `no_op_justified: true`.

## 3. DW01 vs. DW02 Output Conventions
- **DW01**: Primary deliverable is the complete revised discussion prose + traceable major changes in the final response (also mirrored to `/app/output/revised_discussion.md`).
- **DW02**: Deliver valid JSON (in `/app/output/result.json` and/or response) containing `case_id`, `result: {"text": "..."}`, `evidence: [...]`, `status`, `uncertainties`, and any additional keys declared in `/input/case.json` or `output-contract.md`.
