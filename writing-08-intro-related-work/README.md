# Introduction & Related Work Writer (`writing-08-intro-related-work` v2)

Evidence-grounded, taxonomy-driven Introduction and Related Work authoring workflow for **Bohrium Playground · Product Arena Writing 08 (引言与相关工作写作)**.

## Key v2 Improvements
- **Multi-format corpus indexing**: Parses citations from `.bib`, `.ris`, `.json`, and `.md`/`.txt` alongside figure/table and quantitative metric mentions, emitting a compact `<= 3 KB` `evidence_digest.md`.
- **Chronological laundry-list detector**: Warns when Related Work degrades into 3+ consecutive year-led sentences (`In 2019... In 2020... In 2021...`).
- **Single-write `--manuscript` verification**: Audits `/app/output/intro_and_related_work.md` directly against `/app/output/result.json` and `/input/case.json`.
- **Zero-dependency self-test**: `python3 examples/self_test.py`

## License
MIT License.
