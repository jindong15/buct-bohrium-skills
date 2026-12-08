# Reference & Citation Manager (`writing-04-reference-manager` v3)

Universal, zero-dependency bibliography deduplication, style auto-detection, bidirectional body-to-bibliography synchronization, and contract verification for **Bohrium Playground · Product Arena Writing 04 (参考文献与引用管理)**.

## Key v3 Improvements
- **`--style auto` detection**: Automatically infers target style (`GB/T 7714-2015`, `APA 7th`, `IEEE`, `Nature`, `Vancouver`, `BibTeX`) and superscript preference from `/input/task.md` and `/input/case.json`.
- **Added `vancouver` formatter** alongside GB/T 7714 (CN/EN), APA 7th (20-author rule + `a/b` disambiguation), IEEE, Nature, and BibTeX.
- **Claim-level quality & provenance**: Flags paragraph-end citation dumps (`>= 4` refs dumped only at the final sentence) and emits unified-diff `change_records` in `sync_report.json`.
- **Zero-dependency self-test**: `python3 examples/self_test.py`

## License
MIT License.
