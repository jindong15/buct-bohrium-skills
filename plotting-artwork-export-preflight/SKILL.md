---
name: plotting-artwork-export-preflight
description: Normative scientific artwork exporter and real-file preflight inspector for challenge-aa714625 (S06, v2). Directly provides root-level export_artwork.py <requirements.json> <plot_script.py> <output_dir> supporting TIFF (RGB/CMYK/Grayscale, LZW or raw, exact DPI), PDF and EPS (Type 42 embed OR pure vector outline text-to-path, double-layer min_line_width_pt enforcement, white-background alpha flattening, exact width_mm ± 0.5 mm and <= max_height_mm with zero edge clipping), and emits real-file-measured preflight.json (file/checks/all_pass) plus result.json.
---

# Scientific Artwork Exporter & Preflight Checker (`challenge-aa714625` — v2)

Exports publication-ready `TIFF`, `PDF`, or `EPS` figures from a case's `make_figure()` script according to the 12-field `<requirements.json>` specification, then **directly reads the generated file on disk** to build an honest `preflight.json` (`file`, `checks`, `all_pass`).

## Evaluation Entrypoint Contract

The canonical executable script sits at the package root: `export_artwork.py` (mirrored by a thin wrapper at `scripts/export_artwork.py`).
```bash
python -X utf8 export_artwork.py <requirements.json> <plot_script.py> <output_dir>
```
Uses only preinstalled `matplotlib`, `numpy`, `Pillow`, `pymupdf` (`fitz`), and `pypdf` — zero external binaries (no Ghostscript/Inkscape) and zero network access.

## Core Rules (Non-Negotiable)

1. **All 12 `<requirements.json>` Fields**: Honor `journal`, `file_name`, `format` (`TIFF`/`PDF`/`EPS`), `width_mm` (`±0.5 mm`), `max_height_mm`, `dpi`, `color_mode` (`RGB`/`CMYK`/`Grayscale`), `compression` (`LZW` or `null`), `transparency_allowed`, `fonts` (`embed` or `outline`), `min_line_width_pt`, and `max_file_size_mb` (`1 MB = 1024 × 1024` bytes).
2. **Exact Physical Dimensions & Zero Clipping**: Set exact `(target_w_in, target_h_in)` canvas preserving aspect ratio (`<= max_height_mm`), iteratively measure `fig.get_tightbbox(renderer)`, run `tight_layout` / pull axes inward if legends or rotated tick labels overflow, and save WITHOUT `bbox_inches="tight"` so physical width stays within `±0.5 mm`.
3. **White-Background Transparency Flattening (`transparency_allowed: false`)**: Walk every artist (`fig.patch`, `ax.patch`, `Line2D`, `Patch`, `Legend` frame, `Text` bbox, `Collection`, `ScalarMappable` colormaps, `AxesImage` RGBA arrays) and composite semi-transparent colors onto white (`c_out = a * c + (1 - a) * 1.0`) while preserving `alpha == 0` / `'none'` unfilled areas.
4. **Vector Font Modes & Double-Layer Line Width Floor (`PDF` / `EPS`)**:
   - `fonts: "embed"`: set `pdf.fonttype = 42` / `ps.fonttype = 42` (non-Type3, extractable text).
   - `fonts: "outline"`: convert all `RendererPdf.draw_text` / `RendererPS.draw_text` calls via `_draw_text_as_path` (`lw = 0`) so 0 fonts and 0 extractable text remain.
   - `min_line_width_pt`: bump nonzero linewidths on artists AND clamp nonzero stroked `gc.get_linewidth()` inside renderer hooks (`draw_path`, `draw_markers`, `draw_path_collection`) without altering fill-only paths (`lw == 0`).
5. **Honest Real-File `preflight.json`**: Top-level keys are `file`, `checks`, and `all_pass`. Measure actual output bytes/tags/drawings/fonts/ExtGState/`SMask`/effective image DPI from disk (`format`, `width_mm`, `height_mm`, `file_size_mb` always; `dpi`, `color_mode`, optional `compression` for TIFF; `fonts`, `min_line_width_pt`, optional `dpi` for PDF/EPS with embedded images; `transparency` when `transparency_allowed: false`). Never fake `pass: true` or upsample low-res images claiming recovered native detail.

## Bundled Files

| File | Purpose |
|---|---|
| `export_artwork.py` | Root canonical CLI script matching `python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`. |
| `scripts/export_artwork.py` | Thin wrapper delegating directly to root `export_artwork.py`. |
| `examples/self_test.py` | Offline `tempfile` suite (PIL fallback + full 11-scenario `matplotlib`/`pymupdf`/`pypdf` stress suite). |

## Execution Workflow

### Step 1 — Run Root `export_artwork.py`
```bash
python -X utf8 /skills/weekly-skill/export_artwork.py \
  /input/<requirements.json> \
  /input/<plot_script.py> \
  /app/output
```

### Step 2 — Verify Outputs
Confirm `/app/output/<file_name>`, `/app/output/preflight.json` (`all_pass: true`), and `/app/output/result.json` exist and match measured disk properties. If any check returns `pass: false`, inspect the exact measured reason and resolve or report honestly in `result.json` `uncertainties`.
