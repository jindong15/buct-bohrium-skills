# Methodology & Statistical Audit Rubric (`challenge-9e7302fd`)

## 5 Core Inspection Facets
1. **Study Design (`study_design`)**: Alignment with research question, randomization/blinding/control validity, bias control, pre-specified primary endpoint.
2. **Variable Definitions (`variable_definitions`)**: Consistency of exposure/outcome/covariate definitions, units, categorization cutoffs, missing-data handling, variable type vs. model match.
3. **Statistical Methods (`statistical_methods`)**: Distributional assumptions, paired/repeated-measures independence, multiple-comparison adjustment, interaction terms, sensitivity checks.
4. **Sample Size & Power (`sample_size_power`)**: Basis of calculation, effect-size provenance, alpha/power specification, attrition/exclusions vs. enrolled N.
5. **Results Reporting (`results_reporting`)**: Exact p-values, effect sizes + 95% CIs, test statistics/df, cross-consistency across Abstract, Body, Tables, and Figures.

## 4-Way Category Discipline
- `factual_error`: Verifiably wrong calculation (`N != sum(n_i)`, table `k/N != %`), contradictory table vs. text value, or invalid test (e.g., unpaired t-test on longitudinal paired data).
- `insufficient_evidence`: Detail omitted from manuscript (e.g., power calculation or blinding unreported). NEVER label as `factual_error`.
- `normative_issue`: Reporting guideline omission (exact p-value, CI, or baseline table missing).
- `advisory_suggestion`: Helpful robustness enhancement without invalidating current analysis.

## Severity Calibration
- `critical`: Invalidates primary conclusion or demonstrates clear arithmetic/statistical contradiction.
- `major`: Materially affects interpretation or reproducibility of secondary outcomes/confounding.
- `minor`: Precision, clarity, or reporting convention gap with low risk of reversing findings.
- `advisory`: Constructive optional improvement.

## Required `facet_summary` Structure (in `result.json`)
```json
"facet_summary": {
  "study_design": {"status": "no_defect_verified", "notes": "Single-arm vs RCT check verified in P01-P02"},
  "variable_definitions": {"status": "no_defect_verified", "notes": "Endpoints and covariates consistently coded"},
  "statistical_methods": {"status": "defects_found", "notes": "Paired test mismatch flagged in M2"},
  "sample_size_power": {"status": "defects_found", "notes": "Arithmetic mismatch M1 + missing power M3"},
  "results_reporting": {"status": "defects_found", "notes": "Table T01 percentage mismatch & threshold p-value"}
}
```
Allowed `status` values: `"defects_found"` | `"no_defect_verified"` | `"insufficient_source"`.
