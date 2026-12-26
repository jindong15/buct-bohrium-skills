# Publication-Grade Research Data Visualization Co-Pilot (`data-research-viz-pub` v3)

Composable 4-step visualization Co-Pilot for **Bohrium Playground · 2026-12** (`challenge-9562cc8d`, *Research Data Visualization*).

## Architecture (v3)
- **`scripts/inspect_viz_case.py`**: Read-only profiler separating data vs dictionary tables, extracting header/dict units, detecting ID & integer class columns, counting exact duplicates, and recording SHA-256 checksums.
- **`scripts/pub_viz_toolkit.py`**: Importable plotting toolkit (Okabe-Ito palette + distinct markers, exact Student-`t` CI, jitter+CI, scatter+OLS 95% band, forest plot, significance brackets, dual `>= 300 DPI` PNG + editable pure-vector SVG, stdlib SVG fallback, `FigureManifest`, strict finite JSON).
- **`scripts/audit_pub_figure.py`**: Non-destructive auditor verifying SHA-256 immutability, SVG purity (no `<image>`, valid XML), PNG header integrity, 1-to-1 `figure_data_manifest.json` ↔ `figure_caption.md` reconciliation, and `output_contract` compliance.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
