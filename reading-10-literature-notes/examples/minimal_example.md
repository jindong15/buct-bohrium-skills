# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/index_paper_structure.py" --input-dir /input --out-dir /app/work/notes
# Author /app/work/notes/notes_bundle.json & /app/output/result.json
python3 "$SKILL_DIR/scripts/verify_notes_grounding.py" \
  --index /app/work/notes/paper_index.json \
  --notes /app/work/notes/notes_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --export-md /app/output/structured_notes.md \
  --out /app/work/notes/verification_report.json
```
