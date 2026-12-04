# Fidelity-Preserving AI Passage Rewriter (`writing-ai-fidelity-rewriter`)

Surgical drop-in rewriting Skill with deterministic research-state & provenance locking for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`ai-e194e609`).

## Usage & Verification
Pure Python 3.8+ standard library (zero external dependencies, text-only repository):
```bash
python3 scripts/extract_rewrite_targets.py --input-dir /input --out-dir /app/work/rewrite
python3 scripts/verify_fidelity_rewrites.py \
  --index /app/work/rewrite/targets_index.json \
  --result /app/output/result.json
```
Self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
