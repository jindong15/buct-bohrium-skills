# Methodology & Statistical Audit Rubric (`challenge-9e7302fd`)

## 5 Core Inspection Facets
1. **Study Design**: Alignment with research question, randomization/blinding/control validity, bias control, pre-specified primary endpoint.
2. **Variable Definitions**: Consistency of exposure/outcome/covariate definitions, units, categorization cutoffs, missing-data handling, variable type vs. model match.
3. **Statistical Methods**: Distributional assumptions, paired/repeated-measures independence, multiple-comparison adjustment, interaction terms, sensitivity checks.
4. **Sample Size & Power**: Basis of calculation, effect-size provenance, alpha/power specification, attrition/exclusions vs. enrolled N.
5. **Results Reporting**: Exact p-values, effect sizes + 95% CIs, test statistics/df, cross-consistency across Abstract, Body, Tables, and Figures.

## 4-Way Category Discipline
- `factual_error`: Verifiably wrong calculation, contradictory table vs. text value, or invalid test (e.g., unpaired t-test on longitudinal paired data).
- `insufficient_evidence`: Detail omitted from manuscript (e.g., power calculation or blinding unreported). NEVER label as `factual_error`.
- `normative_issue`: Reporting guideline omission (exact p-value, CI, or baseline table missing).
- `advisory_suggestion`: Helpful robustness enhancement without invalidating current analysis.

## Severity Calibration
- `critical`: Invalidates primary conclusion or demonstrates clear arithmetic/statistical contradiction.
- `major`: Materially affects interpretation or reproducibility of secondary outcomes/confounding.
- `minor`: Precision, clarity, or reporting convention gap with low risk of reversing findings.
- `advisory`: Constructive optional improvement.
