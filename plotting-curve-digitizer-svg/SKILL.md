---
name: plotting-curve-digitizer-svg
description: Recovers numerical series data from PNG/JPG line or vertical bar/stick plot images using meta.json axis calibration (outward/inward tick-mark least-squares fit, reversed axes, linear/log10/box_height_ratio), automatic interior legend-box and gray-gridline masking, two-stage adaptive empirical RGB/HSV color calibration, and crossing-aware curve tracking, then redraws an editable pure-vector figure.svg (zero embedded raster) alongside data.csv (series,x,y) and contract-compliant result.json.
---

# Curve Image Digitizer & Editable SVG Redrawer (`challenge-c429b75d` / S05 — v3)

Recovers visually readable `(series, x, y)` values from PNG/JPG 2D line or vertical bar/stick plot images using `meta.json` and `/input/case.json`, and produces a **true editable pure-vector `figure.svg`** (`<polyline>`/`<rect>` + editable `<text>`, never `<image>`) alongside `data.csv` and `/app/output/result.json`.

---

## Core Rules (Non-Negotiable)

1. **Exact Harbor Interface & Contract Compliance**:
   - Inspect `/input/case.json` and `task.md` first (or pass `--case-json`) so `result.json` satisfies `case_id` and every field of `output_contract`.
   - Exact CLI invocation supported at both skill root and `scripts/`:
     `python3 digitize.py <图片> <meta.json> <输出目录>`
2. **Sub-Pixel Tick Calibration, Adaptive Color & Interference Immunity**:
   - Prefer outermost dark plot spines over interior gray gridlines, detect outward/inward tick marks for least-squares pixel-to-value calibration (handling Matplotlib 5% margins and reversed X axes such as FTIR `4000 -> 400`), auto-mask interior legend frames & gray gridlines, and snap nominal `meta.json` colors to empirical curve RGB/HSV centroids before extraction.
   - Support open 2-spine charts, curve crossings, black/dark curves on gridlines, `linear`/`log10`/`box_height_ratio` Y-scales, and closely spaced 1–2 px thin vertical sticks (`gap <= 1`).
3. **Pure Editable Vector `figure.svg`**:
   - Emit real vector `<polyline>` / `<rect>` primitives tagged with `data-series` and editable `<text>` elements for title, axes, ticks, and legend.
   - **STRICTLY FORBIDDEN**: Embedding the original PNG/JPG inside `figure.svg` as `<image>`.
4. **Diagnostic Verification & Honest Visual Estimation Boundary**:
   - Inspect the quantitative `calibration`, `auto_legend_boxes`, and `series_diagnostics` emitted by `digitize.py` (never assume zero-point or clipped series passed). If a corner legend lacked a border or spines had unusual color, re-run with `--plot-box X0 Y0 X1 Y1` and/or `--exclude-rect X0 Y0 X1 Y1`.
   - Recovered numbers are visual image estimates, never claimed to equal lost raw lab records.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `digitize.py` | Root-level CLI wrapper forwarding directly to `scripts/digitize.py`. |
| `scripts/inspect_case.py` | Discovers `/input` images, `meta.json`, `case.json`, `task.md`, and `output_contract`. |
| `scripts/digitize.py` | Multi-schema `meta.json` parser, gridline-immune open/closed spine detector, tick-mark least-squares calibrator, auto legend-box & gridline masker, two-stage adaptive RGB/HSV color calibrator, crossing-aware line & dense-stick extractor, pure-vector SVG writer, and `result.json` writer. |
| `scripts/validate_output.py` | Audits `data.csv` (`series,x,y`, finite numbers, full series coverage), `figure.svg` (XML valid, zero `<image>`, editable `<text>`, `data-series` geometry), and `result.json` (`case_id` + `output_contract`). |
| `references/digitization-calibration-rules.md` | Axis scale formulas, tick-mark fitting, legend masking, crossing tracking, and vector QA rules. |
| `examples/self_test.py` | 6-scenario verification suite (inset-tick open-spine + unannounced legend box, gray gridlines + black curve, reversed-X FTIR, `log10`, closely spaced `box_height_ratio` sticks, and forbidden `<image>` rejection). |

---

## 3-Step Execution Workflow

### Step 1 — Inspect Case & Locate Inputs (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/inspect_case.py" --input-dir /input --out /app/work/s05_brief.json
```

### Step 2 — Run `digitize.py` & Review Quantitative Diagnostics (1 call)
```bash
python3 "$SKILL_DIR/digitize.py" \
  /input/<image_file> \
  /input/<meta.json> \
  /app/output \
  --case-json /input/case.json \
  --debug-overlay /app/work/debug_overlay.png
```
Check the printed JSON `result`:
- Verify `calibration.x_mode` / `y_mode`, `plot_box_px`, `auto_legend_boxes`, and every series' `count`, `calibrated_hex`, `x_obs`, and `y_obs`.
- If any series has `count == 0`, or `y_obs` looks clipped by a borderless legend or wrong box, inspect the image/meta and re-run with explicit `--plot-box X0 Y0 X1 Y1` and/or `--exclude-rect X0 Y0 X1 Y1`.

### Step 3 — Deterministic Output Validation (1 call)
```bash
python3 "$SKILL_DIR/scripts/validate_output.py" \
  --output-dir /app/output \
  --meta /input/<meta.json> \
  --case-json /input/case.json
```
Confirm `"passed": true` and `"error_count": 0`.
