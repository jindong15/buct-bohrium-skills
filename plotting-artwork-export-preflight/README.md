# plotting-artwork-export-preflight (`challenge-aa714625`)

Normative scientific artwork exporter and real-file preflight checker (`TIFF` / `PDF` / `EPS`) for `make_figure()` scripts.

## Usage
```bash
python3 scripts/export_artwork.py <requirements.json> <plot_script.py> <output_dir>
```
Produces `<output_dir>/<file_name>`, `<output_dir>/preflight.json`, and updates `<output_dir>/result.json`.
