---
name: reference-citation-manager
description: End-to-end academic reference and citation management workflow supporting BibTeX/RIS/JSON/plaintext parsing, explainable deduplication (DOI, title/author/year, preprint-vs-published), bidirectional body-to-bibliography renumbering and cross-reference synchronization, deterministic GB/T 7714-2015 / APA 7th / BibTeX formatting, claim-to-citation alignment auditing, and Harbor output_contract validation. Use for reference deduplication, renumbering, format conversion, and citation verification.
---

# Reference & Citation Manager Skill (Writing 04)

Solves the four core reference-management failure modes of baseline agents: **misplaced citations**, **broken body-vs-bibliography numbering after edits**, **missed or unsafe duplicate merges**, and **unverified/fabricated DOIs or malformed GB/T 7714-2015 / APA formatting**.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Style First**: Read `/input/task.md` and `/input/case.json` completely. Identify target citation style (`GB/T 7714-2015` | `APA 7th` | `BibTeX` | sequential numeric `[N]` | author-year), input manuscript + bibliography files, and all `output_contract` keys.
2. **Never Fabricate Bibliographic Metadata or DOIs**: Every citation MUST map to a real entry in the provided library/corpus. Missing DOI, volume, issue, or pages MUST be flagged in `missing_metadata[]` and `uncertainty`—never invented.
3. **Explainable Deduplication Only**: Merge duplicates ONLY with transparent criteria (exact DOI match, or normalized title + first author + year match, preferring peer-reviewed published record over preprint while preserving preprint ID as alias). Never merge distinct papers by the same author.
4. **Bidirectional Body ↔ Bibliography Sync**: After inserting, deleting, or reordering citations (including captions and appendices), renumber sequentially in first-appearance order and verify zero orphan citations and zero unintended uncited entries.
5. **Claim-Level Placement**: Attach citations to the exact claim sentence/clause needing support (handling multi-cite `[1,2]` / `[1–3]` cleanly), and record claim-to-reference match rationale.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/ref_manager.py` | Multi-format library parser (`.bib`, `.ris`, `.json`, plaintext), explainable deduplicator, sequential citation renumberer & body↔bibliography sync checker, deterministic **GB/T 7714-2015** / **APA 7th** / **BibTeX** formatter, metadata-completeness auditor, and Harbor `output_contract` validator. | Python 3.8+ stdlib |
| `references/citation_styles_and_dedup_rules.md` | GB/T 7714-2015 & APA 7th formatting rules, document-type markers (`[J]`, `[C]`, `[M]`, `[EB/OL]`), deduplication decision table. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative BibTeX/RIS + manuscript example and commands. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test verifying BibTeX+RIS ingestion, preprint-vs-published deduplication, renumbering sync, GB/T 7714 & APA output, orphan-cite detection, and contract validation. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Parse Library, Deduplicate & Audit Missing Fields (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/refs /app/output
python3 "$SKILL_DIR/scripts/ref_manager.py" \
  --mode parse-dedup \
  --input-dir /input \
  --style gbt7714 \
  --out-dir /app/work/refs
```
(`--style` accepts `gbt7714`, `apa7`, or `bibtex`.)
Inspect `/app/work/refs/library_canonical.json` for `entries[]`, `dedup_log[]`, `non_merge_pairs[]`, and `missing_metadata[]`.

### Step 2 — Perform Claim-Level Citation Insertion & Sync Renumbering
Insert or verify citations in the manuscript (using canonical keys `[@key]` or `\cite{key}` or `[N]`), then run deterministic renumbering & bidirectional sync:
```bash
python3 "$SKILL_DIR/scripts/ref_manager.py" \
  --mode sync-and-verify \
  --library /app/work/refs/library_canonical.json \
  --manuscript /app/work/refs/draft_with_cites.md \
  --style gbt7714 \
  --out-manuscript /app/output/manuscript_synced.md \
  --out-bib /app/output/references_formatted.txt \
  --result /app/output/result.json \
  --case /input/case.json \
  --report-out /app/work/refs/sync_report.json
```
Fix any reported orphan citations, broken numbering, or missing `output_contract` fields until `passed: true` and `error_count: 0`.
