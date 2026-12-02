# Minimal Illustrative Example (Writing 05)

> Note: Illustrative synthetic example only (not formal test case data).

```bash
python3 scripts/evidence_writing_toolkit.py --mode inspect --input-dir /input --out-dir /app/work/evidence
python3 scripts/evidence_writing_toolkit.py --mode verify \
  --index /app/work/evidence/corpus_index.json \
  --bundle /app/work/evidence/evidence_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json
```
