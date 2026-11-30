# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/polish_guard_and_diff.py" --mode inspect --input-dir /input --out /app/work/polish/source_audit.json
# Polish manuscript -> /app/work/polish/polish_bundle.json & /app/output/result.json
python3 "$SKILL_DIR/scripts/polish_guard_and_diff.py" \
  --mode verify \
  --source-audit /app/work/polish/source_audit.json \
  --bundle /app/work/polish/polish_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/polish/verify_report.json
```
