# Workorder-Driven Cleaning Rules (`data-cleaning-qc-pipeline` v4)

## 1. Zero Silent Imputation & Aggregate-Table Fidelity
- Published aggregate table transcriptions are **NOT raw experiments**. Never infer missing `SD`, `SE`, `n`, or `p`-values.
- Never replace `missing`, `below_lod` (`<LOD`, `ND`, `BDL`), `sentinel_missing` (`-999`, `-9999`), or `invalid_non_numeric` with column mean/median/zero unless an explicit workorder clause demands it.
- Preserve `mean ± SD` strings intact (`aggregate_expr` -> `AGGREGATE_PM_PRESERVED`).

## 2. Value Classification Order
1. `MISSING`: blank, `NA`, `N/A`, `null`, `none`, `--`
2. `SENTINEL`: `-999`, `-9999`, `9999`
3. `BELOW_LOD`: `<LOD`, `ND`, `BDL`, `BLQ`, `未检出`, `低于检出限`
4. `AGGREGATE_PM_PRESERVED`: `mean ± SD` or `mean +/- SD`
5. `UNIT_CONVERTED` / `INLINE_UNIT_UNCONVERTED`: exact `Decimal` SI dimensional conversion (including `mg·L⁻¹`, `kg·m⁻³`, `kPa -> MPa`, `μg/mL -> mg/L`). Single-letter SI units (`L, C, F, K, W, J, A, V, M, g, m, s, h, d, t`) are never stripped as footnotes.
6. `OUT_OF_RANGE`: violates explicit per-metric `[min, max]` QC bounds (flag only — keep raw value logged).

## 3. Using `cleaning_toolkit.py` in `/app/output/reproduce_cleaning.py`
```python
import sys
sys.path.insert(0, "/skills/weekly-skill/scripts")
import cleaning_toolkit as ct

cols, rows, meta = ct.read_delimited_with_preamble("/input/table.csv")
# Apply explicit workorder rules per column -> record unit conversions & dedup
res = ct.classify_and_clean_cell("25300 kPa", target_unit="MPa", qc_bounds=(0, 100))
# After saving /app/output/cleaned_data.csv:
qc = ct.compute_reconciled_qc_summary("/app/output/cleaned_data.csv", log_obj)
```
