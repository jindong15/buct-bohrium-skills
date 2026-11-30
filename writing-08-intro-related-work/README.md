# Introduction & Related Work Writer (`writing-08-intro-related-work`)

Evidence-grounded Introduction & Related Work drafting workflow with taxonomy grouping, citation grounding, gap derivation, and 1-to-1 contribution mapping for **Bohrium Playground · Product Arena Writing 08 (引言与相关工作写作)**.

## Highlights
- `scripts/intro_evidence_auditor.py`: Indexes valid citation keys & source artifacts (`--mode index`), then audits drafts for zero hallucinated citations, `>= 2` taxonomy groups, gap-to-citation lineage, and 1-to-1 contribution grounding (`--mode verify`).
- Zero-dependency self-test: `python3 examples/self_test.py`

## License
MIT License.
