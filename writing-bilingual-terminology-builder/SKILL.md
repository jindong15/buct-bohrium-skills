---
name: writing-bilingual-terminology-builder
description: Offline-first scientific Chinese-English bilingual terminology library builder, auditor, and maintainer. Handles C01 existing-library auditing, C02 new-table construction from source cards/papers, and C03 change-request maintenance with stable ID preservation. Enforces evidence traceability, deduplicated source and same-paper entry counting, explicit pending status codes (missing/unread/access_failed/concept_mismatch), and the 7-file JSON+Markdown output contract.
---

# Bilingual Scientific Terminology Builder (`challenge-4ca18f1d`)

Constructs, audits, and maintains **verifiable Chinese-English scientific terminology tables** with 100% verbatim local source provenance—never fabricating entries to hit target counts and never double-counting sources.

---

## Core Operating Rules (Non-Negotiable)

1. **Detect Mode & Deduplicate Sources Strictly**:
   - Inspect `/input/input.json`, `existing-library.json`, `brief.json`, `change-requests.json`, `sources.json`, `source-cards/`, and `/input/common/output-requirements.md`.
   - `source-cards/` and `sources.json` represent the same publications, and one paper may appear under multiple entries (same DOI/title)—**merge same-paper entries and deduplicate cleanly**; never double-count.
2. **Keyword Occurrence != Definition (Evidence Over Quota)**:
   - Every accepted term in `terms.json` MUST carry: stable `id`, `zh`, `en`, `subfield`, concise `definition`, `usage_boundary`, `aliases`, `evidence_ids[]`, and `status: "collected"` (kept separate from external peer-review status).
   - A term merely mentioned as a keyword without definitional/boundary evidence goes to `pending.json` with an exact `status_reason` (`missing` | `unread` | `access_failed` | `concept_mismatch`)—**NEVER** invent citations or pad `terms.json` to hit a target count.
3. **Preserve Original IDs & Log Changes (C03 Maintenance)**: Keep existing term IDs stable across updates (including moved-to-pending items), merge duplicate word forms with justification, and record every update, merge target, and `before`/`after` value inside `changes.json`.
4. **Read-Scope & Offline Honesty**: Record exact `read_scope` (e.g., `source_card_excerpt`; explain the impact when full text is unavailable offline) in `evidence.json` and `run-log.json`. NEVER claim web search ran offline.
5. **Follow `/input/common/output-requirements.md` Strictly**: Deliver all 7 required outputs (`terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, `summary.md` plus `/app/output/result.json` if declared) matching the case's exact field names.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/ingest_terminology_case.py` | Auto-detects mode (`C01_AUDIT_EXISTING` / `C02_BUILD_NEW` / `C03_MAINTAIN_UPDATE`), merges `sources.json` vs `source-cards/`, detects same-paper multi-entry duplicates (`duplicate_paper_groups`), and emits compact `term_digest.md` (`<= 3 KB`). |
| `scripts/verify_terminology_outputs.py` | Deterministically validates all 7 outputs (`terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, `summary.md`) for schema, normalized verbatim quote grounding, deduplicated sources, pending status codes, and C03 stable ID / merge / pending tracking. |
| `examples/sample_library/` | Clean offline demonstration terminology table (`sample_terms.json`, `sample_evidence.json`, `sample_pending.json`). |
| `references/terminology_contract_and_statuses.md` | Exact 7-file schemas, 4 pending reason codes, and same-paper deduplication rules. |
| `examples/self_test.py` | Tests C03 maintenance, same-paper DOI/title duplicate detection, moving unverified terms to `pending.json`, plus negative quote-fabrication gates. |

---

## Fast 3-Step Workflow

### Step 1 — Ingest, Deduplicate & Detect Same-Paper Entries (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/term /app/output
python3 "$SKILL_DIR/scripts/ingest_terminology_case.py" \
  --input-dir /input \
  --out-dir /app/work/term
```
Read `/app/work/term/term_digest.md` (`<= 3 KB`) and `references/terminology_contract_and_statuses.md` first, checking `mode`, `duplicate_paper_groups`, deduplicated source list, and local source-card excerpts.

### Step 2 — Generate All 7 Deliverable Files Under `/app/output/`
Write `/app/output/terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, and `summary.md` (plus `/app/output/result.json` if declared in `/input`). Ground every `evidence.json` item verbatim in local materials with exact `locator` and honest `read_scope`.

### Step 3 — Deterministic 7-File Contract & Provenance Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_terminology_outputs.py" \
  --parsed /app/work/term/case_parsed.json \
  --out-dir /app/output \
  --report /app/work/term/validation_report.json
```
Fix all `errors` until `passed: true` and `error_count: 0`, and check any `warnings`.
