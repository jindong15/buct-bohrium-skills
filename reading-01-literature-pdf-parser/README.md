# Literature PDF Parser (`reading-01-literature-pdf-parser`)

A reusable, layout-aware scientific PDF parsing Skill built for **Bohrium Playground · Product Arena Reading 01 (文献文档解析)**.

## Key Capabilities
1. **Adaptive Multi-Backend Cascade**: Automatically probes `environment/resources.yaml` and selects the highest-fidelity installed backend (`PyMuPDF/fitz` → `pdfplumber` → `pdftotext -bbox-layout` → `pypdf` → stdlib fallback).
2. **True Multi-Column Reading-Order Reconstruction**: Partitions each page around full-width spanning bands (titles, abstracts, wide tables/figures) and detects column gutters via horizontal occupancy projection profiles, ordering multi-column zones left-to-right, top-to-bottom without scrambling.
3. **Header, Footer & Margin Line-Number Separation**: Identifies repeating running headers/footers, page numbers, and vertical manuscript line numbers across pages and isolates them into `headers_footers[]`.
4. **Complex & Academic Three-Line (`booktabs`) Table Reconstruction**: Combines full-grid (`lines+lines`) and academic three-line (`horizontal=lines, vertical=text`) strategies, infers multi-level headers and `colspan`/`rowspan`, stitches cross-page continued tables while preserving per-row page provenance, and exports JSON + Markdown + HTML.
5. **Quality-Gated Visual Rendering & OCR**: Flags scanned pages, garbled CID/PUA glyphs, display equations, and unmatched table captions so PNG rendering and Tesseract TSV OCR (with word-level confidence filtering) run ONLY where needed — saving time and token budget.
6. **Deterministic Harbor Contract Validation**: `scripts/validate_contract.py` checks `case_id`, all `output_contract` fields, page bounds, provenance anchors, honesty fields (`status`, `sources`, `uncertainty`, `change_records`), and referenced preview files before delivery.

## Directory Layout
```text
reading-01-literature-pdf-parser/
├── SKILL.md                         # Skill definition & agent execution workflow
├── GITHUB_URL.txt                   # Public GitHub link for competition verification
├── README.md                        # Package overview & usage guide
├── scripts/
│   ├── env_probe.py                 # Runtime capability & resources.yaml probe
│   ├── pdf_layout_parser.py         # Multi-column layout parser & fidelity auditor
│   ├── table_reconstructor.py       # Ruled + booktabs + cross-page table extractor
│   ├── ocr_and_render.py            # Quality-gated PNG renderer & Tesseract TSV OCR
│   └── validate_contract.py         # Harbor output_contract & provenance auditor
├── references/
│   ├── output_schema.md             # Canonical schema & output_contract mapping
│   └── edge_cases_playbook.md       # Encrypted, scanned, garbled, rotated PDF handling
└── examples/
    ├── minimal_example.md           # Illustrative input, commands, and example output
    └── self_test.py                 # Zero-dependency end-to-end verification suite
```

## Requirements & Dependencies
- **Minimum**: Python 3.8+ standard library (runs `env_probe.py`, `validate_contract.py`, and `examples/self_test.py` with zero third-party packages).
- **Recommended (preinstalled in Harbor scientific image)**: `PyMuPDF` (`fitz`), `pdfplumber`, `pypdf`, `Pillow`, Poppler (`pdftotext`, `pdftoppm`, `pdfinfo`), and `tesseract-ocr`.

## Quick Verification
```bash
python3 examples/self_test.py
```

## License
MIT License.
