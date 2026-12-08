# Literature Structured Notes (`reading-10-literature-notes` v2)

Section-aligned, verbatim-grounded paper summarization, standardized paper cards, and alias-deduplicated knowledge points for **Bohrium Playground · Product Arena Reading 10 (文献总结与结构化笔记)**.

## Key v2 Improvements
- **Expanded multi-format ingestion**: Supports JATS/PMC XML (`.xml`/`.nxml`), LaTeX (`.tex`), JSON, Markdown/TXT, and PDF (PyMuPDF, `pypdf`, or Poppler `pdftotext` fallback).
- **Bounded context digests**: Emits a compact `<= 3 KB` `agent_digest.md` and size-bounded `paper_outline.md` while keeping full verbatim text in `paper_index.json`.
- **Direct `--result` validation & alias-collision guard**: Verifies `/app/output/result.json` directly without requiring duplicate JSON bundles and catches canonical-term vs alias collisions across `knowledge_points`.
- **Zero-dependency self-test**: `python3 examples/self_test.py`

## License
MIT License.
