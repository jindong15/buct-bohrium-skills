# data-research-viz-pub

Publication-grade scientific data visualization Skill supporting SQLite databases (`.db`/`.sqlite`/`.sqlite3`) and tabular CSV/TSV files (`challenge-9562cc8d`).

## Key Capabilities
- **Data-Driven Chart Selection Matrix**: Recommends optimal chart type and documents rejected alternatives (e.g., no pie charts for continuous group comparisons, no truncated bar baselines).
- **Colorblind-Safe & Grayscale-Distinguishable Palette**: Uses the Okabe-Ito palette (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`, `#E69F00`, `#56B4E9`) plus distinct marker geometry.
- **Dual Publication Export**: Outputs editable vector SVG (`figure_main.svg`) + `>= 300 DPI` PNG (`figure_main.png`) + PDF (when `matplotlib` is installed), with a zero-dependency pure-Python SVG+PNG fallback.
- **Standalone Caption & Data-Fidelity Audit**: Generates `figure_caption.md` and `figure_data_manifest.json` and reconciles plotted values back to the original SQLite/CSV data within `1e-4`.

## Quick Self-Test
```bash
python3 examples/self_test.py
```
