---
name: plotting-artwork-export-preflight
description: Normative scientific artwork exporter and real-file preflight inspector for matplotlib make_figure() scripts. Exports TIFF, PDF, or EPS matching exact physical dimensions, DPI, color mode (RGB/CMYK/L), compression, font embedding (Type 42), minimum line width, and tight margins, then measures the actual generated file on disk to produce preflight.json (required/measured/pass/all_pass) and result.json.
---

# Scientific Artwork Exporter & Preflight Checker (`challenge-aa714625`)

Exports publication-ready `TIFF`, `PDF`, or `EPS` figures from a case's `make_figure()` script according to a technical specification JSON, then **inspects the real output file on disk** to build an honest `preflight.json` (`required`, `measured`, `pass`, `all_pass`).

---

## Core Rules (Non-Negotiable)

1. **Follow `<requirements.json>` Exact Targets**: Honor `file_name`, `format` (`TIFF`/`PDF`/`EPS`), physical size (`mm`/`cm`/`inch`), `dpi`, `color_mode` (`RGB`/`CMYK`/`L`), `compression` (`lzw`/`deflate`/`packbits`/`none`), `font_family`, `pdf_fonttype` (`42`), `min_linewidth_pt`, `transparent`, and `max_size_mb`.
2. **Prevent Clipping & Font Loss**: Set `pdf.fonttype = 42` and `ps.fonttype = 42` before calling `make_figure()`, enforce minimum line widths on lines/spines, and use safe tight margins (`bbox_inches="tight"`, `pad_inches=0.05`) so axis labels and symbols are never clipped.
3. **Honest Real-File Preflight (`preflight.json`)**: Measure every metric (`format`, `physical_size_mm`, `dpi`, `color_mode`, `compression`, `file_size_bytes`, `readable`, `vector_fonts`) directly from the generated file on disk. NEVER fake `pass: true` or claim external software compatibility not actually tested; NEVER fake native high-res detail by rewriting headers or upsampling embedded rasters.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/export_artwork.py` | CLI `export_artwork.py <要求.json> <作图脚本.py> <输出目录>` executing `make_figure()`, exporting target `TIFF`/`PDF`/`EPS`, measuring actual file properties on disk, and writing `preflight.json` + `result.json`. |
| `examples/self_test.py` | Zero-external-data self-test verifying real TIFF export (`300 dpi`, `LZW`, `RGB`, `85x60 mm`), real tag measurement, and honest `all_pass=false` on size-limit failure. |

---

## 2-Step Execution Workflow

### Step 1 — Run `export_artwork.py` on Case Inputs (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/export_artwork.py" \
  /input/<requirements.json> \
  /input/<plot_script.py> \
  /app/output
```
### Step 2 — Inspect `/app/output/preflight.json` & `/app/output/result.json`
Verify `all_pass: true` in `/app/output/preflight.json` and confirm `<file_name>` and `result.json` exist in `/app/output`. If any check fails (`pass: false`), adjust export parameters (e.g., compression, margin padding, or DPI/mode conversion) and re-run until `all_pass: true` (or report the exact unresolvable constraint honestly in `result.json` `uncertainties`).
