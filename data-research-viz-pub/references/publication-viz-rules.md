# Publication-Grade Scientific Visualization Rules (`challenge-9562cc8d` v2)

## 1. Data vs. Reference Table Separation
- Always classify tables named `data_dictionary`, `dictionary`, `metadata`, `schema`, `columns`, `codebook`, `readme`, or `lookup` as `table_role="reference"`.
- Extract column units and semantics from reference tables and column suffixes (`_mpa`, `_kg_m3`, `_cm`, `_degc`, `_pct`), never plot reference rows as observations, and exclude monotonic ID columns (`id`, `row_id`, `sample_id`).

## 2. Chart Selection Matrix
| Data Structure | Selected Dual-Panel Layout | Rejected Alternatives |
|---|---|---|
| Categorical group + numeric outcome(s) | **Panel A**: Jittered points + mean ± exact `t_0.975,df` 95% CI + Welch ANOVA + pairwise BH-FDR brackets. **Panel B**: Secondary feature separation scatter. | Pie chart, truncated bar baseline, unordered line chart |
| Continuous predictors + continuous target | **Panel A**: Strongest predictor (`|r|`) scatter + OLS fit + shaded 95% CI band (`r`, `ρ`, `R²`, `p`). **Panel B**: Ranked predictor correlation forest (`r ± 95% CI`, sign-coded shape+color). | Binned grouped bars, dual y-axes |
| Time/age column + numeric outcome | Ordered mean ± exact 95% CI trajectory ribbon | Pie chart, side-by-side bars |
| Single numeric variable | Histogram + median/IQR lines + Tukey outlier count | 3D bar chart |

## 3. Journal Accessibility & Export Standards
- **Palette & Grayscale Redundancy**: Okabe-Ito (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`, `#E69F00`, `#56B4E9`) paired with distinct markers (`o`, `s`, `^`, `D`, `v`, `P`).
- **Sizing & Export**: `single_col` = `85 mm` (`3.35 in`), `double_col` = `178 mm` (`7.01 in`); pure vector SVG (`svg.fonttype="none"`, editable `<text>`, zero `<image>`); `>= 300 DPI` PNG (`pHYs` = `11811 px/m`); PDF (`pdf.fonttype=42`) when `matplotlib` is installed.
- **Reconciliation & Sensitivity**: Retain and disclose exact duplicates with Full-vs-Deduplicated sensitivity; reconcile Panel A & B statistics within `1e-4` against raw source records; emit `reproduce_figure.py` and standalone `figure_caption.md`.
