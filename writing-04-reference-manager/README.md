# Writing 04 — Reference & Citation Manager Skill (v2)

Universal academic reference management Skill for **BUCT Bohrium Campus Challenge · Period 1**.

## What Changed in v2
- **Full multi-format ingestion**: Added balanced-brace BibTeX, **EndNote Tagged (`.enw`)**, **CNKI/RefWorks (`RT/A1/T1`)**, **CSL-JSON**, and **numbered plaintext bibliographies** (standalone or embedded under `## References` / `## 参考文献`).
- **Universal inline citation renumbering**: Synchronizes existing numeric `[1]` / `[2,5]` / `[3-6]` / `^[1-3]`, Author-Year `(Smith et al., 2020)`, Pandoc `[@key]`, and LaTeX `\cite{key}` — even mixed in one manuscript — in contiguous first-appearance order.
- **Standards accuracy**: GB/T 7714-2015 uses `等` for Chinese entries and `et al.` for English entries with full `[J]/[C]/[M]/[D]/[R]/[S]/[P]/[EB/OL]` markers; APA 7th implements the 20-author rule and `a/b` year disambiguation; plus IEEE, Nature, and BibTeX.
- **Context optimization**: Outputs compact `library_digest.md` alongside `library_canonical.json` so agents stay well within Harbor's token budget.
- **Fuzzy dedup + integrity audit**: Adds `SequenceMatcher >= 0.90` fuzzy title dedup with author guard, bilingual near-duplicate candidate flagging, and DOI/year sanity checks.

## Verification
```bash
python3 examples/self_test.py
```
