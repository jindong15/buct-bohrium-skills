# Reference & Citation Manager (`writing-04-reference-manager`)

Bibliography deduplication, bidirectional citation renumbering, GB/T 7714-2015 / APA 7th / BibTeX conversion, and orphan-citation auditing for **Bohrium Playground · Product Arena Writing 04 (参考文献与引用管理)**.

## Highlights
- `scripts/ref_manager.py`: Parses `.bib`/`.ris`/`.json`, merges duplicates transparently (preferring published over preprint), renumbers sequential citations & bibliography bidirectionally, catches orphan citations, and checks Harbor `output_contract`.
- Zero-dependency self-test: `python3 examples/self_test.py`

## License
MIT License.
