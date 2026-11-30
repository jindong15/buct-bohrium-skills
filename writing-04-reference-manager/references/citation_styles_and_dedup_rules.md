# Citation Formatting & Explainable Deduplication Rules

## 1. Deduplication Decision Policy
- **Merge on Exact DOI**: Normalized lowercase DOI (stripping `https://doi.org/`) matches identically.
- **Merge on Title + First Author**: Identical normalized title (`>=16` alphanumeric/CJK chars) + matching first-author surname; if one record is a preprint (`arXiv`/`bioRxiv`/`chemRxiv`) and the other is peer-reviewed, retain the published record and preserve the preprint key in `merged_keys[]`.
- **Keep Separate**: Same first author & year with distinct titles are explicitly logged in `non_merge_pairs[]`.

## 2. Target Format Rules
- **GB/T 7714-2015**: `[N] Author1, Author2, Author3, et al. Title[J]. Journal, Year, Vol(Issue): Pages. DOI: ...` (`[J]` journal, `[C]` conference, `[M]` monograph).
- **APA 7th**: `Author (Year). Title. Journal, Vol(Issue), Pages. https://doi.org/...` with in-text `(Surname, Year)`.
- **BibTeX**: Standard `@article` / `@inproceedings` with clean keys and preserved DOI/pages/volume.
