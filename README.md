# BUCT Bohrium Playground Skills (`buct-bohrium-skills`)

Open-source Agent Skills developed for the **Bohrium Science Space Campus Challenge · Beijing University of Chemical Technology (BUCT) Station — Period 1 (AI Literature Reading & Academic Writing)**.

## Included Skills

| Challenge | Challenge ID | Skill Directory | Highlights |
|---|---|---|---|
| **阅读01｜文献文档解析** (Literature Document Parsing) | `product-arena-08-3027d350` | [`reading-01-literature-pdf-parser/`](./reading-01-literature-pdf-parser) | Adaptive multi-backend PDF layout parser (`fitz`/`pdfplumber`/`pdftotext`/`pypdf`), spanning-band + x-gutter multi-column reading order, header/footer separation, ruled + `booktabs` + cross-page table reconstruction (JSON/Markdown/HTML), quality-gated visual cropping & Tesseract TSV OCR, deterministic Harbor contract auditor. |
| **阅读15｜文献知识图谱构建** (Literature Knowledge Graph Construction) | `product-arena-10-760d1a0b` | [`reading-15-literature-kg-builder/`](./reading-15-literature-kg-builder) | Multi-paper & JATS XML corpus ingestion with strict paper metadata isolation, 100% verbatim `(source_id, paragraph_id, quote)` grounding verifier (blocking fabricated PDF page numbers), conservative cross-paper entity alignment & conflict registry (with `--base-graph` incremental updates), executable `>= 4`-query engine with `indeterminable` handling, GraphML/Mermaid/Markdown/PNG export. |

## Quick Self-Test Verification (Zero External Dependencies)

Both Skills include standalone end-to-end verification suites using Python 3.8+ standard library only:

```bash
python3 reading-01-literature-pdf-parser/examples/self_test.py
python3 reading-15-literature-kg-builder/examples/self_test.py
```

## License

Released under the [MIT License](./LICENSE).
