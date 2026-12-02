# Minimal Illustrative Example (Writing 10)

> Note: Illustrative synthetic example only (not formal test case data).

```bash
python3 scripts/results_discussion_toolkit.py --mode inspect --input-dir /input --out-dir /app/work/rd
python3 scripts/results_discussion_toolkit.py --mode verify \
  --ledger /app/work/rd/data_ledger.json \
  --bundle /app/work/rd/rd_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json
```
