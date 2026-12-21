# Scientific Figure Typography, Symbol & QA Rules (`challenge-f2630d48` / G04 v2)

## 1. Language Version Precedence
1. Explicit `case.json` fields (`language`, `target_language`, `language_version`, `lang`).
2. Explicit target-only wording in `task.md` (`仅英文`/`保持英文`/`英文版`/`english only` -> `en`; `仅中文`/`改为中文`/`中文版` -> `zh`) — **always overrides** mentions of a reference glossary (`中英对照表`/`中英文对照表`).
3. Explicit bilingual wording (`双语版`/`中英双语`/`bilingual version`).
4. Single-language-version file hygiene: never emit unrequested extra language-suffixed image files in `en`-only or `zh`-only tasks.

## 2. Bilingual Layout Order & CJK+Latin Wrapping
- Supported `bilingual_order`: `en_above_zh` (default), `zh_above_en`, `inline` (`EN (中文)`).
- Never detach a number from its unit (`10 μM`, `25 °C`, `1500 cm⁻¹`, `320 kg/m³`).
- Break long CJK labels cleanly at punctuation (`、`, `；`, `，`, `（`, `—`, `/`) or a balanced midpoint without splitting ASCII/numeric runs.

## 3. Protected Scientific Symbols & Micro Sign Normalization
- Lock all Greek letters (`α-ω`, `Α-Ω`, `μ`/`µ`), temperature/math symbols (`°`, `℃`, `℉`, `Å`, `±`, `×`, `÷`, `≤`, `≥`, `≈`, `≠`, `→`, `←`, `↔`, `·`), superscripts/subscripts (`⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉`), and units (`MPa`, `kPa`, `GPa`, `kg/m³`, `mA/cm²`, `cm⁻¹`, `μM`, `mg/mL`, `wt%`, `V vs RHE`).
- `audit_text_edit.py` normalizes Unicode micro sign equivalence (`µ` U+00B5 <-> `μ` U+03BC) during verification while blocking any dropped symbol or unit.

## 4. Visual Diff Overlay & Non-Target Invariance Thresholds
- Inspect `diff_overlay.png` (**Source | Output | Red-Highlighted Diff Overlay**).
- `changed_pixel_ratio < 0.0002`: warn (edit may not have applied).
- `changed_pixel_ratio > 0.40`: warn (risk of unintended non-target artwork/background redraw).
