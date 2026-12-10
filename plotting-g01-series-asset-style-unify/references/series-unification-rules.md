# Series Figure Unification & Reuse Rules (G01)

## 1. Anchor-First Execution Pattern
1. Select the canonical anchor figure (explicitly tagged `role: anchor`, or `fig01`).
2. Establish the single Style Bible (`style_config.json`) + object-to-asset table (`asset_mapping.json`).
3. Render and verify the anchor figure first.
4. Pass the confirmed anchor image + Style Bible + assigned assets together when unifying every subsequent existing, replaced, or newly added figure.

## 2. Preserving Scientific Content, Orientation & Node Counts
- **Landscape vs Portrait**: Never flip a landscape panel into portrait (or vice versa) during style transfer unless explicitly instructed.
- **Node Count & Label Integrity**: Count every stage/node/cell/instrument component before and after unification; zero nodes or arrows may be dropped or hallucinated.

## 3. Dual Vector (SVG) + Preview (PNG) & Registry Reuse
- When generating editable SVG series figures, define shared icon geometry and arrow markers inside a consistent `<defs>` block derived from `style_config.json`, apply exact hex tokens from `palette`, and set uniform `font-family` attributes on every `<text>` element.
- Any newly added figure later in the project reads `style_config.json` and `asset_mapping.json` directly so Series N+1 matches Series 1..N automatically.
