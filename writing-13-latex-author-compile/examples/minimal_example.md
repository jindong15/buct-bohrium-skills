# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/latex_build_and_audit.py" --mode probe --project-dir /input --out /app/work/tex/env_probe.json
python3 "$SKILL_DIR/scripts/latex_build_and_audit.py" --mode lint --tex /app/work/tex/src/main.tex --out /app/work/tex/lint.json
python3 "$SKILL_DIR/scripts/latex_build_and_audit.py" --mode build --tex /app/work/tex/src/main.tex --engine auto --preview-dir /app/output/previews --out /app/work/tex/build.json
python3 "$SKILL_DIR/scripts/latex_build_and_audit.py" --mode validate --tex /app/output/main.tex --result /app/output/result.json --case /input/case.json --out /app/work/tex/val.json
```
