---
name: reference-citation-manager
description: Universal academic reference and citation management skill supporting BibTeX, RIS, EndNote (%0), CNKI/RefWorks (RT/T1), CSL-JSON, and numbered plaintext bibliographies; explainable deduplication (DOI, fuzzy title, preprint-vs-published, non-merge guard); bidirectional body-caption-appendix-to-bibliography renumbering across [@key], \cite{}, [N]/[N-M], and (Author, Year); GB/T 7714-2015 (CN/EN), APA 7th, IEEE, Nature, and BibTeX formatting; claim-level verification; and Harbor output_contract auditing.
---

# Reference & Citation Manager Skill (Writing 04 — v2)

Solves the four core reference-management failures (**挂得对 · 编得顺 · 收得净 · 对得上**) inside Harbor's execution budget with compact context digests and deterministic scripts.

---

## Core Rules (Non-Negotiable)

1. **Contract & Style First**: Read `/input/task.md` and `/input/case.json` completely. Identify target style (`gbt7714` | `apa7` | `ieee` | `nature` | `bibtex`, plus whether superscript `^[N]` is requested), manuscript + library inputs, and every `output_contract` key.
2. **Never Fabricate Metadata or DOIs**: Every citation MUST map to a real entry in `/input`. Missing DOI, volume, issue, or pages MUST stay empty/flagged in `missing_metadata` and `uncertainty` — NEVER guessed.
3. **Explainable Deduplication & Non-Merge Guard**: Merge duplicates ONLY with explicit criteria (exact DOI, exact/fuzzy `>=0.90` normalized title + matching author; retain peer-reviewed published version over preprint while backfilling missing fields). Keep distinct papers by the same author/year separate and log `non_merge_pairs[]`. Inspect `review_candidates[]` (e.g., bilingual titles) before deciding.
4. **Claim-Level Placement (挂得对)**: Attach citations to the exact claim sentence/clause needing evidence — NEVER dump all references at paragraph end. Record sentence-level `claim -> cited_key -> evidence_rationale` mapping in `result.json` and flag unsupported claims.
5. **Bidirectional Renumbering & Sync (编得顺)**: Synchronize body text, figure/table captions, appendices, and final bibliography in contiguous first-appearance order (`[1]`, `[1,2]`, `[1-3]` or APA 7th `(Author, Year)`). Zero orphan citations, zero broken ranges.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/ref_manager.py` | Multi-format parser (`.bib`/`.ris`/`.enw`/CNKI/JSON/plaintext), explainable deduplicator + DOI/year auditor, compact `library_digest.md` generator, universal renumberer (`[@key]`/`\cite{}`/`[N]`/`(Author, Year)`), GB/T 7714-2015 / APA 7th / IEEE / Nature / BibTeX formatter, and Harbor contract validator. | Python 3.8+ stdlib |
| `references/citation_styles_and_dedup_rules.md` | GB/T 7714-2015 (CN `等` vs EN `et al.`), APA 7th (20-author rule, `a/b` disambiguation), dedup & claim-alignment decision tables. | Reference |
| `examples/self_test.py` | Zero-dependency test covering BibTeX+RIS+EndNote+CNKI+plaintext, fuzzy/preprint dedup, numeric renumbering, GB/T 7714 CN/EN, APA 7th, and orphan detection. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Ingest All Formats, Deduplicate & Generate Compact Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/refs /app/output
python3 "$SKILL_DIR/scripts/ref_manager.py" \
  --mode parse-dedup \
  --input-dir /input \
  --style gbt7714 \
  --out-dir /app/work/refs
```
Read `/app/work/refs/library_digest.md` first (compact summary — avoids burning context on raw exports). Check `dedup_log`, `non_merge_pairs`, `review_candidates`, `missing_metadata`, and existing manuscript citation scan.

### Step 2 — Edit Manuscript at Claim Level & Draft `result.json`
- Insert new citations using `[@canonical_key]` at the exact supporting claim clause, or keep/reorder existing `[N]` / `(Author, Year)` citations (the sync engine handles mixed formats automatically).
- Save working manuscript to `/app/work/refs/draft_synced.md` and write `/app/output/result.json` containing `case_id`, ALL `output_contract` keys, `status`, `sources`, `uncertainty`, `change_records`, `dedup_log`, and claim-to-reference match rationale.

### Step 3 — Renumber, Sync Body ↔ Bibliography & Verify Contract (1 call)
```bash
python3 "$SKILL_DIR/scripts/ref_manager.py" \
  --mode sync-and-verify \
  --library /app/work/refs/library_canonical.json \
  --manuscript /app/work/refs/draft_synced.md \
  --style gbt7714 \
  --out-manuscript /app/output/manuscript_synced.md \
  --out-bib /app/output/references_formatted.txt \
  --result /app/output/result.json \
  --case /input/case.json \
  --report-out /app/work/refs/sync_report.json
```
*(Add `--superscript` for `^[1,2]` style; switch `--style` to `apa7` / `ieee` / `nature` / `bibtex` as requested by `/input/task.md`.)*
Fix any reported `orphan_keys`, `orphan_numbers`, or missing `output_contract` keys until `passed: true` and `error_count: 0`.
