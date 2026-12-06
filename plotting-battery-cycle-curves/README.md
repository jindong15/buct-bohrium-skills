# plotting-battery-cycle-curves (`challenge-c855eb23`)

Parses battery cycler CSV logs and JSON configuration, converts active-mass units to specific capacity (`mAh/g`), computes cycle retention and Coulombic efficiency per config, and renders a dual-panel vector `figure.svg` + `result.json`.

## Usage
```bash
python3 scripts/plot_cycles.py <data.csv> <requirements.json> <output_dir>
```
