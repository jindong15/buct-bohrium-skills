# Publication Visualization Rules (`data-research-viz-pub` v3)

## 1. Visual Encoding Selection & Rejected Alternatives
- **Grouped continuous vs. categorical**: Jittered raw observations + mean ± 95% exact `t`-CI (`plot_grouped_jitter_ci`) + Welch ANOVA / BH-FDR significance brackets (`add_sig_bracket`). *Reject* pie charts and truncated bars starting above zero.
- **Continuous vs. continuous**: Scatter + OLS trend line + 95% CI band + Pearson `r` / Spearman `rho` / `n` annotation (`plot_scatter_with_ci`).
- **Multivariable model effects**: Standardized coefficient forest plot with 95% CI & zero reference line (`plot_forest_ci`).
- **Colorblind & Grayscale Safety**: Always pair `OKABE_ITO` palette with distinct `MARKERS`/`LINESTYLES`.

## 2. Mandatory Figure Elements
- Axis titles with real source units (or explicit `[unit unspecified]`).
- Per-group `n=...`, explicit error-bar definition (`mean ± 95% CI`), exact duplicate disclosure when present, and standalone caption in `/app/output/figure_caption.md`.
- Dual export: `>= 300 DPI` PNG + editable pure-vector SVG (`svg.fonttype = "none"`, zero embedded `<image>`).

## 3. Using `pub_viz_toolkit.py` in `/app/output/reproduce_figure.py`
```python
import sys
sys.path.insert(0, "/skills/weekly-skill/scripts")
import pub_viz_toolkit as pvt

pvt.setup_journal_style()
fig, (ax1, ax2) = pvt.plt.subplots(1, 2, figsize=(10.0, 4.2))
gsum = pvt.plot_grouped_jitter_ci(ax1, groups, "Value (unit)", "a  Group Comparison")
fit = pvt.plot_scatter_with_ci(ax2, xs, ys, "X (unit)", "Y (unit)", "b  Relationship")
pvt.save_dual_figure(fig, "/app/output/figure_main")
```
