# Series Figure Unification & Reuse Rules (`challenge-c6011c12` / G01 v3)

## 1. Anchor-First & Multimodal Image-Role Protocol (Mode A)
1. **Pass 1 (Anchor Figure)**: Generate/unify the anchor figure (`role="anchor"`, or first figure) using explicit `style_rules` or sampled reference-image colors locked in `style_config.json`.
2. **Pass 2 (Series Propagation)**: For every subsequent, replaced, or newly added figure, pass inputs in strict labeled roles:
   - **Image 1 (Anchor Style Reference)**: confirmed Anchor Figure output (locks finish, saturation, line weights, arrow heads, background brightness, typography).
   - **Image 2 (Source Content Layout)**: original source figure to preserve verbatim pathways, labels, node counts, and orientation.
   - **Images 3..K (Canonical Object Assets)**: exact object icons/assets mapped in `asset_mapping.json`.
3. **Incremental Figure N+1**: Call `build_style_registry.py --add-figure-json <new_fig.json>` to register and generate a style-locked prompt without mutating earlier figures.

## 2. `series_spec.json` v3 Schema (Mode B — Modular `<defs>` SVG + PNG)
```json
{
  "figures": [
    {
      "figure_id": "fig1",
      "panel_label": "a",
      "title": "Synthesis & Evaluation Workflow",
      "orientation": "landscape",
      "output_svg": "fig1.svg",
      "output_png": "fig1.png",
      "show_legend": true,
      "zones": [{"label": "Stage I", "node_ids": ["N1", "N2"], "color_role": "primary"}],
      "nodes": [
        {"id": "N1", "label": "Catalyst", "asset": "Catalyst", "icon": "catalyst", "count": 3, "color_role": "primary"},
        {"id": "N2", "label": "Inhibitor", "icon": "molecule", "color_role": "warning_inhibition"}
      ],
      "edges": [
        {"source": "N1", "target": "N2", "kind": "inhibition", "style": "dashed", "label": "blocks"}
      ]
    }
  ]
}
```
- **Built-in icons (14)**: `circle`, `hexagon`, `diamond`, `pill`, `flask`, `box`, `cell`, `dna`, `molecule`, `membrane`, `microscope`, `catalyst`, `battery`, `nanoparticle`.
- **External assets**: `asset_svg` (inlined cleanly into `<defs>` with `viewBox` normalization and `<script>` stripping) or `asset_image` (base64 `<image>` symbol).
- **Layout**: explicit `x`/`y` (0–1 normalized or px), OR `row`/`col` grid, OR automatic non-overlapping multi-row wrap (`> 4` landscape, `> 5` portrait).
- **Edge kinds**: `activation` (arrow), `inhibition` (T-bar), `bidirectional`; `style`: `solid`/`dashed`; non-adjacent and backward feedback edges auto-route via quadratic Bezier arcs.

## 3. Quantitative Cross-Series QA Thresholds (`audit_series.py` v3)
| Check | Warning | Hard Error (`rc=1`) |
|---|---|---|
| SVG font family | — | Primary font mismatch or inconsistent across SVGs |
| SVG chromatic palette | — | Zero palette overlap OR `> 35%` off-palette chromatic colors |
| SVG 2D node-box overlap | — | Any overlap (`> 2 px` tol) between `series-node` boxes |
| SVG node count vs `brief` | — | Rendered `series-node` count != declared `node_count` |
| Orientation (`landscape`/`portrait`) | Aspect drift `> 25%` vs source | Orientation flipped vs `brief` |
| Raster background RGB delta vs Anchor | `> 30` | `> 75` (dark-vs-light background drift) |
| Raster hue-histogram cosine vs Anchor | `< 0.45` | — |
| Blank / tiny raster | `< 120x120 px` | Uniform/blank (`extrema delta < 8`) |
