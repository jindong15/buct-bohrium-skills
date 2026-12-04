# Terminology Contract & Pending Status Codes (`challenge-4ca18f1d`)

## 1. Required 7-File Bundle Under `/app/output/`
1. `terms.json`: Accepted entries with `id`, `zh`, `en`, `subfield`, `definition`, `usage_boundary`, `aliases`, `evidence_ids`, `status` (`"collected"` — separate from external review status).
2. `pending.json`: Disputed or under-evidenced terms with exact `status_reason`:
   - `"missing"`: source file/abstract not supplied in input
   - `"unread"`: source exists locally but text layer unavailable/uninspected
   - `"access_failed"`: external link / full text restricted offline
   - `"concept_mismatch"`: Chinese and English concepts do not map 1-to-1
   - `"insufficient_evidence"`: keyword appears without definitional support
3. `sources.json`: Deduplicated registry (NEVER count a source card and its `sources.json` entry twice!).
4. `evidence.json`: Each entry links `evidence_id`, `source_id`, `verbatim_quote`, `locator`, and `read_scope`.
5. `changes.json`: Record before/after values, merge targets, and preserved IDs.
6. `run-log.json`: Mode, input paths, tool versions, model/seed (`null` if unexposed), unfinished notes.
7. `summary.md`: Concise human-readable summary matching JSON counts.
