# Reproducibility Checklist & Parameter-Source Table Templates

## 1. Six Mandatory Pillars of Methods & Experiments
1. **Executable Method Pipeline**: Ordered step sequence (`Step k: Input -> Operation -> Output -> Criterion`).
2. **Experimental Setup**: Explicitly separated Train / Validation / Test procedures + Hardware + Software versions + Random seeds + Repeats.
3. **Sourced Parameter Table**: Columns `name | value | unit | scope | source_file | source_ref`.
4. **Datasets & Splits**: Exact name, version/snapshot, size, preprocessing, split ratios, and stratification/randomization.
5. **Fair Baseline Comparisons**: Exact baseline version, matched compute/budget check, metrics, and statistical testing.
6. **Reproducibility Checklist & Concrete Failure Modes**: Exact run command/environment + concrete failure boundaries (not generic boilerplate).
