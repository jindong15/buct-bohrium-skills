# Minimal Illustrative Example (Writing 02 — v2)

> Note: Illustrative synthetic example only (not formal test case data).

## 1. Inspect Source Manuscript
```bash
python3 scripts/polish_guard_and_diff.py \
  --mode inspect \
  --input-dir /input \
  --out /app/work/polish/source_audit.json
```
Inspect `/app/work/polish/inspect_digest.md` for protected numbers/citations/math, Chinglish/hype flags, and US/UK or hyphenation drift.

## 2. Polish Once & Auto-Generate Sentence Diffs + Semantic Audit
```bash
python3 scripts/polish_guard_and_diff.py \
  --mode auto-diff \
  --source-audit /app/work/polish/source_audit.json \
  --polished /app/output/polished_manuscript.md \
  --out-changelog /app/work/polish/auto_changelog.json \
  --out /app/work/polish/diff_report.json
```

## 3. Final Contract Verification
```bash
python3 scripts/polish_guard_and_diff.py \
  --mode verify \
  --source-audit /app/work/polish/source_audit.json \
  --polished /app/output/polished_manuscript.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/polish/verify_report.json
```
