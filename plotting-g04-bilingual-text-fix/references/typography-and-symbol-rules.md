# Typography, Scientific Symbols & Bilingual Layout Rules (G04)

## 1. Strict Language-Version Decision Table
| Case Requirement (`case.json` / `task.md`) | Allowed Output Labels | Forbidden Action |
|---|---|---|
| English only (`en`) | Corrected English + units/symbols only | Adding unrequested Chinese translations just because `task.md` is in Chinese |
| Chinese only (`zh`) | Provided Chinese terms + standard SI symbols/units | Leaving English phrases untranslated or inventing alternative terms |
| Bilingual (`bilingual`) | Both exact EN and exact ZH strings paired cleanly | Truncating either EN or ZH or colliding lines |

## 2. Scientific Symbol & Unit Protection
- Never flatten subscripts/superscripts (`H₂O`, `CO₂`, `cm⁻¹`, `10⁻⁶ M`, `Ca²⁺`) into inconsistent strings when Unicode or typographic sub/superscripts are specified.
- Never turn `μ` (`\u03bc` / micro) into `u`, `°C` into `C`, `α/β/γ` into `a/b/y`, or `±` into `+/-`.
- Never split a number from its unit across a line break (`25 mg/kg` stays together on one line).

## 3. Managing Short-to-Long & Bilingual Label Expansion
1. **Line Wrap First**: Split long labels into 2 balanced lines using `build_edit_plan.py`'s `suggested_lines` rather than compressing font size to unreadable micro-text.
2. **Typography Hierarchy**: Keep all peer labels at the same hierarchical font size. In bilingual stacked labels, use slightly smaller weight/size or subtle muted tone for the secondary subtitle while keeping legibility crisp (`>= 8 pt` equivalent).
3. **Overlap Prevention**: If an expanded label touches an arrow, node border, or neighboring curve, shift the text anchor outward into nearby blank canvas or extend a clean thin leader line — NEVER move or delete underlying scientific artwork.
