# Academic Language Polishing (`writing-02-academic-polishing` v3)

Semantic-preserving, context-efficient academic polishing workflow for **Bohrium Playground · Product Arena Writing 02 (学术语言润色)**.

## Key v3 Improvements
- **Extended citation & statistical protection**: Protects `(Author, Year)` citations alongside `\cite{}`, `[@key]`, and `[1]`, plus statistical inequalities and uncertainty markers (`p < 0.05`, `±`, `%`).
- **Bilingual register auditing**: Flags English Chinglish (`do experiments`, `many researches`) and Chinese academic colloquialisms (`做了实验`, `非常明显`, `大大提高`, `很多研究`).
- **Auto-aligned word diffs (`--mode auto-diff`)**: Computes `[-old-] [+new+]` diffs, `change_log.md`, and `requires_author_confirmation_count` directly from `/app/output/polished_manuscript.md`.
- **Zero-dependency verification**: `python3 examples/self_test.py`

## License
MIT License.
