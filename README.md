# BUCT Bohrium Playground Skills (`buct-bohrium-skills`)

Complete open-source collection of **19 Harbor-ready Academic Reading & Writing Agent Skills** (covering all 20 `product-arena` challenges) developed for the **Bohrium Science Space Campus Challenge · BUCT Station** and **Bohr AI Product Challenge (Dec 2026)**.

## All Included Skills

| Track | Challenge | Challenge ID | Skill Directory | Core Deterministic Tooling |
|---|---|---|---|---|
| **Reading** | 阅读01｜文献文档解析 (v3) | `product-arena-08-3027d350` | [`reading-01-literature-pdf-parser/`](./reading-01-literature-pdf-parser) | Unified 1-command orchestrator (`parse_scientific_pdf.py`), compact `agent_digest.md`, multi-column layout + side-margin watermark removal, targeted-page ruled/`booktabs`/cross-page tables, quality-gated OCR, Harbor contract validator |
| **Reading** | 阅读02｜科研图表解析 | `challenge-f35e4ca5` | [`reading-02-chart-parser/`](./reading-02-chart-parser) | Multi-modal image + CSV/JSON/MD/PDF table inspector, pixel coordinate-grid overlay, `linear`/`log10`/`scale_bar` axis calibrator, honest missing-pixel figure logging |
| **Reading** | 阅读03｜文献翻译 | `product-arena-01-5a9928c1` | [`reading-03-literature-translator/`](./reading-03-literature-translator) | Multi-format segmenter & acronym harvester, glossary lock, numeric/citation/negation/hedge back-verifier |
| **Reading** | 阅读10｜文献总结与结构化笔记 | `product-arena-06-6d8cf72b` | [`reading-10-literature-notes/`](./reading-10-literature-notes) | Section-order paper indexer, standardized paper card, verbatim quote back-link verifier & Markdown exporter |
| **Reading** | 阅读14｜Nanopublication | `product-arena-09-0e8befd4` | [`reading-14-nanopublication/`](./reading-14-nanopublication) | Atomic claim auditor, controlled predicate vocabulary, four-graph **TriG** (`.trig`) & **JSON-LD** compiler |
| **Reading** | 阅读15｜文献知识图谱构建 | `product-arena-10-760d1a0b` | [`reading-15-literature-kg-builder/`](./reading-15-literature-kg-builder) | Two-paper JATS corpus & XML formula ingestion, verbatim provenance verifier, conservative alignment & incremental update, executable 4-query engine, GraphML/Mermaid export |
| **Writing** | 写作01｜学术论文写作 | `challenge-308a6fdc` | [`writing-01-academic-paper/`](./writing-01-academic-paper) | Multi-format material indexer, 3-way Abstract↔Results↔Table numeric consistency, zero hallucinated citations & IMRaD provenance map |
| **Writing** | 写作02｜学术语言润色 (v2) | `product-arena-02-7051d92d` | [`writing-02-academic-polishing/`](./writing-02-academic-polishing) | Compact `inspect_digest.md` + Chinglish/US-UK/hyphenation detector, automatic sentence alignment & word-level diffing (`--mode auto-diff`), bidirectional hedge & causality guard, numeric/math/citation/negation invariance |
| **Writing** | 写作04｜参考文献与引用管理 (v2) | `product-arena-03-429cc14d` | [`writing-04-reference-manager/`](./writing-04-reference-manager) | Multi-format parser (BibTeX/RIS/EndNote/CNKI/CSL-JSON/plaintext), fuzzy & preprint-vs-published dedup, universal numeric/author-year/Pandoc/LaTeX renumbering, GB/T 7714-2015 (CN/EN) / APA 7th / IEEE / Nature / BibTeX formatter |
| **Writing** | 写作05｜文献证据驱动写作 | `challenge-b810ef56` | [`writing-05-evidence-writing/`](./writing-05-evidence-writing) | Corpus passage & bibliography indexer, atomic claim-to-passage ledger, verbatim quote verification, evidence-tier (`Level A/B/C/D`) hedge & causality calibration |
| **Writing** | 写作08｜引言与相关工作写作 | `product-arena-04-4b82ad21` | [`writing-08-intro-related-work/`](./writing-08-intro-related-work) | Corpus evidence-bank indexer, taxonomy-grouping check, zero-hallucinated-citation & 1-to-1 contribution auditor |
| **Writing** | 写作09｜方法与实验章节写作 | `product-arena-05-64faa4a2` | [`writing-09-methods-experiments/`](./writing-09-methods-experiments) | Multi-file config/code/log fact ledger, cross-file conflict & missing-reproducibility detector, parameter-table ↔ text consistency verifier |
| **Writing** | 写作10｜结果与讨论章节写作 | `challenge-caca73b2` | [`writing-10-results-discussion/`](./writing-10-results-discussion) | Quantitative CSV/JSON/stat ledger, strict Results-vs-Discussion functional separation, multi-digit metric grounding & causal boundary verifier |
| **Writing** | 写作12｜学术翻译与双语写作 | `challenge-bb17a294` | [`writing-12-bilingual-writing/`](./writing-12-bilingual-writing) | Bidirectional EN↔ZH segmenter & glossary lock, `万/亿` magnitude-aware numeric preservation, 1-to-1 bilingual Markdown export & bidirectional negation/hedge auditing |
| **Writing** | 写作13｜LaTeX 写作与编译 (v2) | `product-arena-07-865de7e4` | [`writing-13-latex-author-compile/`](./writing-13-latex-author-compile) | Unified `latex_toolkit.py`: auto-discover `.tex` & TeX toolchain, fail-fast smart engine (`pdflatex`/`xelatex`/`lualatex`) + BibTeX/Biber convergence across `\input{}` subfiles, structured `.log` error/overflow extractor, post-build PDF `??`/`[?]`/blank-page auditor & PNG previewer |
| **Writing** | 写作14｜基金申请书写作 | `challenge-d403dce6` | [`writing-14-grant-proposal/`](./writing-14-grant-proposal) | `organizer-workorder.json` ingestion, 7-element 1-to-1 Objective↔Route↔Metric alignment, anti-hype cliché ban & external-vs-applicant evidence separation |
| **Writing** | 写作15｜开题报告与研究计划书 | `challenge-142d91a2` | [`writing-15-research-proposal/`](./writing-15-research-proposal) | Duration/budget constraint extractor, milestone DAG cycle & schedule-bounds verifier, 4-category risk-trigger-fallback register |
| **Writing** | 写作17｜科研成果转化写作 | `challenge-a7eb6816` | [`writing-17-tech-transfer/`](./writing-17-tech-transfer) | Audience-adaptive keep/compress/drop triage, unexplained-acronym detection, scope-qualifier retention & anti-sensationalism gate |
| **Writing** | 写作19｜思维导图 | `challenge-9313ad0a` | [`writing-19-mindmap/`](./writing-19-mindmap) | Single-root balanced tree & typed cross-link validator, epistemic/anchor tagging, multi-format compiler (Markmap `.md`, Mermaid `.mmd`, `.opml`, visual `.svg`) |

## Zero-Dependency Verification Suite

Every Skill ships an independent self-test runnable with Python 3.8+ standard library only:

```bash
for t in */examples/self_test.py; do python3 "$t"; done
```

## License

Released under the [MIT License](./LICENSE).
