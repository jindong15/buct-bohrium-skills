---
name: writing-bilingual-terminology-builder
description: Offline-first scientific Chinese-English bilingual terminology library builder, auditor, and maintainer. Handles C01 existing-library auditing, C02 new-table construction from source cards/papers, and C03 change-request maintenance with stable ID preservation. Enforces evidence traceability, deduplicated source counting, explicit pending status codes (missing/unread/access_failed/concept_mismatch), and the 7-file JSON+Markdown output contract.
---

# Bilingual Scientific Terminology Builder (`challenge-4ca18f1d`)

Constructs, audits, and maintains **verifiable Chinese-English scientific terminology tables** with 100% verbatim source-card provenance—never fabricating entries to hit target counts and never double-counting sources.

---

## Core Operating Rules (Non-Negotiable)

1. **Detect Mode & Read Actual Sources First**: Inspect `/input/input.json`, `existing-library.json`, `brief.json`, `change-requests.json`, `sources.json`, and `source-cards/`. Note that source cards and `sources.json` represent the same underlying publications—**deduplicate cleanly by source ID/DOI**; never double-count.
2. **Evidence Over Quota**: Every accepted term in `terms.json` MUST carry: stable `id`, `zh`, `en`, `subfield`, concise `definition`, `usage_boundary`, `aliases`, `evidence_ids[]`, and `status: "collected"`. If source evidence is absent or disputed, move it to `pending.json` with an honest reason code (`missing` | `unread` | `access_failed` | `concept_mismatch`)—NEVER invent citations to fill a target count.
3. **Preserve Original IDs & Log Changes (C03 Maintenance)**: Keep existing term IDs stable, never silently delete terms, and log every update, merge target, and `before`/`after` value inside `changes.json`.
4. **Offline Scope Honesty**: Never claim web search was completed during offline evaluation.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/ingest_terminology_case.py` | Auto-detects mode (`C01_AUDIT_EXISTING` / `C02_BUILD_NEW` / `C03_MAINTAIN_UPDATE`), deduplicates `sources.json` vs `source-cards/`, indexes verbatim evidence snippets, and emits compact `term_digest.md` (`<= 3 KB`). |
| `scripts/verify_terminology_outputs.py` | Deterministically validates all 7 required outputs (`terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, `summary.md` plus `result.json` if present) for schema, verbatim quote grounding, deduplicated sources, pending status codes, and C03 change logs. |
| `examples/sample_library/` | Clean offline demonstration terminology table (`sample_terms.json`, `sample_evidence.json`, `sample_pending.json`). |
| `references/terminology_contract_and_statuses.md` | Exact 7-file schemas, reason codes, and merge rules. |
| `examples/self_test.py` | Tests C01 audit, C02 build, C03 maintenance ID stability, plus negative gates. |

---

## Fast 3-Step Workflow

### Step 1 — Ingest & Deduplicate Sources (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/term /app/output
python3 "$SKILL_DIR/scripts/ingest_terminology_case.py" \
  --input-dir /input \
  --out-dir /app/work/term
```
Read `/app/work/term/term_digest.md` (`<= 3 KB`) first, verifying mode, deduplicated source list, existing table/brief/change-requests, and local source-card excerpts.

### Step 2 — Generate All 7 Deliverable Files Under `/app/output/`
Write `/app/output/terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, and `summary.md` (plus `/app/output/result.json` with `case_id` if declared). Ground every `evidence.json` item verbatim in `source-cards/` with exact locator and actual read scope.

### Step 3 — Deterministic 7-File Contract & Provenance Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_terminology_outputs.py" \
  --parsed /app/work/term/case_parsed.json \
  --out-dir /app/output \
  --report /app/work/term/validation_report.json
```
Fix all reported errors until `passed: true` and `error_count: 0`.
