---
name: scientific-chart-and-table-parser
description: Scientific figure, curve, spectrum, bar/box-plot, microscopy scale-bar, and accompanying table parser. Features 1-command multi-modal input discovery (images + CSV/JSON/Markdown/PDF tables), coordinate-grid visual overlay rendering & Tesseract axis/legend OCR, deterministic linear/log-axis pixel-to-data calibration (--mode calibrate), honest missing-pixel caption gap logging, and Harbor output_contract verification.
---

# Scientific Chart & Table Parser Skill (Reading 02)

Solves the four core figure-parsing failures (**读得准 · 提得全 · 讲得清 · 交得出**) for curves, spectra, statistical bar/box plots, microscopy images with scale bars, multi-panel figures, and all accompanying source tables.

---

## Core Operating Rules (Non-Negotiable)

1. **Inspect Actual Input Files First**: Read `/input/task.md` and `/input/case.json`, then run `chart_and_table_analyzer.py --mode inspect`. Focus on EVERY provided source image AND ALL provided tables in `/input/` (never invent or guess figures whose pixels were not supplied — log them as `unreported_missing_pixels` in `uncertainty`).
2. **Coordinate-Grid + Axis-Type Verification (读得准)**: Check whether axes are `linear`, `log10`, or `dual-y`, and verify exact unit prefixes (`mV` vs `V`, `nm` vs `μm`, `%`). Always compute numeric values from pixel-to-data calibration (`--mode calibrate`) rather than eyeballing numbers roughly.
3. **Complete Element Coverage (提得全)**: Extract all legends/series, peak positions & intensities (spectra), error bar semantics (`SD` / `SEM` / `95% CI` or `"unspecified"`), significance markers (`*`/`**`/`p`), scale bars (`px -> μm/nm`), and subplot labels (`A`, `B`, `C`).
4. **Separate Evidence Tiers (讲得清)**: Label every finding as `"directly_readable"` | `"calibrated_estimate"` (with tolerance) | `"unreadable_or_unreported"`. Never fabricate occluded points or unlabeled units.
5. **Compact Context Discipline**: Read `/app/work/charts/inspect_digest.md` first before opening full JSON/CSV dumps.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/chart_and_table_analyzer.py` | `--mode inspect` (discovers images & all tables in CSV/TSV/JSON/MD/PDF, extracts PNG/JPEG dimensions & optional Tesseract OCR cues, draws numbered pixel coordinate grid overlay `grid_*.png`, writes compact `inspect_digest.md`); `--mode calibrate` (linear/log10 pixel-to-value & scale-bar converter + uncertainty estimate); `--mode verify` (completeness, missing-pixel honesty, and Harbor `output_contract` check). | Stdlib + optional `PIL`/`tesseract`/`pymupdf` |
| `references/chart_reading_protocol.md` | Axis types (linear/log/dual-y), spectrum peak table, microscopy scale-bar protocol, error-bar & evidence-tier schema. | Reference |
| `examples/self_test.py` | Zero-dependency test creating synthetic chart PNG + CSV table, verifying grid overlay, linear & log10 calibration accuracy, missing-figure gap honesty, and contract gate. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Inspect All Images, Tables & Generate Pixel Grid Overlays (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/charts /app/output
python3 "$SKILL_DIR/scripts/chart_and_table_analyzer.py" \
  --mode inspect \
  --input-dir /input \
  --out-dir /app/work/charts \
  --export-tables /app/output/extracted_tables.json
```
Read `/app/work/charts/inspect_digest.md` for image paths, dimensions, annotated `grid_*.png` overlays, OCR text cues, all parsed tables, and `output_contract` keys.

### Step 2 — Visually Read Chart(s) & Calibrate Pixel Coordinates
1. Inspect the provided image (and `grid_*.png` coordinate overlay when present) visually to read exact axis bounds, scale/unit, legend mapping, tick pixel locations, and curve/bar/scale-bar pixel coordinates.
2. When digitizing curves, bars, or microscopy features, run `--mode calibrate` with the calibration spec JSON to convert pixel coordinates deterministically into physical values with uncertainty bounds:
```bash
python3 "$SKILL_DIR/scripts/chart_and_table_analyzer.py" \
  --mode calibrate \
  --spec /app/work/charts/calib_spec.json \
  --out /app/work/charts/calibrated_series.json
```

### Step 3 — Assemble `/app/output/result.json` & Verify Contract (1 call)
Write `/app/output/result.json` with `case_id`, ALL `output_contract` keys, `status`, `sources` (including image & table provenance), `uncertainty` (clearly listing any caption/figure missing pixels), and `change_records`, then validate:
```bash
python3 "$SKILL_DIR/scripts/chart_and_table_analyzer.py" \
  --mode verify \
  --inspect /app/work/charts/inspect_summary.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/charts/verify_report.json
```
Ensure `passed: true` and `error_count: 0`.
