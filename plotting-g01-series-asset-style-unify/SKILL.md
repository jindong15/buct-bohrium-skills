---
name: plotting-g01-series-asset-style-unify
description: Multi-figure scientific series asset reuse and visual style unification workflow for Harbor G01 (challenge-c6011c12, v2). Catalogs figures, object counts, orientation, and replacement assets, builds reusable style_config.json and asset_mapping.json registries, enforces Anchor-First visual unification across existing, replaced, and newly added figures (supporting BOTH runtime image-gen/edit models AND deterministic modular <defs> SVG+PNG rendering via render_series_svg.py), and audits cross-figure SVG palette/font parity, raster background-tone parity, orientation preservation, and output_contract.
---

# Series Figure Asset Reuse & Style Unification (`challenge-c6011c12` / G01 — v2)

Unifies visual style (icon/object drawing style, color palette, stroke weights, arrows, and typography) and asset assignments across multi-figure scientific sets, ensuring newly added or replaced figures strictly inherit the same confirmed Style Bible and asset registry.

---

## Core Rules (Non-Negotiable)

1. **Exact Asset Mapping & Object Counts**:
   - Use ONLY the specified canonical asset/icon for each named object/stage and match required quantities verbatim across every figure.
2. **Single Locked Style Bible (`style_config.json`)**:
   - Derive ONE reusable style specification (primary/secondary/accent hex palette, font family, title/node/label pt sizes, stroke width, corner radius, arrow style, icon finish) and apply it identically to every existing, replaced, and newly added figure in the series.
3. **Preserve Scientific Content, Orientation & Node Counts**:
   - NEVER change a figure's original scientific relationships, node counts, or orientation (`landscape` vs `portrait`) unless explicitly requested.
4. **Anchor-First Two-Pass Unification & Reusable Deliverables**:
   - Pass 1: Produce and verify the **Anchor Figure** first; lock its confirmed visual tokens.
   - Pass 2: Pass `[confirmed_anchor_figure + style_config.json + asset_mapping.json + assigned_assets]` into EVERY remaining, replaced, and newly added figure so zero style drift occurs.
   - Deliver real figure files (editable SVG + PNG preview whenever requested by `case.json`/`task.md`; use `scripts/render_series_svg.py` for modular `<defs>` vector sets or the runtime image model from `environment/resources.yaml` for raster/illustrated figures), reusable `style_config.json` + `asset_mapping.json`, and `/app/output/result.json`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_case.py` | Catalogs all series figures (existing, replaced, newly added), source orientations, object/node counts, asset files, `output_contract`, and safe `environment/resources.yaml` models. |
| `scripts/build_style_registry.py` | Generates reusable `style_config.json`, `asset_mapping.json`, and per-figure Anchor-First locked generation prompts (`/app/work/figure_prompts/*.txt`). |
| `scripts/render_series_svg.py` | Deterministic modular `<defs>` icon/marker SVG + PNG (`cairosvg`/`rsvg-convert`/`inkscape`) renderer enforcing 100% locked palette, fonts, stroke widths, and orientation across all figures in a vector series. |
| `scripts/audit_series.py` | Verifies every figure exists & is non-empty, checks orientation parity vs source, audits SVG XML well-formedness & palette/font consistency, checks raster PNG/JPG background-tone consistency vs anchor, verifies reusable config completeness, and validates `/app/output/result.json` against `output_contract`. |
| `references/series-unification-rules.md` | Anchor-First series unification protocol, SVG `<defs>` icon reuse, adding/replacing new figures, and consistency QA checklist. |
| `examples/self_test.py` | Self-contained 3-figure series test (including 1 newly added portrait figure) verifying modular `<defs>` SVG rendering, style registry validation, and orientation/palette mismatch failure detection. |

---

## 5-Step Execution Workflow

### Step 1 — Catalog Series Figures, Assets & Runtime Resources (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/figure_prompts /app/output
python3 "$SKILL_DIR/scripts/inspect_case.py" \
  --input-dir /input \
  --out /app/work/series_brief.json
```
Read `/app/work/series_brief.json` and `references/series-unification-rules.md`.

### Step 2 — Build Reusable Style Config & Asset Mapping Registry
```bash
python3 "$SKILL_DIR/scripts/build_style_registry.py" \
  --brief /app/work/series_brief.json \
  --style-out /app/output/style_config.json \
  --mapping-out /app/output/asset_mapping.json \
  --prompts-dir /app/work/figure_prompts
```
Inspect `style_config.json` and `asset_mapping.json` to ensure every palette color, font, and asset-to-stage quantity matches `case.json`/`task.md` verbatim.

### Step 3 — Anchor-First Figure Generation (Image Model &/or Modular `<defs>` SVG+PNG)
- **For illustrated/raster image-gen cases**: Generate and verify the **Anchor Figure** first using the runtime model in `environment/resources.yaml`; then pass `[anchor_figure + style_config.json + asset_mapping.json + per-figure assets]` for every remaining, replaced, and newly added figure.
- **For vector/diagram SVG+PNG cases**: Author `/app/work/series_spec.json` and run `python3 "$SKILL_DIR/scripts/render_series_svg.py" --spec /app/work/series_spec.json --style /app/output/style_config.json --output-dir /app/output` so every figure shares identical `<defs>` icons, arrow markers, palette hexes, and fonts.

### Step 4 — Side-by-Side Visual & Structural Consistency Audit
Inspect all figures side-by-side (equal background brightness, identical palette saturation, consistent icon geometry, unified font family/size, exact object counts, preserved orientation & node counts, zero leftover old styles). Re-generate any outlier figure referencing the confirmed Anchor Figure directly.

### Step 5 — Finalize `result.json` & Run Automated Series Audit
Write `/app/output/result.json` containing `case_id`, all `output_contract` fields, per-figure `series_manifest` (including `figure_id`, `role`, `orientation`, `node_count`, `used_assets`, `output_files`), paths to reusable `style_config.json` & `asset_mapping.json`, `evidence`, `status`, and `uncertainties`. Then run:
```bash
python3 "$SKILL_DIR/scripts/audit_series.py" \
  --brief /app/work/series_brief.json \
  --style /app/output/style_config.json \
  --mapping /app/output/asset_mapping.json \
  --output-dir /app/output \
  --report-out /app/work/series_audit.json
```
Confirm `"passed": true` and `"error_count": 0`.
