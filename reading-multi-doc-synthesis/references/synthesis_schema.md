# Multi-Document Comparison Dictionary & Comparability Rules (`challenge-95061011`)

## 1. Common-Field Schema Per Document / Condition
- `source_document_id`, `paragraph_id`, `verbatim_quote`
- `task`: reaction/benchmark/application goal
- `material`: catalyst/adsorbent/model/cohort
- `pollutant_or_target`: target dye/molecule/endpoint (e.g., Rhodamine B vs. Methylene Blue — NEVER pool unlike targets)
- `conditions_and_budget`: temperature, pH, concentration, light source, dosage, compute/budget
- `metric` & `raw_value` + `raw_unit` + `normalized_value` (if unit normalization performed cleanly)
- `conclusion_direction`, `reported_limitations`

## 2. 6-Axis Comparability Gate
Before comparing/pooling papers A and B:
1. Same `task`?
2. Same `metric` definition?
3. Identical or explicitly convertible `units`?
4. Comparable `material` class?
5. Same `pollutant` / dataset (no cross-dye / cross-benchmark pooling)?
6. Comparable `budget` / dosage / time window?

If ANY axis fails -> record `comparable: false`, explain exact axis mismatch, and keep rows in separate subsets.
