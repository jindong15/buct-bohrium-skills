# Publication Visualization & Journal Export Rules

## 1. Chart-Type Selection Matrix
| Data Structure & Goal | Recommended Chart | Visual Encoding | Explicitly Rejected Alternatives & Why |
|---|---|---|---|
| Categorical group (2–8 levels) vs Continuous outcome | Grouped mean ± 95% CI with overlaid individual points (or boxplot + jitter) | Position along shared continuous y-axis + Okabe-Ito color + group x-position + `n=` labels | Pie chart (angle/area distorts continuous comparison); plain bar chart without error bars or individual distribution; truncated y-axis bar chart (exaggerates differences) |
| Continuous X vs Continuous Y (correlation / regression) | Scatter plot with OLS linear fit line & correlation/R^2 annotation | Horizontal/vertical position + marker shape/color (if grouped) + solid fit line | Grouped bar chart (destroys continuous ordering); dual y-axis without shared scale rationale |
| Single continuous variable distribution | Histogram + median/IQR marker (or ECDF) | Position & bin count without smoothed density hallucination | 3D bar/cylinder chart (perspective distortion) |

## 2. Okabe-Ito Colorblind-Safe & Grayscale-Distinguishable Palette
1. Blue: `#0072B2` (marker: circle `o`)
2. Vermilion: `#D55E00` (marker: square `s`)
3. Bluish Green: `#009E73` (marker: triangle `^`)
4. Reddish Purple: `#CC79A7` (marker: diamond `D`)
5. Orange: `#E69F00` (marker: inverted triangle `v`)
6. Sky Blue: `#56B4E9` (marker: plus `+`)
7. Dark Neutral (axes/text/fit line): `#1F2937`

## 3. Journal Export Specifications
- **Vector deliverable**: Editable SVG (`svg.fonttype = 'none'`) and PDF (`pdf.fonttype = 42` TrueType embedding) with zero embedded raster `<image>` tags.
- **Raster deliverable**: PNG at `>= 300 DPI` (valid `pHYs` chunk indicating `>= 11811 pixels/meter`, width `>= 1000 px`).
- **Minimum typography**: Axis tick labels `>= 8 pt`, axis titles `>= 9.5 pt`, panel label `A` bold `>= 12 pt` at final single-column (`85 mm`) or double-column (`178 mm`) print width.
- **Mandatory Caption Elements**: Title sentence, plotted variables & units, sample size (`n=`), exact duplicate count disclosure, error-bar definition (`mean ± 95% CI` or `mean ± SD`), color/marker mapping, and statistical summary (`F/p` or `r/R^2`).
