# Cleaning Workorder & QC Reference Rules

## 1. Missing, Below-LOD, Sentinel & True-Zero Taxonomy
| Raw Token Category | Examples | Cleaning Action | Allowed to Impute? |
|---|---|---|---|
| True Zero | `0`, `0.0`, `0.00` | Keep as numeric `0` (verify not sentinel in dictionary) | N/A (valid value) |
| Standard Missing | ``, `NA`, `N/A`, `null`, `None`, `NaN`, `-`, `--`, `missing`, `未测` | Normalize to empty cell in numeric CSV + flag `MISSING_VALUE` | **NO** (unless explicit workorder rule) |
| Below Limit of Detection | `<LOD`, `<LOQ`, `ND`, `BDL`, `<0.01`, `< 0.5`, `未检出`, `低于检出限` | Preserve raw token in `cleaning_log.json`, leave numeric cell empty (or preserve raw string column if requested), flag `BELOW_LOD` | **NO** |
| Sentinel Missing Code | `-999`, `-9999`, `-99`, `9999`, `99999`, `-888` (when specified or clearly sentinel) | Preserve raw token in `cleaning_log.json`, clear from numeric column, flag `SENTINEL_MISSING` | **NO** |
| Out-of-Range / QC Invalid | Negative concentration, pH < 0 or > 14, percentage outside declared `[min, max]` | Preserve raw value in log, clear or keep per workorder (`flag_and_null` vs `flag_only`), flag `QC_OUT_OF_RANGE` | **NO** |

## 2. Reversible Unit Normalization & Canonical Factors
Common mojibake repairs before unit matching:
- `Âµ` / `Î¼` / `μ` / `µ` -> `u` (canonical ASCII key `ug/mL`, while preserving Unicode label `μg/mL` in docs)
- `Â°C` / `℃` -> `degC`
- Strip leading/trailing whitespace and collapse internal spaces around `/`.

Built-in exact metric conversion factors (all reversible; never guess molecular-weight-dependent conversions like `mg/L <-> mmol/L`):
- Concentration:
  - `ug/mL` <-> `mg/L`: factor `1.0`
  - `ng/mL` -> `mg/L`: factor `1e-3`
  - `ug/L` -> `mg/L`: factor `1e-3`
  - `g/L` -> `mg/L`: factor `1e3`
  - `mg/mL` -> `mg/L`: factor `1e3`
  - `ppb` -> `ppm`: factor `1e-3`
- Mass: `ug` -> `mg` (`1e-3`), `mg` -> `g` (`1e-3`), `g` -> `kg` (`1e-3`), `kg` -> `g` (`1e3`)
- Length: `nm` -> `um` (`1e-3`), `um` -> `mm` (`1e-3`), `mm` -> `cm` (`1e-1`), `cm` -> `m` (`1e-2`)
- Time: `ms` -> `s` (`1e-3`), `s` -> `min` (`1/60`), `min` -> `h` (`1/60`), `h` -> `min` (`60.0`)
- Fraction: `%` -> `fraction` (`1e-2`), `fraction` -> `%` (`100.0`)
- Temperature: `K` -> `degC` (`val - 273.15`), `degC` -> `K` (`val + 273.15`)

## 3. Duplicate Key & Conflict Resolution Policy
1. **Exact Duplicate**: All normalized cell values match an earlier row -> remove later occurrence, increment `exact_duplicates_removed`.
2. **Near Duplicate**: Primary key(s) match after key canonicalization (trim, lowercase, collapse whitespace/hyphens/underscores), while formatting/case/unit or non-key columns differ:
   - If non-key values match after unit/format normalization -> merge/deduplicate cleanly, increment `near_duplicates_removed`.
   - If non-key values conflict -> apply explicit workorder `keep_policy` (`most_complete`, `first`, `last`, or `keep_both_flagged`), record both values in `cleaning_log.json`, and emit a `needs_human_confirmation` entry.

## 4. Non-Negotiable Reconciliation Invariants
- `rows_cleaned == rows_raw - exact_duplicates_removed - near_duplicates_removed - invalid_rows_dropped`
- Every column's missing count in `data_quality_report.md` and `result.json` MUST equal the exact empty-cell count in `cleaned_data.csv`.
- Raw input file SHA-256 digests MUST remain identical before and after cleaning.
- Never claim or assume a `quality-gold.md` file exists; never fabricate population statistics from aggregate transcriptions.
