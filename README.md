# BUCT Bohrium Playground Skills (`buct-bohrium-skills`)

Complete open-source collection of **all 10 Period 1 Agent Skills** developed for the **Bohrium Science Space Campus Challenge · Beijing University of Chemical Technology (BUCT) Station — Period 1 (AI Literature Reading & Academic Writing)**.

## All 10 Included Skills

| Track | Challenge | Challenge ID | Skill Directory | Core Deterministic Tooling |
|---|---|---|---|---|
| **Reading** | 阅读01｜文献文档解析 (v3) | `product-arena-08-3027d350` | [`reading-01-literature-pdf-parser/`](./reading-01-literature-pdf-parser) | Unified 1-command orchestrator (`parse_scientific_pdf.py`), compact `agent_digest.md`, multi-column layout + side-margin watermark removal, targeted-page ruled/`booktabs`/cross-page tables, quality-gated OCR, Harbor contract validator |
| **Reading** | 阅读03｜文献翻译 | `product-arena-01-5a9928c1` | [`reading-03-literature-translator/`](./reading-03-literature-translator) | Multi-format segmenter & acronym harvester, glossary lock, numeric/citation/negation/hedge back-verifier |
| **Reading** | 阅读10｜文献总结与结构化笔记 | `product-arena-06-6d8cf72b` | [`reading-10-literature-notes/`](./reading-10-literature-notes) | Section-order paper indexer, standardized paper card, verbatim quote back-link verifier & Markdown exporter |
| **Reading** | 阅读14｜Nanopublication | `product-arena-09-0e8befd4` | [`reading-14-nanopublication/`](./reading-14-nanopublication) | Atomic claim auditor, controlled predicate vocabulary, four-graph **TriG** (`.trig`) & **JSON-LD** compiler |
| **Reading** | 阅读15｜文献知识图谱构建 | `product-arena-10-760d1a0b` | [`reading-15-literature-kg-builder/`](./reading-15-literature-kg-builder) | Two-paper JATS corpus & XML formula ingestion, verbatim provenance verifier, conservative alignment & incremental update, executable 4-query engine, GraphML/Mermaid export |
| **Writing** | 写作02｜学术语言润色 (v2) | `product-arena-02-7051d92d` | [`writing-02-academic-polishing/`](./writing-02-academic-polishing) | Compact `inspect_digest.md` + Chinglish/US-UK/hyphenation detector, automatic sentence alignment & word-level diffing (`--mode auto-diff`), bidirectional hedge & causality guard, numeric/math/citation/negation invariance |
| **Writing** | 写作04｜参考文献与引用管理 (v2) | `product-arena-03-429cc14d` | [`writing-04-reference-manager/`](./writing-04-reference-manager) | Multi-format parser (BibTeX/RIS/EndNote/CNKI/CSL-JSON/plaintext), fuzzy & preprint-vs-published dedup, universal numeric/author-year/Pandoc/LaTeX renumbering, GB/T 7714-2015 (CN/EN) / APA 7th / IEEE / Nature / BibTeX formatter |
| **Writing** | 写作08｜引言与相关工作写作 | `product-arena-04-4b82ad21` | [`writing-08-intro-related-work/`](./writing-08-intro-related-work) | Corpus evidence-bank indexer, taxonomy-grouping check, zero-hallucinated-citation & 1-to-1 contribution auditor |
| **Writing** | 写作09｜方法与实验章节写作 | `product-arena-05-64faa4a2` | [`writing-09-methods-experiments/`](./writing-09-methods-experiments) | Multi-file config/code/log fact ledger, cross-file conflict & missing-reproducibility detector, parameter-table ↔ text consistency verifier |
| **Writing** | 写作13｜LaTeX 写作与编译 (v2) | `product-arena-07-865de7e4` | [`writing-13-latex-author-compile/`](./writing-13-latex-author-compile) | Unified `latex_toolkit.py`: auto-discover `.tex` & TeX toolchain, fail-fast smart engine (`pdflatex`/`xelatex`/`lualatex`) + BibTeX/Biber convergence across `\input{}` subfiles, structured `.log` error/overflow extractor, post-build PDF `??`/`[?]`/blank-page auditor & PNG previewer |

## Zero-Dependency Verification Suite

Every Skill ships an independent self-test runnable with Python 3.8+ standard library only:

```bash
for t in */examples/self_test.py; do python3 "$t"; done
```

## License

Released under the [MIT License](./LICENSE).
