# Curve Digitization, Axis Calibration & Vector Redraw Rules (S05)

## 1. Coordinate Box & Scale Calibration
- **Spine Detection**: Always detect the actual left and bottom axis spines (longest neutral dark/gray pixel runs) including open 2-spine charts where top/right spines are absent.
- **Scale Mapping**:
  - `linear`: $x = x_{\min} + \frac{p_x - x_0}{x_1 - x_0}(x_{\max} - x_{\min})$, $y = y_{\min} + \frac{y_1 - p_y}{y_1 - y_0}(y_{\max} - y_{\min})$.
  - `log10`: $y = 10^{\log_{10}(y_{\min}) + f \cdot (\log_{10}(y_{\max}) - \log_{10}(y_{\min}))}$ for $y_{\min}, y_{\max} > 0$.
  - `box_height_ratio`: fraction $f = \frac{y_1 - p_y}{y_1 - y_0} \in [0, 1]$ (or scaled to explicit `[y_min, y_max]` if declared).

## 2. Series Separation & Crossing Tracking
- Compute nearest-neighbor RGB/HSV match against each series' target color while rejecting neutral black/gray pixels when target series are chromatic (prevents axis/gridline/label contamination).
- On multi-curve crossings, track the vertical centroid derivative (`pred = prev_y + prev_dy`) to maintain continuous curve identity across intersections.
- For vertical bar or 1–2 px stem/stick charts (`bar`/`stick`/`竖棒`), extract contiguous X clusters and read top bar edge `py_min` above baseline.

## 3. Pure-Vector Editable SVG Constraints
- Emit ONLY real vector elements (`<polyline>`, `<rect>`, `<line>`) with `data-series` attributes plus real editable `<text>` nodes (title, axis labels, exact ticks, legend).
- **STRICTLY FORBIDDEN**: Embedding `<image>` base64/href raster data inside `figure.svg`.
