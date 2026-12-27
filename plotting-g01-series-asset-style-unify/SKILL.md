---
name: plotting-g01-series-asset-style-unify
description: Multi-figure scientific series asset reuse and visual style unification workflow for Harbor G01 (challenge-c6011c12, v5). Classifies reference/asset/source files, samples real reference palettes, builds data-driven style_config.json and asset_mapping.json registries with incremental Figure N+1 support, routes Mode A (Anchor-First multi-reference image-gen) vs Mode B (modular <defs> SVG+PNG rendering with 14 icons, external SVG/raster inlining, exact visual object counts, multi-row/grid/zone layout, CJK wrapping, and smart Bezier routing), enforces strict background-drift/palette/orientation-flip blocking audits, builds series_contact_sheet.png for mandatory visual repair loops, and syncs result.json merge-safely.
---

# Series Figure Asset Reuse & Style Unification (`challenge-c6011c12` / G01 — v5)

Unifies visual style (object drawing finish, icons, color palette, stroke weights, arrows, background tone, and typography) and canonical asset counts across multi-figure scientific sets, ensuring newly added or replaced figures (`N+1`) strictly inherit the confirmed Style Bible and asset registry.

---

## Core Rules (Non-Negotiable)

1. **Exact Asset Mapping & Visual Object Counts**:
   - Use ONLY the specified canonical asset/icon for each named object/stage and match required quantities verbatim across every figure (both in multimodal prompts and in vector `render_series_svg.py`, which draws exact visual mini-icon counts).
2. **Single Locked Data-Driven Style Bible (`style_config.json`)**:
   - Priority merge: `explicit case.json style_rules > reference_style_image sampled palette > scientific flat-vector defaults`. Lock one palette, font stack (with CJK fallback), stroke weights, corner radii, and icon finish for the entire series.
3. **Preserve Scientific Content, Orientation & Node Counts**:
   - NEVER drop/hallucinate nodes, alter causal arrows, or flip orientation (`landscape` vs `portrait`) unless explicitly requested.
4. **Anchor-First Two-Pass Unification & Reusable Figure N+1 Delivery**:
   - Pass 1: Produce and inspect the **Anchor Figure** first.
   - Pass 2: Pass `[confirmed Anchor + style_config.json + asset_mapping.json + assigned assets]` into every remaining, replaced, and newly added figure.
   - Deliver real figure files (editable SVG + PNG preview when requested), reusable `style_config.json` + `asset_mapping.json`, `series_contact_sheet.png` for side-by-side QA, `series_consistency_report.md`, and `/app/output/result.json`.

---

## Two Execution Modes (Route Explicitly Based on `environment/resources.yaml` & Assets)

1. **Inspect `environment/resources.yaml` FIRST** to identify the runtime image-generation / image-editing tool available.
2. **Mode A — Multimodal Image-Gen / Edit Model (Illustrated / Raster Series)**:
   Use the structured Anchor-First prompts in `/app/work/figure_prompts/<fid>_prompt.txt` (`[INPUT_IMAGE_ROLES]`, `[STYLE_BIBLE_LOCK]`, `[CONTENT_AND_ORIENTATION_LOCK]`, `[ASSIGNED_ASSETS_AND_EXACT_COUNTS]`, `[NEGATIVE_CONSTRAINTS]`).
   - **Pass 1**: Generate and visually inspect the **Anchor Figure (`fig1`)** first.
   - **Pass 2**: For **every** Figure `2..N` (including replaced or newly added `N+1`), pass **BOTH** the confirmed Anchor Figure 1 image **AND** the required canonical asset images as multimodal image inputs alongside its prompt — never generate Figure `2..N` from text alone.
