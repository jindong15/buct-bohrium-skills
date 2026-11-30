# Academic Language Polishing (`writing-02-academic-polishing`)

Semantic-preserving academic polishing Skill with two-channel edit + audit verification for **Bohrium Playground · Product Arena Writing 02 (学术语言润色)**.

## Highlights
- `scripts/polish_guard_and_diff.py`: Extracts protected numbers, citations, LaTeX references, and acronyms (`--mode inspect`), then deterministically guards against numeric/citation corruption, hedge strengthening, negation loss, and glossary drift (`--mode verify`).
- Zero-dependency self-test: `python3 examples/self_test.py`

## License
MIT License.
