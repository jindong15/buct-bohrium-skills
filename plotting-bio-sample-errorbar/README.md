# plotting-bio-sample-errorbar (`challenge-c4f793cd`)

Aggregates biological technical replicates, enforces paired-subject completeness, computes linear/log10 summary stats & error bars, and outputs `figure.svg`, 600 dpi `figure.png`, `caption.txt`, and `result.json`.

## Usage
```bash
python3 scripts/make_plot.py <raw.csv> <design.json> <output_dir>
```