3. **Mode B — Deterministic Modular `<defs>` SVG + PNG (Vector / Editable Schematic Cases)**:
   Author `/app/work/series_spec.json` (see `references/series-unification-rules.md`) and run `scripts/render_series_svg.py` using `style_config.json` + `asset_mapping.json`. Supports 14 built-in scientific icons, external SVG/raster asset inlining into `<defs>`, exact visual object counts, non-overlapping multi-row/grid/zone layout, CJK+Latin `<tspan>` wrapping, and smart Bezier routing (`activation`, `inhibition` T-bar, `bidirectional`). Clean `panel_label` typography is kept unadorned (no clashing box badges).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_case.py` | Auto-classifies `canonical_asset_files`, `reference_style_images`, `source_series_figures`; inspects `.svg` structure/nodes & samples raster `bg_hex` + top-5 dominant colors; parses `output_contract` & safe `resources.yaml`. |
| `scripts/build_style_registry.py` | Builds data-driven `style_config.json`, `asset_mapping.json`, and multimodal Anchor-First prompts; supports `--add-figure-json` for incremental Figure N+1 reuse. |
| `scripts/render_series_svg.py` | Modular `<defs>` SVG + multi-backend PNG renderer (`cairosvg -> rsvg-convert -> resvg -> inkscape -> magick/convert`) with 14 icons, external SVG/raster asset inlining, visual counts, multi-row/grid/zone layout, CJK wrapping, Bezier edges, legend strip, and `--figure-id` single-figure updates. |
| `scripts/audit_series.py` | Audits SVG XML, `<defs>`, font uniformity, chromatic palette compliance (`<= 35%` off-palette), 2D node-box overlaps, exact node counts, raster blank/size, border RGB delta (`warn > 30`, `err > 75`), chromatic hue-histogram cosine similarity (`warn < 0.45`), orientation parity, builds `series_contact_sheet.png`, supports `--sync-result` and `--md-report-out`. |
| `references/series-unification-rules.md` | Multimodal image-role protocol, `series_spec.json` v3 schema, and quantitative QA thresholds. |
| `examples/self_test.py` | Offline 3-figure v3 verification (auto multi-row 6-node anchor + visual counts + external SVG inlining + inhibition edge + zone panel + bilingual portrait) plus 5 negative guards. |

---

## 5-Step Execution Workflow

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/figure_prompts /app/output

# Step 1 — Catalog series figures, assets, reference palettes & contract
python3 "$SKILL_DIR/scripts/inspect_case.py" --input-dir /input --out /app/work/series_brief.json

# Step 2 — Build data-driven style_config.json, asset_mapping.json & Anchor-First prompts
python3 "$SKILL_DIR/scripts/build_style_registry.py" \
  --brief /app/work/series_brief.json \
  --style-out /app/output/style_config.json \
  --mapping-out /app/output/asset_mapping.json \
  --prompts-dir /app/work/figure_prompts

# Step 3 — Generate Anchor Figure first, then unify/add remaining figures
# (Mode A: call runtime image model with /app/work/figure_prompts/<fid>_prompt.txt;
#  Mode B: render editable SVGs + PNG previews via render_series_svg.py)
python3 "$SKILL_DIR/scripts/render_series_svg.py" \
  --spec /app/work/series_spec.json \
  --style /app/output/style_config.json \
  --mapping /app/output/asset_mapping.json \
  --output-dir /app/output

# Step 4 & 5 — Audit consistency, build contact sheet, sync result.json & write Markdown report
python3 "$SKILL_DIR/scripts/audit_series.py" \
  --brief /app/work/series_brief.json \
  --style /app/output/style_config.json \
  --mapping /app/output/asset_mapping.json \
  --output-dir /app/output \
  --report-out /app/work/series_audit.json \
  --contact-sheet-out /app/work/series_contact_sheet.png \
  --md-report-out /app/output/series_consistency_report.md \
  --sync-result
```

Inspect `/app/work/series_contact_sheet.png` side-by-side and confirm `"passed": true` and `"error_count": 0` in `series_audit.json`. **Mandatory Visual Repair Loop**: if `audit_series.py` blocks on severe background drift (`RGB delta > 75`), off-palette chromatic drift (`> 35%`), orientation flip, or node-count mismatch — OR if visual inspection of `series_contact_sheet.png` reveals mismatched icon finish, stroke weight, or font — regenerate ONLY the offending figure(s) (up to **2 targeted passes**) while passing the confirmed Anchor Figure + locked assets, then re-run `audit_series.py`. For incremental **Figure N+1** additions, call `build_style_registry.py --add-figure-json new_fig.json` and `render_series_svg.py --figure-id <new_id>` without altering the locked Anchor style.
