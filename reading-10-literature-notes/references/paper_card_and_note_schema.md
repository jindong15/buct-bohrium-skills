# Paper Card, Section Summary & Knowledge-Point Schema

## 1. Standardized Paper Card (`paper_card`)
- `research_question`: `{summary, evidence: [{paragraph_id, section, quote}]}`
- `data_and_materials`: `{summary, datasets_or_samples, evidence}`
- `method_and_conditions`: `{summary, key_conditions, evidence}`
- `key_findings`: `{summary, quantitative_results, preconditions, evidence}`
- `limitations_and_preconditions`: `{summary, status ("reported"|"unreported"), evidence}`
- `verification_boundary`:
  - `machine_verifiable`: list of fields verified verbatim from source text
  - `human_confirmation_required`: list of interpretive/judgmental notes needing expert sign-off
  - `unreported`: list of standard card slots genuinely absent from the source paper

## 2. Section-Aligned Summaries (`section_summaries[]`)
Must follow the exact section order observed in `paper_index.json`:
- `heading`, `purpose`, `key_points[]`, `transition_to_next`, `evidence[]`

## 3. Searchable Knowledge Points (`knowledge_points[]`)
Deduplicated canonical entries (`canonical_term`, `aliases[]`, `category`, `statement`, `preconditions`, `evidence[]`) ready for cross-paper comparison and downstream writing.
