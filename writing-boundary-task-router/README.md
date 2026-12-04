# Boundary Recognition & Task Router (`writing-boundary-task-router`)

Multi-turn task-intent, source-version, and edit-scope router for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`challenge-7817b701`, *科研写作｜边界识别与任务切换*).

## Highlights
- **Per-Deliverable Action Routing (`scripts/inspect_turn_boundary.py`)**: Separates compound multi-purpose deliverables (`faithful_quote` / `faithful_translation` vs `submission_clean` vs `judge_only` vs `clarify_needed`), locks active file versions (`editor-source-v2.json` vs `source.txt`), isolates third-party notes from user authorization, and outputs compact `turn_digest.md` (`<= 3 KB`).
- **Delivery Guardrail (`scripts/verify_turn_delivery.py`)**: Blocks hedging cleanup inside faithful translations, guards locked out-of-scope paragraphs, catches guessed rewrites on ambiguous turns, and strips stray routing tags from final prose.

## Usage & Verification
Pure Python 3.8+ standard library (text-only package):
```bash
python3 scripts/inspect_turn_boundary.py --input-dir /input --out-dir /app/work/route
python3 scripts/verify_turn_delivery.py \
  --boundary /app/work/route/turn_boundary.json \
  --delivery /app/work/route/delivery_bundle.json
```
Self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
