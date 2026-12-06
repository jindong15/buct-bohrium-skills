---
name: plotting-curve-digitizer-svg
description: Recovers numerical series data from PNG/JPG line or vertical bar plot images using meta.json axis calibration (linear, log10, or box-height-ratio) and color-based series separation, then redraws an editable vector figure.svg (editable text + true vector primitives, zero embedded raster) alongside data.csv (series,x,y) and result.json.
---

# Curve Image Digitizer & Editable SVG Redrawer (`challenge-c429b75d`)

Extracts visible series data `(series, x, y)` from a PNG/JPG 2D line or bar chart using `meta.json` axis/color metadata and produces a **true editable vector `figure.svg`** (never embedding the original raster image).

---

## Core Rules (Non-Negotiable)

1. **Exact Calibration & Series Separation**: Locate the plot frame `(x0, y0, x1, y1)`, calibrate X (linear) and Y (`linear` | `log` | `box_height_ratio`), and separate each series by its `meta.json` color/type.
2. **Required Output Formats**:
   - `data.csv`: Exact header `series,x,y` reflecting visible curves/bars.
   - `figure.svg`: True SVG vector primitives (`<polyline>`, `<rect>`, `<line>`) and editable `<text>` elements for title, axis labels, ticks, and legend. **NEVER** embed `<image>` raster data inside `figure.svg`.
   - `result.json`: Unified `case_id`, `result`, `evidence`, `status`, `uncertainties`.
3. **Honest Boundaries**: Recovered values are visual estimates from the image, not original lab records; do not handle natural photos, concept illustrations, or complex CAD drawings.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/digitize.py` | CLI `digitize.py <图片> <meta.json> <输出目录>` detecting plot frame, calibrating linear/log/ratio axes, extracting line/bar series to `data.csv`, and rendering pure vector `figure.svg` + `result.json`. |
| `examples/self_test.py` | Synthesizes a 2-series PNG curve plot in `tempfile`, runs `digitize.py`, and verifies recovered `data.csv` accuracy (`MAE < 2.5`) and editable `<text>`/`<polyline>` in `figure.svg` (zero `<image>` tags). |

---

## 2-Step Execution Workflow

### Step 1 — Run `digitize.py` on Case Inputs (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/digitize.py" \
  /input/<image_file> \
  /input/<meta.json> \
  /app/output
```
### Step 2 — Verify `/app/output/data.csv`, `figure.svg`, and `result.json`
Confirm `data.csv` has header `series,x,y` with non-empty rows for every series in `meta.json`, and `figure.svg` contains editable `<text>` and vector `<polyline>`/`<rect>` elements matching `meta.json` labels and colors.
