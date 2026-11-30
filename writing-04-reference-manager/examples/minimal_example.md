# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/ref_manager.py" --mode parse-dedup --input-dir /input --style gbt7714 --out-dir /app/work/refs
python3 "$SKILL_DIR/scripts/ref_manager.py" \
  --mode sync-and-verify \
  --library /app/work/refs/library_canonical.json \
  --manuscript /app/work/refs/draft_with_cites.md \
  --style gbt7714 \
  --out-manuscript /app/output/manuscript_synced.md \
  --out-bib /app/output/references_formatted.txt \
  --result /app/output/result.json \
  --case /input/case.json
```
