# Terminology Contract & Pending Status Codes (`challenge-4ca18f1d`)

## 1. Required 7-File Bundle Under `/app/output/`
1. `terms.json`: Accepted entries with `id`, `zh`, `en`, `subfield`, `definition`, `usage_boundary`, `aliases`, `evidence_ids`, `status` (`"collected"` — kept distinct from external review status). Keyword occurrence alone NEVER justifies inclusion without definitional support.
2. `pending.json`: Disputed or under-evidenced terms with exact `status_reason`:
   - `"missing"`: source file/abstract not supplied in input
   - `"unread"`: source exists locally but text layer unavailable/uninspected
   - `"access_failed"`: external link / full text restricted offline
   - `"concept_mismatch"`: Chinese and English concepts do not map 1-to-1
3. `sources.json`: Deduplicated registry—NEVER count a source card and its `sources.json` entry twice, and ALWAYS merge multiple entries pointing to the same paper (same DOI or title).
4. `evidence.json`: Each entry links `evidence_id`, `source_id`, `verbatim_quote`, `locator`, and honest `read_scope` (e.g., `"source_card_excerpt"`, noting offline full-text limits).
5. `changes.json`: Record `before`/`after` values, merge targets, moved-to-pending actions, and preserved IDs.
6. `run-log.json`: Mode, input paths, tool versions, model/seed (`null` if unexposed), `claimed_web_search: false` offline, and unfinished notes.
7. `summary.md`: Concise human-readable summary matching JSON counts.
