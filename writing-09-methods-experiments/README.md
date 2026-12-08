# Methods & Experiments Section Writer (`writing-09-methods-experiments` v2)

Fact-grounded, reproducible Methods & Experiments section authoring workflow for **Bohrium Playground · Product Arena Writing 09 (方法与实验章节写作)**.

## Key v2 Improvements
- **CLI flag & CSV/TSV schema extraction**: Harvests `--lr`, `--batch-size`, `--epochs`, `--seed` flags from scripts/logs plus dataset row counts and column lists alongside JSON/YAML/INI configs.
- **Bilingual reproducibility gap detection & compact digest**: Checks English and Chinese reproducibility slots (`seed`, `hardware`, `software_version`, `dataset_split`, `repeats_or_runs`) and generates a `<= 3 KB` `agent_digest.md`.
- **Single-write `--manuscript` verification**: Audits `/app/output/methods_and_experiments.md` directly alongside `/app/output/result.json`.
- **Zero-dependency self-test**: `python3 examples/self_test.py`

## License
MIT License.
