# plotting-curve-digitizer-svg (v2)

Harbor Skill for **S05｜曲线图片的数据恢复与可编辑重绘** (`challenge-c429b75d`).

## CLI Usage
```bash
python3 digitize.py <image_path> <meta.json> <output_dir>
```

## Structure
- `digitize.py` & `scripts/digitize.py` — Multi-schema calibration (`linear`, `log10`, `box_height_ratio`), curve-crossing & thin-bar extractor, pure-vector `figure.svg` redrawer, and `result.json` writer.
- `scripts/inspect_case.py` — Harbor `/input` case & metadata inspector.
- `scripts/validate_output.py` — Validates `data.csv`, pure-vector `figure.svg` (zero `<image>`), and `result.json`.
- `references/digitization-calibration-rules.md` — Calibration formulas and series separation rules.
- `examples/self_test.py` — 3-chart verification suite (open-spine linear curves, `log10` curve, and `box_height_ratio` vertical bars).
