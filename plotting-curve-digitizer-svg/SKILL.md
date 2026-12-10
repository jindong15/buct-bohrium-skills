---
name: plotting-curve-digitizer-svg
description: Recovers numerical series data from PNG/JPG line or vertical bar/stick plot images using meta.json axis calibration (linear, log10, or box_height_ratio) across flat, nested, and tick-based schemas with nearest-color/HSV separation and curve-crossing tracking, then redraws an editable pure-vector figure.svg (zero embedded raster) alongside data.csv (series,x,y) and contract-compliant result.json.
---

# Curve Image Digitizer & Editable SVG Redrawer (`challenge-c429b75d` / S05 — v2)

Recovers visually readable `(series, x, y)` values from PNG/JPG 2D line or vertical bar/stick plot images using `meta.json` and `/input/case.json`, and produces a **true editable pure-vector `figure.svg`** (`<polyline>`/`<rect>` + editable `<text>`, never `<image>`) alongside `data.csv` and `/app/output/result.json`.

---

## Core Rules (Non-Negotiable)

1. **Exact Harbor Interface & Contract Compliance**:
   - Inspect `/input/case.json` and `task.md` first (or use `--case-json`) so `result.json` satisfies `case_id` and every field of `output_contract`.
   - Exact CLI invocation supported at both skill root and `scripts/`:
     `python3 digitize.py <图片> <meta.json> <输出目录>`
2. **Accurate Calibration & Multi-Schema `meta.json` Support**:
   - Normalize flat keys (`x_min`, `x_range`), nested `x_axis`/`y_axis`/`axes`, `x_ticks`/`y_ticks`, English & Chinese color names (`tab:blue`, `#rrggbb`, `红`/`蓝`/`绿`), and Y scales (`linear`, `log10`, `box_height_ratio`).
   - Support open 2-spine charts (top/right spines absent), inside legend boxes (`--exclude-rect` / `legend_box`), curve crossings (slope continuity tracking), and 1–2 px thin vertical sticks as well as wide bars.
3. **Pure Editable Vector `figure.svg`**:
   - Use real vector `<polyline>` / `<rect>` primitives with `data-series` tags and editable `<text>` elements for title, axes, ticks, and legend.
   - **STRICTLY FORBIDDEN**: Embedding the original PNG/JPG inside `figure.svg` as `<image>`.
4. **Honest Visual Estimation Boundary**:
   - Recovered numbers are visual image estimates, never claimed to equal lost raw lab records; does not vectorize natural photos, conceptual illustrations, or CAD drawings.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `digitize.py` | Root-level CLI wrapper forwarding directly to `scripts/digitize.py`. |
| `scripts/inspect_case.py` | Discovers `/input` images, `meta.json`, `case.json`, `task.md`, and `output_contract`. |
| `scripts/digitize.py` | Multi-schema `meta.json` parser, open/closed spine detector, HSV+RGB nearest-series classifier with crossing tracker, bar/stick cluster extractor, pure-vector SVG writer, optional `--debug-overlay`, and contract-aware `result.json` writer. |
| `scripts/validate_output.py` | Audits `data.csv` (`series,x,y`, finite numbers, full series coverage), `figure.svg` (XML valid, zero `<image>`, editable `<text>`, `data-series` geometry), and `result.json` (`case_id` + `output_contract`). |
| `references/digitization-calibration-rules.md` | Axis scale formulas, spine detection, crossing tracking, and vector QA rules. |
| `examples/self_test.py` | Self-contained 3-chart verification suite (`linear` open-spine + legend box + Chinese colors; `log10` nested axes; `box_height_ratio` vertical stick/bars). |

---

## 3-Step Execution Workflow

### Step 1 — Inspect Case & Locate Inputs (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/inspect_case.py" --input-dir /input --out /app/work/s05_brief.json
```

### Step 2 — Run `digitize.py` with Optional Debug Overlay (1 call)
```bash
python3 "$SKILL_DIR/digitize.py" \
  /input/<image_file> \
  /input/<meta.json> \
  /app/output \
  --case-json /input/case.json \
  --debug-overlay /app/work/debug_overlay.png
```
Inspect `/app/work/debug_overlay.png` visually! If a legend inside the plot contaminated a curve or spines had unusual margins, pass `--exclude-rect` in `meta.json` or `--plot-box X0 Y0 X1 Y1` and re-run.

### Step 3 — Deterministic Output Validation (1 call)
```bash
python3 "$SKILL_DIR/scripts/validate_output.py" \
  --output-dir /app/output \
  --meta /input/<meta.json> \
  --case-json /input/case.json
```
Confirm `"passed": true` and `"error_count": 0`.
