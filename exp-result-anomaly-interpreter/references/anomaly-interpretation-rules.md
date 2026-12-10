# Experimental Result Interpretation & Anomaly Rules (`challenge-8354c69a`)

## 1. Multi-Format Inspection Rules
- Inspect **all sheets** in `.xlsx` workbooks (`sharedStrings` AND `inlineStr` XML), summarize every trace in bulk raw trace folders, and read companion `.m` scripts to confirm exact threshold constants before labeling any sample abnormal.
- Retain ambiguous units, unstated replicate counts, or conflicting pre-processing definitions explicitly inside `uncertainty`.

## 2. Anomaly Detection & Row Provenance
- Compute robust statistics (`median`, `IQR`, `1.5*IQR`, `MAD-Z >= 3.5`) alongside `saturation/flatline` (`>= 30%` consecutive identical readings) and `missing/NaN` counts.
- Every flagged anomaly must point to `(file, sheet, row/sample_id, metric, observed_value, rule_threshold)`.

## 3. Five-Part Report & Epistemic Hygiene
- Deliver all 5 sections: `result_trends`, `anomalies`, `ranked_possible_causes`, `verification_steps`, and `follow_up_experiments`.
- Rank causes with BOTH `supporting_evidence` and `excluding_evidence`, state correlation-vs-causation boundaries, and never claim unexecuted wet-lab replicates or instrument logs.
