# Publication-Grade Research Data Visualization (`data-research-viz-pub` v2)

Dual-panel, Okabe-Ito colorblind/grayscale-safe publication figure Skill for **Bohrium Playground · 2026-12** (`challenge-9562cc8d`, *科研数据可视化*).

## Highlights
- **Data vs Reference Table Separation & Smart Feature Ranking (`scripts/inspect_viz_case.py` v2)**: Skips `data_dictionary`/`metadata` tables for plotting, extracts units from dictionaries & column names, checks SQLite-vs-CSV `snapshot_parity`, reads `.xlsx` via stdlib, excludes ID columns, and ranks predictors by `|Pearson r|` or between-group variance ratio.
- **Exact Pure-Stdlib Stats & Dual-Panel Renderer (`scripts/render_pub_figure.py` v2)**: Exact `t_ppf_975(df)`, Welch ANOVA + BH-FDR brackets, Spearman `rho`, OLS 95% CI band, ranked correlation forest (Panel B), Full-vs-Deduplicated sensitivity, `matplotlib` & pure-stdlib SVG + 300-DPI PNG backends, plus `reproduce_figure.py`, `figure_caption.md`, `figure_data_manifest.json`, and `result.json`.
- **Full Panel A+B Reconciliation Auditor (`scripts/audit_pub_figure.py` v2)**: Verifies pure vector SVG, `>= 300 DPI` non-blank PNG, Okabe-Ito colors, caption completeness, `reproduce_figure.py`, source-data reconciliation (`<= 1e-4`), and Harbor `output_contract`.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
