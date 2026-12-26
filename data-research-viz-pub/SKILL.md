---
name: data-research-viz-pub
description: Composable publication-grade scientific data visualization Co-Pilot (v3) for SQLite databases, CSV/TSV, and .xlsx datasets. Provides inspect_viz_case.py (SHA-256, data-vs-dictionary separation, unit extraction, ID & integer class detection), pub_viz_toolkit.py (Okabe-Ito colorblind/grayscale style, exact t-CI, jitter+CI, scatter+OLS 95% band, forest plot, significance brackets, dual >=300 DPI PNG + pure editable vector SVG with stdlib SVG fallback, FigureManifest, strict finite JSON), and non-destructive audit_pub_figure.py (SVG vector purity, PNG integrity, 1-to-1 caption reconciliation, contract check).
---

# Publication-Grade Research Data Visualization Co-Pilot (`data-research-viz-pub` v3)

**Design principle**: Never force a generic auto-chart. Profile the real tables first, then author a **bespoke `/app/output/reproduce_figure.py`** importing `pub_viz_toolkit.py` to build a tailored multi-panel publication figure answering `task.md`, backed by a standalone `figure_caption.md`, chart-selection rationale, and 1-to-1 numeric reconciliation.

## Core Guardrails
1. **Separate Data vs. Reference Tables**: Never plot a `data_dictionary`/`metadata` table; extract real units and semantics from it and from column headers.
2. **Colorblind-Safe, Grayscale-Distinguishable & Honest**: Use `OKABE_ITO` colors paired with distinct `MARKERS`/`LINESTYLES`, despined axes, `>= 8 pt` readable print text, explicit axis units, per-group `n=...`, error-bar definition (`mean ± 95% CI`), and zero fabricated points.
3. **Pure Editable Vector SVG + >=300 DPI PNG**: Keep `svg.fonttype = "none"` and zero embedded raster `<image>` inside `.svg`.
4. **Full-vs-Deduplicated Transparency**: Disclose exact duplicate counts and note whether visual patterns hold after deduplication.

## 4-Step Bespoke Workflow

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/viz /app/output

# Step 1 — Inspect tables, dictionary units, IDs, duplicates & SHA-256
python3 "$SKILL_DIR/scripts/inspect_viz_case.py" --input-dir /input --out-dir /app/work/viz
```
Read `/input/task.md`, `/app/work/viz/viz_digest.md`, and `references/publication-viz-rules.md`.

**Step 2 — Author & run `/app/output/reproduce_figure.py` (`import pub_viz_toolkit`)**:
- Load the real data table (CSV/TSV/`.xlsx`/read-only SQLite).
- Craft **2 complementary publication panels** matched to `task.md` (`plot_grouped_jitter_ci`, `plot_scatter_with_ci`, `plot_forest_ci`, `add_sig_bracket`) via `save_dual_figure(fig, "/app/output/figure_main")` (or `write_fallback_svg` if matplotlib is absent).
- Record every plotted headline number in `FigureManifest` -> `/app/output/figure_data_manifest.json`.

**Step 3 — Author `/app/output/figure_caption.md` & `/app/output/result.json`**:
- Include standalone publication caption, axis units, error-bar definition, `n`, duplicate disclosure, **chart-selection rationale & rejected alternatives**, and exact numbers matching `figure_data_manifest.json`.
- Write strict finite JSON (`allow_nan=False`) via `write_strict_json()`.

```bash
# Step 4 — Non-destructive SHA-256, SVG purity, PNG header & 1-to-1 reconciliation audit
python3 "$SKILL_DIR/scripts/audit_pub_figure.py" \
  --profile /app/work/viz/viz_profile.json \
  --output-dir /app/output \
  --out-audit /app/work/viz/audit_report.json
```
Confirm `"passed": true` and `"error_count": 0`. Visually inspect `/app/output/figure_main.png` for overlap or clipping before finishing.

## Resources
- Visual rules & toolkit snippets: `references/publication-viz-rules.md`
- Scripts: `scripts/inspect_viz_case.py`, `scripts/pub_viz_toolkit.py`, `scripts/audit_pub_figure.py`
- Offline self-test: `examples/self_test.py`
