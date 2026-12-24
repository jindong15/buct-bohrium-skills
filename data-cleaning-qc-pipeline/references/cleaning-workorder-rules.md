# Cleaning Workorder & QC Reference Rules (v3)

## 1. Missing, Below-LOD, Sentinel, Aggregate & True-Zero Taxonomy
| Raw Token Category | Examples | Cleaning Action | Allowed to Impute? |
|---|---|---|---|
| True Zero | `0`, `0.0`, `0.00` | Keep as numeric `0` | N/A (valid value) |
| Preserved Aggregate | `12.3 ± 1.4`, `12.3 +/- 1.4` | Preserve verbatim (normalized `±`), flag `AGGREGATE_MEAN_SD_PRESERVED` | **NO** (never infer SD/n) |
| Standard Missing | ``, `NA`, `N/A`, `null`, `None`, `NaN`, `-`, `--`, `missing`, `未测` | Normalize to empty cell + flag `MISSING_VALUE` | **NO** |
| Below Limit of Detection | `<LOD`, `<LOQ`, `ND`, `BDL`, `<0.01`, `未检出`, `低于检出限` | Log raw token, leave numeric cell empty, flag `BELOW_LOD` | **NO** |
| Sentinel Missing Code | `-999`, `-9999`, `9999`, `99999`, `-888` | Log raw token, clear numeric cell, flag `SENTINEL_MISSING` | **NO** |
| Out-of-Range / QC Invalid | pH < 0 or > 14, violates `[min, max]` | Log raw value, clear or retain per `out_of_range_policy`, flag `QC_OUT_OF_RANGE` | **NO** |
| Statistical Outlier (Advisory) | Tukey IQR (`1.5×`/`3.0×`) or Modified Z (`MAD |Z| > 3.5`), **grouped per `metric_column` in long tables** | Keep valid value intact, flag `STAT_OUTLIER_REVIEW` | **NO** (review only) |

## 2. Mojibake Repair, Footnote Safety, Parsing & Date Normalization
- Repair UTF-8-as-CP1252/Latin-1 sequences (`Âµ`/`Î¼` -> `μ`, `Â°C` -> `°C`, `Â±` -> `±`, `Ã—` -> `×`, `âˆ’`/`â€“` -> `-`, `â‰¤` -> `≤`, `â‰¥` -> `≥`, `ï»¿` -> `""`, full-width digits/punctuation -> ASCII) while retaining clean Unicode.
- Handle scientific notation (`1.2×10^2`), thousands commas vs European decimal comma (when `;`-delimited), symbol footnotes (`12.5*`, `12.5†`), and inline units (`500 ug·L⁻¹`, `500 ug L-1`, `25300 kPa`, `100L`). Single-letter SI units (`L, C, F, K, W, J, A, V, M, N, T, g, m, s, h, d, t`) are never stripped as footnotes.
- Normalize `date_columns` (`YYYY/M/D`, `DD-Mon-YYYY`, `YYYY.MM.DD`, `YYYYMMDD`, Excel serials) to ISO-8601 `YYYY-MM-DD`.

## 3. Exact `Decimal` SI Dimensional Unit Conversion Engine
Supports reversible base-10 arithmetic and SI negative-exponent / superscript forms (`mg·L⁻¹`, `ug L-1`, `kg·m⁻³`, `deg C`, `Celsius`, `Kelvin`, `hours`, `mins`) across:
- **Mass concentration**: `pg/mL`, `ng/L`, `ng/mL`, `ug/L`, `ppb`, `ug/mL`, `mg/L`, `ppm`, `ug/dL`, `mg/dL`, `g/dL`, `g/L`, `mg/mL`, `kg/m3`, `g/m3`, `mg/m3`, `ug/m3`, `g/cm3`, `g/mL`
- **Mass fraction**: `ng/g`, `ug/kg`, `ug/g`, `mg/kg`, `mg/g`, `g/kg`, `wt%`
- **Pressure**: `Pa`, `hPa`, `kPa`, `MPa`, `GPa`, `bar`, `mbar`, `atm`, `psi`, `mmHg`, `torr`
- **Mass / Volume / Area / Molarity / Length / Time / Temperature / Energy / Molar Energy / Specific Energy / Power / Current / Voltage / Frequency / Fraction**
- Wide-table inline units convert against `per_metric_units > per_metric_rules > header_units > parsed_dictionary`; missing target units flag `INLINE_UNIT_UNCONVERTED`, and cross-dimension guesses (`mmol/L -> mg/L`) without molar mass flag `AMBIGUOUS_UNIT_NO_MOLAR_MASS`.

## 4. Non-Negotiable Reconciliation Invariants
- `rows_cleaned == rows_raw - exact_duplicates_removed - near_duplicates_removed`
- Zero residual UTF-8 BOM, zero residual mojibake, zero remaining duplicates (unless `keep_policy == "keep_both_flagged"`), zero literal `NaN`/`Infinity` JSON tokens.
- Required companion deliverables: `applied_rules.json`, `cleaning_log.json`, `unit_conversion_map.json`, `data_quality_report.md`, `reproduce.sh`, and `result.json`.
- Every conversion in `unit_conversion_map.json` satisfies `|(after_value - offset) / factor - before_value| <= 1e-6 * max(1.0, abs(before_value))`.
- Raw input SHA-256 checksums unchanged before and after execution.
