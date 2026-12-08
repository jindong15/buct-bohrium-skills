# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode inspect --input-dir /input \
  --digest-out /app/work/tex/agent_digest.md \
  --out /app/work/tex/inspect.json

python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode build --tex /app/work/tex/src/paper.tex \
  --engine auto --preview-dir /app/output/previews \
  --out /app/work/tex/build_report.json

python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode diff --orig-dir /input --new-dir /app/output \
  --out /app/work/tex/diff_report.json

python3 "$SKILL_DIR/scripts/latex_toolkit.py" \
  --mode validate --tex /app/output/paper.tex \
  --build-report /app/work/tex/build_report.json \
  --result /app/output/result.json --case /input/case.json \
  --out /app/work/tex/validation_report.json
```

### Example `/app/output/result.json` (`[ILLUSTRATIVE EXAMPLE]`)
```json
{
  "case_id": "example-w13-01",
  "status": "success",
  "main_tex": "paper.tex",
  "build_environment": {
    "engine": "pdflatex",
    "engine_version": "pdfTeX 3.141592653-2.6-1.40.25 (TeX Live 2023)",
    "passes": 3,
    "reproduce_commands": [
      "pdflatex -interaction=nonstopmode -file-line-error paper.tex",
      "bibtex paper",
      "pdflatex -interaction=nonstopmode -file-line-error paper.tex",
      "pdflatex -interaction=nonstopmode -file-line-error paper.tex"
    ],
    "loaded_packages_and_classes": [
      "Document Class: article 2022/07/02 v1.4n Standard LaTeX document class",
      "Package: amsmath 2022/04/08 v2.17n AMS math features"
    ]
  },
  "sources": [{"file": "paper.tex", "role": "repaired_entry_source"}],
  "change_records": [
    {
      "file": "paper.tex",
      "status": "modified",
      "added_lines": 2,
      "removed_lines": 1,
      "hunks": [{"range": "paper.tex:L12-L14", "preview": "-\\usepackage{hyperref}\n+\\usepackage{amsmath}\n+\\usepackage{hyperref}"}]
    }
  ],
  "uncertainty": []
}
```
