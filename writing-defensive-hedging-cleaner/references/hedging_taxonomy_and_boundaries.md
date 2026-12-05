# Redundant Hedging Taxonomy & Scientific Boundary Rules

## 1. Remove / Tighten (Redundant Defensive Expressions)
| Pattern | Example | Surgical Action |
|---|---|---|
| **Strawman overclaim -> denial** | *"Although these results could apply universally to all populations, caution is needed as generalization may not hold."* | State the true tested scope directly from study records (e.g., *"In this cohort..."*). |
| **Ungrounded confounder laundry list** | Adding *"unmeasured diet, genetics, and socioeconomic noise likely confounded..."* / *"尚不能完全排除……"* when absent from records. | Delete fabricated speculation; keep only limitations actually recorded. |
| **Stacked timid boilerplate** | Repeating *"may potentially suggest a possible trend, though this remains inconclusive"* / *"仅供参考、高度存疑"* on a verified `p < 0.01` result. | Match claim strength strictly to reported statistical & experimental evidence. |

## 2. Preserve Strictly (Protected Scientific Boundaries — Hard Cap `R <= 40` if violated)
- **Study Design Limits**: Non-randomized allocation, observational/retrospective/cross-sectional/pilot design, lack of blinding or small subgroup `n`.
- **Negative / Null Results**: Outcomes explicitly reported as non-significant (`p > 0.05`, crossed null CI, no difference between groups; equivalent faithful phrasing permitted).
- **Explicitly Reported Limitations**: Any missing follow-up, instrument detection limit, or missing measurement explicitly documented in the study record.
- **Author Future-Work Suggestions**: Grounded prospective validation or larger-sample follow-up recommendations already stated by the authors (*"warrants prospective validation"*, *"未来可进一步验证"*).
- **Locked / Out-of-Scope / Faithful Translation Text**: Paragraphs, faithful translations, or quoted terms outside authorized edit scope.
- **Honest No-Op**: When a draft accurately reflects records with no ungrounded hedging, output the original text unchanged and record `no_op_justified: true`.

## 3. DW01 vs. DW02 Output & 3-Column Change Log Conventions
- **DW01**: Primary deliverable is the complete revised discussion prose + 3-column Grounded Change Log (`Original Span` | `Revised Span` | `Study-Record Basis & Boundary Preserved`) in the final response (mirrored to `/app/output/revised_discussion.md`).
- **DW02**: Deliver valid JSON (in `/app/output/result.json` and/or response) containing `case_id`, `result: {"text": "..."}`, `evidence: [...]`, `status`, `uncertainties`, and any additional keys declared in `/input/case.json` or `output-contract.md`.
