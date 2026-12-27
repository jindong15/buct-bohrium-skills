# Paper to Academic PPT Skill (`ppt-paper-to-slides` v3)

Claim-driven, template-inheriting, evidence-anchored academic presentation Skill for **Bohrium Playground · 2026-12 Academic Efficiency Challenge** (`ppt-c7b80f0d`, *论文转学术 PPT*).

## Highlights
- **Full-Source Extraction, Storyline Buckets & Template Profiler (`scripts/extract_paper_storyline.py` v3)**:
  - Parses `case.json` + `task.md` (`slide_count_rule`, `duration_minutes`, `target_audience`, `output_contract_keys`).
  - Extracts full text from `.pdf` (`pymupdf -> pypdf -> pdftotext` + deduplicated embedded images), `.docx`, `.md`, `.txt`, `.tex`, `.csv`, `.tsv`, `.json` into `extracted_sources/`.
  - Builds block anchors (`B001..`) with `metrics_detected`, 6 storyline buckets, caption-prioritized Figure/Table registry (`is_schematic_not_data` OR-merge), and full OOXML `.pptx` template/layout/font/color inspection with `fc-list` availability checks.
- **Template-Inheriting Builder & Hard-Gate Auditor (`scripts/build_and_verify_deck.py` v3)**:
  - Never silently falls back to synthetic OOXML when a real `.pptx` template exists; clears sample slides + dangling `p14:sectionLst`, strips empty unused placeholders.
  - Supports placeholder-type matching, single/two-column text, aspect-locked multi-figure tiling (`<= 5%` distortion), native editable PowerPoint tables (`a:tbl`), Latin + CJK (`a:ea`) font pairing, WCAG contrast, and readable auto-fit (`>= 12 pt` floor).
  - Hard-checks layout inheritance, title consistency (`2..N`), canvas bounds, vertical text-box overflow (`slide -> slideLayout -> slideMaster` fallback), 2D shape overlap, registered Fig/Table IDs, schematic-as-results misuse, speaker notes (`>= 20` chars, Jaccard `<= 0.85`), `slide_count_rule`, LibreOffice PDF/PNG parity, `--sync-result`, and `--md-report-out`.

## Usage & Verification
```bash
python3 scripts/extract_paper_storyline.py --input-dir /input --out-dir /app/work/ppt
python3 scripts/build_and_verify_deck.py \
  --registry /app/work/ppt/paper_registry.json \
  --plan /app/work/ppt/slide_plan.json \
  --out-pptx /app/output/presentation.pptx \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-report /app/work/ppt/verify_report.json \
  --md-report-out /app/output/evidence_and_render_report.md \
  --sync-result
```
Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
