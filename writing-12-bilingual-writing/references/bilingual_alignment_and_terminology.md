# Bilingual Terminology, Magnitude & Epistemic Fidelity Rules (Writing 12)

## 1. Glossary Lock Rules
- Define acronyms cleanly on first occurrence: e.g., `photothermal conversion efficiency (PCE)` <-> `光热转换效率（PCE）`.
- Keep chemical codes, catalyst IDs, dataset names, and model acronyms verbatim unless `do_not_translate: false` specifies an established target form.
- Merge `/input/glossary*.json` with priority over auto-harvested terms.

## 2. CN <-> EN Numerical & Magnitude Equivalence
- `1万` = `10,000` (10^4); `1亿` = `100,000,000` / `100 million` (10^8). Never shift by an order of magnitude (`万` ≠ `thousand`, `亿` ≠ `billion`).
- Keep exact significant digits, `±` error bars, p-values (`$p < 0.05$`), and units verbatim.

## 3. Translationese Avoidance & Hedge Conservation
- **EN -> ZH**: Replace literal long pre-modifiers and "的-chains" with crisp Chinese topic-comment clauses while keeping every scientific qualifier.
- **ZH -> EN**: Avoid `more and more`, `do experiments`, `according to the above`, `attracted wide attention`; use idiomatic academic collocations while NEVER promoting `可能`/`提示` (`may`/`suggests`) to `proves`/`causes` or dropping `未`/`不` (`not`/`without`).
