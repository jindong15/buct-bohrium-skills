# Minimal Illustrative Example (Reading 02)

> Note: Illustrative synthetic example only (not formal test case data).

```bash
python3 scripts/chart_and_table_analyzer.py --mode inspect --input-dir /input --out-dir /app/work/charts --export-tables /app/output/extracted_tables.json
python3 scripts/chart_and_table_analyzer.py --mode calibrate --spec /app/work/charts/calib_spec.json --out /app/work/charts/calibrated_series.json
python3 scripts/chart_and_table_analyzer.py --mode verify --inspect /app/work/charts/inspect_summary.json --result /app/output/result.json --case /input/case.json
```
