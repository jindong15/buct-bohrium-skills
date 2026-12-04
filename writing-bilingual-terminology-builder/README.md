# Bilingual Scientific Terminology Builder (`writing-bilingual-terminology-builder`)

Offline-first Chinese-English scientific terminology library builder, auditor, and maintainer for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`challenge-4ca18f1d`).

## Modes & Output Contract
Supports `C01_AUDIT_EXISTING`, `C02_BUILD_NEW`, and `C03_MAINTAIN_UPDATE`, generating and validating the complete 7-file output bundle (`terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, `summary.md`).

## Usage & Verification
Pure Python 3.8+ standard library (text-only package; zero binary files):
```bash
python3 scripts/ingest_terminology_case.py --input-dir /input --out-dir /app/work/term
python3 scripts/verify_terminology_outputs.py \
  --parsed /app/work/term/case_parsed.json \
  --out-dir /app/output
```
Self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
