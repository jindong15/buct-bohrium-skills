# Citation Formatting, Deduplication & Claim-Alignment Rules (v2)

## 1. Deduplication & Non-Merge Decision Policy
| Signal | Decision | Action |
|---|---|---|
| Exact normalized lowercase DOI match | **Auto-merge** | Keep higher-completeness record; backfill missing volume/pages/venue; record alias in `merged_keys[]`. |
| Identical normalized title (`>=12` chars) + compatible author | **Auto-merge** | Prefer peer-reviewed published journal/conference over preprint (`arXiv`/`bioRxiv`/`chemRxiv`/`SSRN`); preserve preprint key as alias. |
| Fuzzy normalized title similarity `>= 0.90` (`>=18` chars) + matching author | **Auto-merge** | Handles cross-database punctuation/subtitle export drift; log similarity score in `dedup_log[]`. |
| Similarity `0.72–0.89` OR same year + same pages with different title script | **Flag for review** | Emit in `review_candidates[]` (e.g., bilingual Chinese/English duplicate); merge only after verifying content. |
| Same first author + same year + distinct titles | **Keep separate** | Log in `non_merge_pairs[]`; assign APA `2020a` / `2020b` disambiguation suffix. |

## 2. Target Citation Style Quick Reference
- **GB/T 7714-2015**:
  - Format: `[N] 作者1, 作者2, 作者3, 等. 题名[J]. 刊名, 年, 卷(期): 起止页码. DOI: ...`
  - English entries use `, et al.`; Chinese entries use `, 等`.
  - Document type markers: `[J]` journal, `[C]` conference, `[M]` book/monograph, `[D]` thesis, `[R]` report, `[S]` standard, `[P]` patent, `[EB/OL]` online/preprint.
  - Sequential numeric in-text citations: `[1]`, `[1,2]`, `[1-3]` (or superscript `^[1-3]` when requested).
- **APA 7th**:
  - Reference list: list up to **20 authors** explicitly (`..., & Last`); `>20` authors uses first 19 + `, ... ` + last author.
  - Format: `Author, A. A., & Author, B. B. (Year). Title. Journal, Vol(Issue), Pages. https://doi.org/...`
  - In-text: 1 author `(Smith, 2020)`, 2 authors `(Smith & Lee, 2020)`, 3+ authors `(Smith et al., 2020)`; multiple cites separated by `; `.
- **IEEE**: `[N] A. Author, "Title," Venue, vol. V, no. I, pp. P, Year, doi: ...`
- **Nature**: `N. Author et al. Title. Venue Vol, Pages (Year). https://doi.org/...`
- **BibTeX**: Clean `@article` / `@inproceedings` / `@book` with preserved DOI, volume, number, and pages.

## 3. Claim-Level Citation Audit Checklist
1. Is the citation attached immediately after the specific factual claim, metric, or method — not deferred to paragraph end?
2. Does the cited entry's title/abstract/venue actually support the claim's direction and scope? If evidence is missing or mismatched, flag in `uncertainty[]` instead of silently citing an unrelated paper.
3. Are captions, tables, and appendices included in the same contiguous numbering sequence?
