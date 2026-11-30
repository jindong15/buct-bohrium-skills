# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/intro_evidence_auditor.py" --mode index --input-dir /input --out /app/work/intro/evidence_bank.json
# Draft Introduction & Related Work -> /app/work/intro/draft_bundle.json & /app/output/result.json
python3 "$SKILL_DIR/scripts/intro_evidence_auditor.py" \
  --mode verify \
  --evidence-bank /app/work/intro/evidence_bank.json \
  --bundle /app/work/intro/draft_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/intro/audit_report.json
```
