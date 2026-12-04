# Discussion Draft Guard (`writing-discussion-draft-guard`)

Pre-drafting boundary & evidence-grounding Skill for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`challenge-b54a152b`, *科研写作｜讨论起草中的冗余防御性表达预防*).

## Features
- **Outline Source Triage (`scripts/parse_draft_brief.py`)**: Automatically separates outline bullets into `ESTABLISHED_FACT`, `UNVERIFIED_QUESTION`, and `FUTURE_RECOMMENDATION`, anchors design constraints/negative results/metrics from study records, and emits compact `draft_digest.md` (`<= 3 KB`).
- **Deterministic Post-Draft Guardrail (`scripts/verify_discussion_draft.py`)**: Detects unverified outline questions promoted into stated defects, lost negative results/design constraints, ungrounded defensive boilerplate, unwanted rubric/source tables appended to discussion prose, word-count drift, and Harbor contract gaps.

## Usage & Verification
Pure Python 3.8+ standard library (zero external dependencies, text-only package):
```bash
python3 scripts/parse_draft_brief.py --input-dir /input --out-dir /app/work/draft
python3 scripts/verify_discussion_draft.py \
  --analysis /app/work/draft/brief_analysis.json \
  --draft /app/work/draft/draft_output.md \
  --result /app/output/result.json \
  --out /app/work/draft/verification_report.json
```
Self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
