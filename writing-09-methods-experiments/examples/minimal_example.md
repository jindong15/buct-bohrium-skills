# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/methods_fact_auditor.py" --mode extract --input-dir /input --out /app/work/methods/fact_ledger.json
# Draft Methods & Experiments -> /app/work/methods/methods_bundle.json & /app/output/result.json
python3 "$SKILL_DIR/scripts/methods_fact_auditor.py" \
  --mode verify \
  --ledger /app/work/methods/fact_ledger.json \
  --bundle /app/work/methods/methods_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/methods/audit_report.json
```
