---
name: plotting-fluorescence-panel-scalebar
description: Multi-channel 16-bit grayscale TIFF fluorescence microscopy panel assembler. Reads OME-XML or JSON metadata (pixel size, bit depth, channel order), enforces identical per-channel intensity display ranges across all samples, generates pseudocolor + additive Merge panels with exact physical scale bars, and outputs figure.svg (bitmaps + editable text), figure.pdf, 300 dpi figure.png, figure_info.json, and result.json.
---

# Fluorescence Microscopy Panel & Scale-Bar Assembler (`challenge-b4718418`)

Reads multi-page 16-bit grayscale TIFF microscopy images and `figure.json`/OME-XML metadata, unifies per-channel intensity scaling across all samples, performs pseudocolor + Merge composition, draws physically calibrated scale bars, and exports `figure.svg`, `figure.pdf`, 300 dpi `figure.png`, `figure_info.json`, and `result.json`.

---

## Core Rules (Non-Negotiable)

1. **Channel Order & Metadata Fidelity**: Read `figure.json`, sidecar JSONs, and OME-XML (`PhysicalSizeX`, `PhysicalSizeXUnit`, channel names) accurately; convert `nm` -> `um` cleanly.
2. **Identical Per-Channel Display Range Across Samples**: Never auto-contrast each sample independently. Use the exact same `[vmin, vmax]` per channel across every sample.
3. **Preserve Full FOV & Aspect Ratio**: NEVER crop the field of view or non-uniformly stretch microscopy images; NEVER use generative AI to redraw or alter real microscopy structures.
4. **Exact Scale Bar**: Compute `scale_bar_px = scale_bar_um / pixel_size_um` directly from physical pixel size.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/make_figure.py` | CLI `make_figure.py <输入目录> <输出目录>` loading multi-page 16-bit TIFFs + metadata, unifying display ranges, compositing pseudocolor/Merge + scale bars, and writing `figure.svg`, `figure.pdf`, 300 dpi `figure.png`, `figure_info.json`, and `result.json`. |
| `examples/self_test.py` | Synthesizes two multi-page 16-bit TIFFs (`Sample_A`, `Sample_B`) with OME-XML `PhysicalSizeX="0.5"` in `tempfile`, runs `make_figure.py`, and verifies unified channel ranges, `scale_bar_px`, 300 dpi PNG, PDF, editable SVG, and `figure_info.json`. |

---

## 2-Step Execution Workflow

### Step 1 — Run `make_figure.py` on Case Directory (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/make_figure.py" \
  /input \
  /app/output
```
### Step 2 — Verify Outputs
Confirm `/app/output/figure.svg` (editable `<text>` + bitmap panels), `figure.pdf`, `figure.png` (300 dpi), `figure_info.json`, and `result.json` exist and match sample/channel/scale-bar metadata.
