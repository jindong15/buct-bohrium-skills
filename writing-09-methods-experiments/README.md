# Methods & Experiments Section Writer (`writing-09-methods-experiments`)

Sourced experimental fact extraction, config-conflict & reproducibility-gap auditing, and table-to-text alignment for **Bohrium Playground · Product Arena Writing 09 (方法与实验章节写作)**.

## Highlights
- `scripts/methods_fact_auditor.py`: Automatically extracts hyperparameters, versions, seeds, and splits from configs/code/logs (`--mode extract`), flags cross-file conflicts and missing reproducibility slots, and verifies parameter table ↔ body prose ↔ ledger consistency (`--mode verify`).
- Zero-dependency self-test: `python3 examples/self_test.py`

## License
MIT License.
