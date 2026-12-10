---
name: plotting-g01-series-asset-style-unify
description: Multi-figure scientific series asset reuse and visual style unification workflow for Harbor G01 tasks. Catalogs figures, object counts, orientation, and replacement assets, builds reusable style_config.json and asset_mapping.json registries, enforces Anchor-First visual unification across existing and newly added figures (supporting runtime image-gen/edit models and editable SVG+PNG outputs), and audits series consistency against output_contract.
---

# Series Figure Asset Reuse & Style Unification (`challenge-c6011c12` / G01)

Unifies visual style (icon/object drawing style, color palette, stroke weights, arrows, and typography) and asset assignments across multi-figure scientific sets, ensuring newly added or replaced figures strictly inherit the same confirmed Style Bible and asset registry.

---

## Core Rules (Non-Negotiable)

1. **Exact Asset Mapping & Object Counts**:
   - Use ONLY the specified canonical asset/icon for each named object/stage and match required quantities verbatim.
2. **Single Locked Style Bible (`style_config.json`)**:
   - Derive one reusable style specification (primary/accent hex palette, font family, title/node/label pt sizes, stroke width, corner radius, arrow style, icon finish) and apply it identically to every existing, replaced, and newly added figure in the series.
3. **Preserve Scientific Content, Orientation & Node Counts**:
   - NEVER change a figure's original scientific relationships, node counts, or orientation (`landscape` vs `portrait`) unless explicitly requested.
4. **Anchor-First Unification & Reusable Deliverables**:
   - Unify/confirm the anchor figure first, lock its style tokens, then pass `[anchor_figure + Style Bible + assigned_assets]` when producing every remaining and newly added figure.
   - Deliver actual generated figure files (including editable SVG + PNG preview whenever required by `case.json` / `task.md`), reusable `style_config.json` + `asset_mapping.json` (or exact contract filenames), and `/app/output/result.json`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_case.py` | Catalogs all series figures (existing, replaced, newly added), source orientations, object/node counts, asset files, `output_contract`, and safe `environment/resources.yaml` models. |
| `scripts/build_style_registry.py` | Generates reusable `style_config.json`, `asset_mapping.json`, and per-figure Anchor-First locked generation specs (`/app/work/figure_prompts/*.txt` & SVG `<defs>` templates). |
| `scripts/audit_series.py` | Verifies every figure exists & is non-empty, checks orientation parity vs source, audits SVG XML well-formedness & palette/font consistency across the series, checks reusable config completeness, and validates `/app/output/result.json` against `output_contract`. |
| `references/series-unification-rules.md` | Anchor-First series unification protocol, SVG `<defs>` icon reuse, adding/replacing new figures, and consistency QA checklist. |
| `examples/self_test.py` | Self-contained 3-figure series test (including 1 newly added figure) with SVG+PNG deliverables, style registry validation, and orientation/palette mismatch failure detection. |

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
(Adjust `--style-out` / `--mapping-out` if `output_contract` specifies custom filenames, and inspect `style_config.json` to ensure every palette color, font, and asset-to-stage mapping is exact.)

### Step 3 — Anchor-First Figure Generation (Image Model &/or Editable SVG+PNG)
1. Produce the **Anchor Figure** first using the runtime image model in `environment/resources.yaml` (or clean modular `<defs>` SVG + PNG preview render if SVG+PNG vector output is requested by `case.json`/`task.md`). Verify its palette, fonts, icons, node counts, and scientific accuracy.
2. Lock the confirmed anchor figure alongside `style_config.json`, `asset_mapping.json`, and per-figure asset files when generating all remaining existing figures and **newly added / replaced figures**.
3. Save every figure in `/app/output/` with the exact filenames required by `output_contract`.

### Step 4 — Visual & Structural Consistency Audit Across Series
Visually inspect all figures side-by-side (equal palette hue saturation, consistent icon geometry, unified font family/size, preserved orientation & node counts, zero leftover old styles). Re-generate any outlier figure referencing the anchor figure directly.

### Step 5 — Finalize `result.json` & Run Automated Series Audit
Write `/app/output/result.json` containing `case_id`, all `output_contract` fields, per-figure `series_manifest`, paths to reusable `style_config.json` & `asset_mapping.json`, `evidence`, `status`, and `uncertainties`. Then run:
```bash
python3 "$SKILL_DIR/scripts/audit_series.py" \
  --brief /app/work/series_brief.json \
  --style /app/output/style_config.json \
  --mapping /app/output/asset_mapping.json \
  --output-dir /app/output \
  --report-out /app/work/series_audit.json
```
Confirm `"passed": true` and `"error_count": 0`.
