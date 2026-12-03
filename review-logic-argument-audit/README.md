# Logic & Argumentation Audit Skill (`review-logic-argument-audit`)

Sentence-anchored logical coherence and claim-evidence auditing Skill for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`challenge-16d4414d`, *论文逻辑与论证审查*).

## Highlights
- **Sentence-Level Claim-Evidence Mapper (`scripts/build_claim_evidence_map.py`)**: Indexes all manuscript sections without silent truncation (`Pxx-Syy`), extracts Intro research commitments, causal vs. correlational cues, directional metrics, citation hooks, and **protection flags** for control arms, explicit assumptions, and cited third-party opinions.
- **Anti-Boilerplate & Anti-False-Positive Verifier (`scripts/verify_logic_audit.py`)**: Enforces sentence-level localization, exact quote grounding, non-uniform severity calibration, full-section coverage accounting, and rejects vague filler advice (*"建议加强逻辑"*).

## Usage & Verification
Requires only Python 3.8+ standard library (`pymupdf` auto-used for PDFs when present).

```bash
python3 scripts/build_claim_evidence_map.py --input-dir /input --out-dir /app/work/logic
python3 scripts/verify_logic_audit.py \
  --map /app/work/logic/claim_evidence_map.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/logic/validation_report.json
```

Run offline self-test:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py
```

## Boundaries
Focuses strictly on claim-evidence alignment, reasoning chains, and cross-section consistency. Does not perform language polishing, reference style formatting, plagiarism detection, or journal selection.
