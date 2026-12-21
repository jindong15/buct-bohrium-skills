# Scientific Figure Text Correction & Bilingual Layout (`plotting-g04-bilingual-text-fix` v2)

Precision label-correction and EN/ZH/bilingual typography Skill for **Bohrium Playground · 2026-12** (`challenge-f2630d48`, *G04｜文字修正与中英双语排版*).

## Highlights
- **Glossary-Trap-Free Language Lock (`scripts/inspect_case.py` v2)**: Explicit target-only rules (`保持英文`/`仅英文`/`english only`) strictly override bilingual glossary mentions; detects `bilingual_order` and `.svg`/PNG/JPG dimensions.
- **Expanded Symbol/Unit Locks & CJK Wrapping (`scripts/build_edit_plan.py` v2)**: Locks `μ`/`µ`, `℃`, `Å`, `MPa`, `kg/m³`, `mA/cm²`, `cm⁻¹`, etc., prevents number+unit splits, and balances space-less CJK wraps.
- **Visual Diff Overlay & Strict Audit (`scripts/audit_text_edit.py` v2)**: Emits **Source | Output | Red-Highlighted Diff Overlay** PNG, enforces non-target drift bounds, inspects `.svg` `<text>`, checks single-language file hygiene, and outputs `label_verification_report.md` with `--sync-result`.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
