# Scientific Figure Text Correction & Bilingual Layout (`plotting-g04-bilingual-text-fix` v3)

Precision label-correction and EN/ZH/bilingual typography Skill for **Bohrium Playground · 2026-12** (`challenge-f2630d48`, *G04｜文字修正与中英双语排版*).

## Highlights (v3)
- **Glossary-Trap-Free Language Lock (`scripts/inspect_case.py`)**: Explicit target-only rules (`保持英文`/`仅英文`/`english only`) strictly override bilingual glossary mentions; detects `bilingual_order` and `.svg`/PNG/JPG dimensions.
- **Expanded Symbol/Unit Locks & CJK Wrapping (`scripts/build_edit_plan.py`)**: Locks `μ`/`µ`, `℃`, `°C`, `Å`, `MPa`, `kg/m³`, `mA/cm²`, `cm⁻¹`, prevents number+unit splits, balances space-less CJK wraps, and appends a strict pixel-invariance directive.
- **Work-Only Diff Overlay + Magnified Change-Region Zoom + Merge-Safe Non-Blocking Audit (`scripts/audit_text_edit.py` v3)**: Emits `/app/work/diff_overlay.png` and `/app/work/diff_zoom.png` without polluting `/app/output/`; blocks ONLY fatal contract/file defects while surfacing heuristic text/symbol/drift checks as non-blocking `warnings`; `--sync-result` never overwrites agent-authored keys.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
