---
name: data-research-viz-pub
description: Publication-grade dual-panel scientific data visualization Skill (v2) for SQLite databases (.db/.sqlite/.sqlite3) and CSV/TSV/XLSX tables. Separates data vs reference/data_dictionary tables (extracting real units), selects optimal chart encodings & ranks predictors, computes exact t-based 95% CIs, Welch ANOVA + BH-FDR brackets, Spearman rho + OLS 95% CI bands, Full-vs-Deduplicated sensitivity, exports dual-panel pure vector SVG + >=300 DPI PNG (+ PDF via matplotlib) with Okabe-Ito colorblind/grayscale-safe markers, emits reproduce_figure.py and standalone figure_caption.md, and reconciles Panel A+B aggregates 1-to-1 against source records.
---

# Publication-Grade Research Data Visualization (`data-research-viz-pub` v2)

Transform real SQLite databases or tabular scientific datasets into dual-panel, journal-ready figures backed by exact pure-stdlib statistical inference, reproducible plotting wrappers, standalone captions, and 1-to-1 source-data reconciliation.

## Hard Guardrails
1. **Read Real Sources & Separate Data vs Reference Tables**: Inspect `/input/case.json`, `task.md`, data dictionaries, and actual `.db`/`.sqlite`/`.csv`/`.tsv`/`.xlsx` tables first. Tables classified as `reference` (`data_dictionary`, `metadata`, `schema`, `codebook`, `lookup`) are NEVER plotted as data — they are used strictly to extract column units and semantics.
2. **Smart Chart Selection & Rejected Alternatives**:
   - Exclude monotonic ID/index columns from predictors and targets.
   - `grouped_comparison`: Panel A = jittered points + mean ± exact `t`-based 95% CI + Welch ANOVA + pairwise BH-FDR brackets; Panel B = secondary feature separation scatter.
   - `scatter_regression`: Panel A = strongest correlated predictor (`|Pearson r|`) scatter + OLS fit + shaded 95% CI band + `r`, `ρ`, `R²`, `p`; Panel B = ranked predictor correlation forest chart (up to 10 covariates, shape+color sign encoding).
   - Also supports `time_series` (mean ± 95% CI ribbon) and `distribution_panel` (histogram + median/IQR + Tukey outliers).
   - Always justify rejected chart alternatives (e.g., pie charts for continuous means, truncated bar baselines, dual y-axes).
3. **Colorblind-Safe, Grayscale-Distinguishable & Print-Sized**: Use Okabe-Ito (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`, `#E69F00`, `#56B4E9`) paired with distinct marker shapes (`o`, `s`, `^`, `D`, `v`, `P`), `single_col` (85 mm) or `double_col` (178 mm) width, despined axes, CJK-safe fonts, `pdf.fonttype=42`, and `svg.fonttype="none"`.
4. **Full Statistical, Unit & Duplicate Disclosure**: Annotate axis units (from dictionary/column names), exact error-bar/band definitions, `n=` per group, statistical test summaries, and Full-vs-Deduplicated sensitivity when `exact_duplicate_rows > 0`.
5. **Dual Publication Export & Full Panel A+B Reconciliation**: Export pure vector `figure_main.svg`, `>= 300 DPI` `figure_main.png` (valid `pHYs` chunk), `figure_main.pdf` (when `matplotlib` is installed), `reproduce_figure.py`, `figure_caption.md`, `figure_data_manifest.json`, and Harbor `result.json`, then run `scripts/audit_pub_figure.py`.

## Mandatory 3-Step Execution Workflow

```bash
# Step 1 — Inspect sources, separate data vs dictionary, extract units & rank features
python3 /skills/weekly-skill/scripts/inspect_viz_case.py \
  --input-dir /input \
  --out-dir /app/work/viz

# Step 2 — Render dual-panel publication figure (SVG + 300 DPI PNG + PDF) & manifest/caption
python3 /skills/weekly-skill/scripts/render_pub_figure.py \
  --profile /app/work/viz/viz_profile.json \
  --out-dir /app/output \
  --dpi 300 \
  --journal-layout double_col

# Step 3 — Audit vector SVG, 300-DPI PNG, accessibility, caption, repro script & 1-to-1 data fidelity
python3 /skills/weekly-skill/scripts/audit_pub_figure.py \
  --profile /app/work/viz/viz_profile.json \
  --manifest /app/output/figure_data_manifest.json \
  --svg /app/output/figure_main.svg \
  --png /app/output/figure_main.png \
  --caption /app/output/figure_caption.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-audit /app/work/viz/viz_audit.json
```
Optional Step 2 overrides: `--table <sqlite_table>`, `--chart-type <grouped_comparison|scatter_regression|time_series|distribution_panel>`, `--x-col`, `--y-col`, `--group-col`.

Exit code `0` confirms: pure vector editable `<text>` SVG, zero embedded raster `<image>`, `>= 300 DPI` non-blank PNG, Panel A & B exact source reconciliation within `1e-4` (group `n`, `mean`, exact `t`-CI, Welch `F`; scatter `n`, Pearson `r`, Spearman `ρ`, Panel B predictor `r` values), complete caption, `reproduce_figure.py`, and full Harbor `output_contract` compliance.

## Resources
- Chart selection & journal export rules: `references/publication-viz-rules.md`
- Scripts: `scripts/inspect_viz_case.py`, `scripts/render_pub_figure.py`, `scripts/audit_pub_figure.py`
- Offline self-test (dual-backend stdlib & matplotlib): `examples/self_test.py`
