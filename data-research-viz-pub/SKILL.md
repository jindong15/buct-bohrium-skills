---
name: data-research-viz-pub
description: Turnkey publication-grade 2-panel (a + b) scientific data visualization Skill (v4) for SQLite (.db/.sqlite/.sqlite3), CSV/TSV, and XLSX datasets (challenge-9562cc8d). Separates data vs dictionary tables, excludes IDs, recognizes integer-coded class columns, checks SQLite-vs-CSV parity, selects chart type with rejected alternatives, renders Okabe-Ito colorblind-safe editable vector SVG + >=300 DPI PNG (+ PDF when matplotlib is present), emits reproduce_figure.py and standalone caption, and runs strict 1-to-1 raw-data reconciliation auditing (<= 1e-4).
---

# Research Data Visualization (`data-research-viz-pub` — v4)

Fast, turnkey 2-panel (`a` + `b`) publication plotting pipeline combining **immediate end-to-end execution**, **exact Student-t / Fisher-z / Welch ANOVA / BH-FDR statistics**, **Okabe-Ito colorblind & grayscale-safe styling**, **dual vector SVG + 300 DPI PNG delivery**, and **1-to-1 raw-data reconciliation auditing (`<= 1e-4`)**.

## Hard Guardrails
1. **Separate Data vs. Dictionary Tables & Exclude IDs**: Never plot `data_dictionary` tables or sequential ID columns (`id`, `row_id`, `1..N`); automatically recognize integer-coded class columns (`target`, `class`, `cultivar`, `species`, `y`, `origin`, `variety`).
2. **No Misleading Charts**: Never connect unordered groups with lines, truncate bar baselines, or use dual-y axes or pie charts for continuous means; document rejected alternatives in `figure_caption.md`.
3. **Colorblind & Grayscale Accessibility**: Encode groups using the Okabe-Ito palette (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`, `#E69F00`, `#56B4E9`) paired with distinct marker shapes.
4. **Dual Publication Formats & Raw-Data Fidelity**: Deliver editable vector `figure_main.svg` (`<text>`, zero embedded `<image>`), `>= 300 DPI` `figure_main.png` (plus `figure_main.pdf` when `matplotlib` is installed), `reproduce_figure.py`, standalone `figure_caption.md`, and strict finite `result.json` (`allow_nan=False`).
5. **Visual Inspection Required**: After rendering, inspect `/app/output/figure_main.png` for label clipping, overlap, legend collisions, or missing units; re-run with explicit `--x-col`/`--y-col`/`--group-col`/`--chart-type` flags if the task requests specific variables.

## 3-Step Execution Workflow

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/viz /app/output

# Step 1 — Profile SQLite/CSV/TSV/XLSX, extract dictionary units, verify parity & plan 2-panel chart
python3 "$SKILL_DIR/scripts/inspect_viz_case.py" --input-dir /input --out-dir /app/work/viz

# Step 2 — Render 2-panel (a + b) publication SVG + 300 DPI PNG (+ PDF), caption, manifest & reproduce_figure.py
python3 "$SKILL_DIR/scripts/render_pub_figure.py" \
  --profile /app/work/viz/viz_profile.json \
  --out-dir /app/output \
  --dpi 300
# Optional overrides: --table <tbl> --chart-type <grouped_comparison|scatter_regression> --x-col <col> --y-col <col> --group-col <col>

# Step 3 — Audit SVG XML, 300 DPI PNG, caption, finite JSON, raw SHA-256 & 1-to-1 numeric reconciliation
python3 "$SKILL_DIR/scripts/audit_pub_figure.py" \
  --profile /app/work/viz/viz_profile.json \
  --manifest /app/output/figure_data_manifest.json \
  --svg /app/output/figure_main.svg \
  --png /app/output/figure_main.png \
  --caption /app/output/figure_caption.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-audit /app/work/viz/viz_audit.json
```

Inspect `/app/output/figure_main.png` visually and append any case-specific narrative interpretations or extra panels requested by `/input/task.md` directly to `figure_caption.md` or `result.json` (merge-safe — existing custom keys are never overwritten). Confirm `"passed": true` and `"error_count": 0`.

## Resources
- Publication design & accessibility rules: `references/publication-viz-rules.md`
- Scripts: `scripts/inspect_viz_case.py`, `scripts/render_pub_figure.py`, `scripts/audit_pub_figure.py`
- Offline self-test: `examples/self_test.py`
