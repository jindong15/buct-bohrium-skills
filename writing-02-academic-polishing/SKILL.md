---
name: academic-language-polishing
description: Context-efficient, semantic-preserving academic language polishing workflow with source inspection (protected numbers/stats/±/Author-Year & numeric citations/math/acronyms/English Chinglish & Chinese colloquialisms/US-UK drift), automatic sentence alignment & word-level diff generation (--mode auto-diff), bidirectional hedge & correlation-vs-causation conservation, negation retention, glossary locking, and Harbor output_contract verification.
---

# Academic Language Polishing Skill (Writing 02 — v3)

Delivers **改得对 · 说得像 · 没改坏 · 讲得清** (accurate fixes, idiomatic academic register, zero semantic/statistical drift, transparent sentence-level diffs) without wasting context duplicating the manuscript across multiple JSON files.

---

## Core Rules (Non-Negotiable)

1. **Contract & Register First**: Read `/input/task.md` and `/input/case.json` completely. Identify target genre (`journal_paper` | `thesis` | `grant_proposal` | `rebuttal` | `abstract`), spelling standard (`US` vs `UK` English or formal Chinese), provided glossary, and EVERY key in `output_contract`.
2. **Never Corrupt Protected Facts**: Every number, statistical inequality/uncertainty (`p < 0.05`, `±`, `%`), inline math (`$...$`), LaTeX macro (`\cite{}`, `\ref{}`, `\eqref{}`), Author-Year/Pandoc/numeric citation (`(Smith et al., 2020)`, `[1]`, `[@key]`), and Figure/Table/Eq reference MUST remain exact.
3. **Conserve Claim Strength & Negation (没改坏)**: NEVER promote a tentative/correlational claim (`may`, `suggests`, `associated with`, `correlates with`) into causal/definitive wording (`proves`, `causes`, `conclusively demonstrates`, `always`), NEVER silently weaken a definitive empirical result, and NEVER drop a negation or condition.
4. **Minimal-Edit + Auto-Generated Change Log (讲得清)**: Write the clean editable polished manuscript ONCE, then run `--mode auto-diff` to automatically align sentences and compute word-level diffs (`[-old-] [+new+]`) + candidate `edit_type` tags — then enrich each modified entry's concise `rationale` and flag ambiguous edits with `requires_author_confirmation: true`.
5. **Lock Cross-Section Terminology (说得像)**: Define acronyms on first use (`Full Name (ACR)`), eliminate mixed US/UK spelling or inconsistent hyphenation, and remove English Chinglish (`do experiments`, `more and more`, `many researches`) and Chinese academic colloquialisms (`做了实验`, `非常明显`, `大大提高`, `很多研究`).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/polish_guard_and_diff.py` | `--mode inspect` (compact `inspect_digest.md` + protected numbers/stats/Author-Year & numeric citations + Chinglish/ZH-colloquial/US-UK/acronym warnings), `--mode auto-diff` (automatic sentence alignment + word diffs + `change_log.md` + semantic/stat guards), and `--mode verify` (full contract + semantic gate). | Python 3.8+ stdlib |
| `references/style_and_hedge_guardrails.md` | Edit taxonomy, bidirectional hedge ladder, Chinglish replacement patterns, and register checklist. | Reference |
| `examples/self_test.py` | Zero-dependency test covering inspect, `--mode auto-diff`, causality/negation/stat/glossary rejection, and contract validation. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Inspect Manuscript & Read Compact Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/polish /app/output
python3 "$SKILL_DIR/scripts/polish_guard_and_diff.py" \
  --mode inspect \
  --input-dir /input \
  --out /app/work/polish/source_audit.json
```
Read `/app/work/polish/inspect_digest.md` first — note every flagged Chinglish or Chinese colloquialism, hype word, acronym warning, US/UK or hyphenation drift, and `output_contract` key.

### Step 2 — Polish Manuscript Once & Auto-Generate Aligned Diffs (1 call)
1. Write the complete editable polished manuscript to `/app/output/polished_manuscript.md` (or `.tex`/`.txt` matching source format) and optional `/app/work/polish/glossary.json`.
2. Run `--mode auto-diff` to auto-align sentences, produce `/app/work/polish/auto_changelog.json` + `/app/work/polish/change_log.md`, and run all safety guards immediately:
```bash
python3 "$SKILL_DIR/scripts/polish_guard_and_diff.py" \
  --mode auto-diff \
  --source-audit /app/work/polish/source_audit.json \
  --polished /app/output/polished_manuscript.md \
  --out-changelog /app/work/polish/auto_changelog.json \
  --out /app/work/polish/diff_report.json
```
*(Pass `--glossary /app/work/polish/glossary.json` if you built a terminology table.)*
Fix any reported numeric/stat/citation/hedge/negation/glossary errors right away.

### Step 3 — Assemble `/app/output/result.json` & Final Contract Gate (1 call)
Refine modified items' `edit_type` and `rationale` from `auto_changelog.json`, write `/app/output/result.json` with `case_id`, ALL `output_contract` fields, `status`, `sources`, `uncertainty`, and `change_records`, then validate:
```bash
python3 "$SKILL_DIR/scripts/polish_guard_and_diff.py" \
  --mode verify \
  --source-audit /app/work/polish/source_audit.json \
  --polished /app/output/polished_manuscript.md \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/polish/verify_report.json
```
*(Or pass `--bundle /app/work/polish/polish_bundle.json` if emitting a custom `change_log` bundle.)* Ensure `passed: true` and `error_count: 0`.
