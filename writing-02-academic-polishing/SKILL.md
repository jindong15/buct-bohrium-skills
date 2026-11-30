---
name: academic-language-polishing
description: Semantic-preserving academic language polishing workflow delivering editable polished manuscripts, sentence-level change logs (original, revised, edit_type, rationale), locked cross-section terminology tables, and deterministic back-checking for numeric/unit/citation/figure invariance, hedge-strength conservation, negation retention, and academic register compliance. Use for polishing journal papers, theses, abstracts, grants, and rebuttals.
---

# Academic Language Polishing Skill (Writing 02)

Polishes academic manuscripts (English, Chinese, or bilingual drafts; Markdown, plain text, or LaTeX) using **minimal-edit semantic preservation** and a **two-channel edit + audit workflow** so grammar, idiomatic academic register, and terminology consistency improve without ever silently altering claims, hedges, numbers, units, or citations.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract & Register First**: Read `/input/task.md` and `/input/case.json` completely. Identify target genre/register (`journal_paper` | `thesis` | `grant_proposal` | `rebuttal` | `abstract`), target dialect (`US`/`UK` English or Chinese academic prose), any provided glossary, and every required field in `output_contract`.
2. **Never Corrupt Protected Facts**: Every number, range, uncertainty (`±`), p-value, unit, formula/LaTeX macro (`\ref{...}`, `\cite{...}`), bracketed/author-year citation, and Figure/Table label MUST survive verbatim.
3. **Conserve Claim & Hedge Strength**: NEVER strengthen a hedged claim (`may`, `suggests`, `indicates`, `appears to`, `correlates with`) into a causal/absolute claim (`proves`, `causes`, `demonstrates conclusively`, `always`), and never drop a negation or qualifier.
4. **Minimal-Edit + Transparent Sentence Change Log**: Deliver **both** the complete editable polished manuscript AND a sentence-level `change_log[]` (`sentence_id`, `original`, `revised`, `edit_type`, `rationale`, `requires_author_confirmation`). Never give vague advice instead of the polished manuscript.
5. **Lock Cross-Section Terminology**: Define acronyms on first use (`Full Name (ACR)`), enforce consistent spelling/hyphenation/capitalization across Abstract, Intro, Methods, Results, and Captions.

---

## Bundled Scripts & Resources (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/polish_guard_and_diff.py` | Deterministic two-channel auditor: inspects source draft (`--mode inspect`) to extract sentences, acronyms, numbers, citations, and hype/Chinglish flags; then audits polished output (`--mode verify`) for 100% numeric/citation/LaTeX invariance, hedge-strength conservation, negation retention, glossary consistency, change-log completeness, and Harbor `output_contract` compliance. | Python 3.8+ stdlib |
| `references/style_and_hedge_guardrails.md` | Edit taxonomy (`grammar`, `syntax`, `collocation`, `terminology`, `register`, `conciseness`, `chinglish_fix`), hedge-conservation ladder, and register rules. | Reference doc |
| `examples/minimal_example.md` | Minimal illustrative input, commands, and clearly labeled example output. | Example doc |
| `examples/self_test.py` | Zero-dependency end-to-end test verifying inspection, clean polishing pass, and deterministic rejection of hedge strengthening / altered numbers / dropped citations. | Python 3.8+ stdlib |

---

## Step-by-Step Workflow

### Step 1 — Inspect Manuscript & Extract Protected Tokens (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/polish /app/output
python3 "$SKILL_DIR/scripts/polish_guard_and_diff.py" \
  --mode inspect \
  --input-dir /input \
  --out /app/work/polish/source_audit.json
```
Review `/app/work/polish/source_audit.json`: check sentence count, acronym inventory, protected numbers/citations/LaTeX tokens, and flagged hype/informal phrases.

### Step 2 — Perform Minimal-Edit Polishing & Build Change Log
1. Lock the terminology table (`glossary[]`) so every recurring term and acronym is uniform across sections.
2. Edit sentence-by-sentence strictly fixing grammar, syntax, academic collocation, conciseness, and translationese/Chinglish while preserving exact scientific meaning, LaTeX/Markdown markup, and protected tokens.
3. Write:
   - `/app/output/polished_manuscript.md` (or `.tex`/`.txt` matching input format)
   - `/app/work/polish/polish_bundle.json` containing `polished_text`, `glossary[]`, `change_log[]` (`sentence_id`, `original`, `revised`, `edit_type`, `rationale`, `requires_author_confirmation`), and `human_confirmation_items[]`.
   - `/app/output/result.json` populating **all `output_contract` fields** + `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Semantic-Preservation Audit (Mandatory Gate)
```bash
python3 "$SKILL_DIR/scripts/polish_guard_and_diff.py" \
  --mode verify \
  --source-audit /app/work/polish/source_audit.json \
  --bundle /app/work/polish/polish_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/polish/verify_report.json
```
Resolve every reported error (dropped/altered number or citation, hedge strengthening, lost negation, glossary violation, or missing `output_contract` key) until `passed: true` and `error_count: 0`.
