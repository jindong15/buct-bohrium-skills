# Contextual AI-Feature Editing Judge (`writing-ai-context-judge`)

Word `.docx` candidate extraction and strict binary contextual judgment Skill for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`ai-53cb5f80`).

## Usage & Verification
Zero third-party dependencies (pure Python 3.8+ stdlib; text-only repository):
```bash
python3 scripts/extract_docx_candidates.py --input-dir /input --out-dir /app/work/judge
python3 scripts/verify_context_judgments.py \
  --index /app/work/judge/candidates_index.json \
  --result /app/output/result.json
```
Self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
