---
name: data-research-viz-pub
description: Publication-grade scientific data visualization Skill for SQLite databases (.db/.sqlite/.sqlite3) and tabular datasets (CSV/TSV/JSON). Enforces data-to-chart selection rationale, Okabe-Ito colorblind-safe & grayscale-distinguishable encoding, explicit units/error-bar definitions/n-labels, dual vector SVG + >=300 DPI PNG export, standalone figure captions, and programmatic figure-to-source data reconciliation.
---

# Publication-Grade Research Data Visualization (`data-research-viz-pub`)

Transform raw SQLite databases or tabular scientific datasets into publication-ready figures accompanied by reproducible plotting scripts, explicit chart-selection rationale, standalone journal captions, and verified 1-to-1 numeric fidelity between plotted elements and source records.

## Hard Guardrails
1. **Read Real Sources First (Including SQLite)**: Inspect `/input/case.json`, `/input/task.md`, data dictionaries, and actual `.db`/`.sqlite`/`.sqlite3` or `.csv`/`.tsv` tables before choosing any chart. Never fabricate data points, sample sizes, or units.
2. **Justify Chart Selection & Rejected Alternatives**: Match visual encoding to data structure (e.g., grouped jitter/boxplot or mean ± 95% CI bar/dot plot for categorical-vs-continuous comparison; scatter + OLS/Spearman trend with 95% band for continuous-vs-continuous relationships). Explicitly explain why mismatched charts (e.g., pie charts for continuous comparisons, truncated bar baselines) were rejected.
3. **Colorblind-Safe & Grayscale-Distinguishable Design**:
   - Always use the Okabe-Ito palette (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`, `#E69F00`, `#56B4E9`) paired with distinct marker shapes (`o`, `s`, `^`, `D`) or line styles so every series remains distinguishable in both color-vision deficiency and grayscale print.
   - Maintain single-column / double-column journal sizing (`85 mm` or `178 mm` width), minimum readable font size (`>= 8 pt` at final print size), clean despined axes, and zero label overlap.
4. **Complete Statistical & Unit Annotation**: Every figure MUST show axis titles (with units when provided, or explicit `[unit unspecified in source]` note), legend, explicit error-bar definition (`mean ± 95% CI` or `mean ± SD` or `median [IQR]`), per-group sample sizes (`n=...`), exact duplicate disclosure when present, and a standalone caption in `figure_caption.md`.
5. **Dual Publication Export & Data Reconciliation**:
   - Export BOTH editable vector SVG (`figure_main.svg`, with editable `<text>` and zero embedded raster `<image>`) AND high-resolution `>= 300 DPI` PNG (`figure_main.png`), plus PDF when `matplotlib` is installed.
   - Reconcile every plotted summary value (`group_means`, `ci95`, `n`, `r`, `slope`) in `figure_data_manifest.json` back to the source dataset using `scripts/audit_pub_figure.py`.

## Mandatory 3-Step Execution Workflow

### Step 1: Inspect Data Sources & Generate Chart-Selection Matrix
```bash
python3 /skills/weekly-skill/scripts/inspect_viz_case.py \
  --input-dir /input \
  --out-dir /app/work/viz
```
Writes `/app/work/viz/viz_profile.json` and `/app/work/viz/viz_plan_digest.md` containing SQLite/CSV schemas, exact duplicate counts, recommended chart type, visual encoding mapping, and rejected alternatives with rationale.

### Step 2: Render Publication Figure (SVG + 300 DPI PNG) & Standalone Caption
```bash
python3 /skills/weekly-skill/scripts/render_pub_figure.py \
  --profile /app/work/viz/viz_profile.json \
  --out-dir /app/output
```
Optional flags: `--table <sqlite_table>`, `--chart-type <grouped_comparison|scatter_regression|distribution_panel>`, `--x-col <col>`, `--y-col <col>`, `--group-col <col>`, `--dpi 300`.
Emits:
- `/app/output/figure_main.svg` (editable vector SVG)
- `/app/output/figure_main.png` (`>= 300 DPI` publication PNG)
- `/app/output/figure_main.pdf` (when `matplotlib` is installed)
- `/app/output/figure_caption.md` (standalone publication caption + chart selection rationale + accessibility check)
- `/app/output/figure_data_manifest.json` (exact plotted coordinates/aggregates & source provenance)
- `/app/output/result.json` (Harbor contract-compliant output)

### Step 3: Preflight Visual, Vector, DPI & Data-Fidelity Audit
```bash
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
Exit code `0` confirms: SVG is valid XML with editable `<text>` and zero embedded raster `<image>`, PNG metadata/dimensions satisfy `>= 300 DPI`, plotted aggregates match the source table within `1e-4`, Okabe-Ito palette + error-bar definition + `n=` annotations + standalone caption are present, and Harbor `output_contract` passes.

## Resources
- Chart selection & journal export rules: `references/publication-viz-rules.md`
- Scripts: `scripts/inspect_viz_case.py`, `scripts/render_pub_figure.py`, `scripts/audit_pub_figure.py`
- End-to-end self-test: `examples/self_test.py`
