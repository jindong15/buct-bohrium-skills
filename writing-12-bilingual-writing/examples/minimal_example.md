# Minimal Illustrative Example (Writing 12)

> Note: Illustrative synthetic example only (not formal test case data).

```bash
python3 scripts/bilingual_toolkit.py --mode inspect --input-dir /input --out-dir /app/work/bilingual
python3 scripts/bilingual_toolkit.py --mode verify \
  --segments /app/work/bilingual/segments.json \
  --translation /app/work/bilingual/bilingual_aligned.json \
  --glossary /app/work/bilingual/glossary_locked.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --export-md /app/output/bilingual_manuscript.md
```
