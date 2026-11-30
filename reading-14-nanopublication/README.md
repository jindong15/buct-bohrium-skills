# Nanopublication Builder (`reading-14-nanopublication`)

Atomic claim decomposition, minimal sufficient verbatim evidence binding, provenance chaining, and machine-readable four-graph TriG + JSON-LD export for **Bohrium Playground · Product Arena Reading 14 (Nanopublication)**.

## Highlights
- `scripts/ingest_paper_sources.py`: Indexes paragraphs, DOIs, authors, and locations without fabricating PDF pages.
- `scripts/nanopub_build_and_validate.py`: Audits atomicity, controlled predicates, verbatim evidence matching, direct vs. cited claims, and exports valid **TriG** (`.trig`) + **JSON-LD** (`.jsonld`) Nanopublications.
- Zero-dependency self-test: `python3 examples/self_test.py`

## License
MIT License.
