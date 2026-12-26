---
name: plotting-g01-series-asset-style-unify
description: Multi-figure scientific series asset reuse and visual style unification workflow for Harbor G01 (challenge-c6011c12, v3). Classifies reference/asset/source files, samples real reference palettes, builds data-driven style_config.json and asset_mapping.json registries with incremental Figure N+1 support, provides both Mode A (multimodal image-gen Anchor-First prompts) and Mode B (modular <defs> SVG+PNG rendering with 14 icons, external SVG/raster asset inlining, exact visual object counts, multi-row/grid/zone layout, CJK wrapping, and smart Bezier routing), builds a side-by-side series contact sheet, and audits SVG font/palette/overlap/node-count parity, raster tone/hue similarity, and output_contract.
---

# Series Figure Asset Reuse & Style Unification (`challenge-c6011c12` / G01 — v4)

Unifies visual style (object drawing finish, icons, color palette, stroke weights, arrows, background tone, and typography) and canonical asset counts across multi-figure scientific sets, ensuring newly added or replaced figures (`N+1`) strictly inherit the confirmed Style Bible and asset registry. Includes journal-style rounded `panel_label` badges in Mode B, strict anchor-consistency lock in Mode A prompts, merge-safe `--sync-result`, and non-blocking heuristic drift/palette warnings so valid multimodal generations are never falsely blocked.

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

## Two Execution Modes (Choose Based on Case Assets & `resources.yaml`)

- **Mode A — Multimodal Image-Gen / Edit Model (Illustrated / Raster Cases)**:
  Use the structured Anchor-First prompts in `/app/work/figure_prompts/<fid>_prompt.txt` (`[INPUT_IMAGE_ROLES]`, `[STYLE_BIBLE_LOCK]`, `[CONTENT_AND_ORIENTATION_LOCK]`, `[ASSIGNED_ASSETS_AND_EXACT_COUNTS]`, `[NEGATIVE_CONSTRAINTS]`) with the runtime image model declared in `environment/resources.yaml`.
- **Mode B — Deterministic Modular `<defs>` SVG + PNG (Vector / Diagram Cases)**:
  Author `/app/work/series_spec.json` (see `references/series-unification-rules.md`) and run `scripts/render_series_svg.py` using `style_config.json` + `asset_mapping.json`. Supports 14 built-in scientific icons, external SVG/raster asset inlining into `<defs>`, exact visual object counts, non-overlapping multi-row/grid/zone layout, CJK+Latin `<tspan>` wrapping, and smart Bezier routing (`activation`, `inhibition` T-bar, `bidirectional`).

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

Inspect `/app/work/series_contact_sheet.png` side-by-side and confirm `"passed": true` and `"error_count": 0` in `series_audit.json`. For incremental **Figure N+1** additions, call `build_style_registry.py --add-figure-json new_fig.json` and `render_series_svg.py --figure-id <new_id>` without altering the locked Anchor style.
