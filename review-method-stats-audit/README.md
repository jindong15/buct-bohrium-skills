# Methodology & Statistical Audit Skill (`review-method-stats-audit`)

Source-bound methodological and statistical review Skill for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`challenge-9e7302fd`, *研究方法与统计审查*).

## Highlights
- **Full-Document Anchored Inventory (`scripts/extract_method_stats.py`)**: Parses JSON/DOCX/MD/TXT/PDF manuscripts into stable paragraph, sentence, and table IDs, extracts sample sizes, tests, p-values, confidence intervals, and design keywords, performs automatic subgroup-to-total N arithmetic cross-checks, and emits `audit_digest.md` (`<= 3 KB`).
- **4-Way Defect Typing & Severity Calibration**: Strictly distinguishes `factual_error`, `insufficient_evidence` (not reported), `normative_issue`, and `advisory_suggestion`, preventing false-positive "wrong method" verdicts when an author simply omitted reporting details.
- **Deterministic Verifier (`scripts/verify_audit_report.py`)**: Checks verbatim quote existence against the parsed source, exact paragraph/sentence/table anchors, actionable fix specificity, calibrated severity variance, and full Harbor `output_contract` compliance.

## Usage & Verification
Requires only Python 3.8+ standard library (`pymupdf` auto-used if PDFs are present).

```bash
python3 scripts/extract_method_stats.py --input-dir /input --out-dir /app/work/audit
python3 scripts/verify_audit_report.py \
  --doc /app/work/audit/anchored_document.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/audit/validation_report.json
```

Run offline self-test:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py
```

## Boundaries
Does not perform literature search, language polishing, full translation, or editorial accept/reject decisions. Missing/unreadable figures or tables are logged explicitly in `uncertainty` / `needs_human_review`.
