# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/latex_toolkit.py" --mode inspect --input-dir /input --out /app/work/tex/inspect.json
python3 "$SKILL_DIR/scripts/latex_toolkit.py" --mode build --tex /app/work/tex/src/paper.tex --engine auto --preview-dir /app/output/previews --out /app/work/tex/build_report.json
python3 "$SKILL_DIR/scripts/latex_toolkit.py" --mode validate --tex /app/output/paper.tex --build-report /app/work/tex/build_report.json --result /app/output/result.json --case /input/case.json --out /app/work/tex/validation_report.json
```
