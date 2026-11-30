# Scientific Translation Glossary, Alignment & Fidelity Specification

## 1. Locked Glossary Format (`glossary_locked.json`)
```json
{
  "entries": [
    {
      "source_term": "photothermal conversion efficiency",
      "acronym": "PCE",
      "target_term": "光热转换效率",
      "first_occurrence_format": "光热转换效率（PCE）",
      "do_not_translate": false,
      "notes": "Keep uniform across Abstract, Methods, Results, and Figure captions."
    }
  ]
}
```

## 2. Paragraph-Aligned Output Format (`bilingual_aligned.json`)
Each paragraph entry preserves exact 1-to-1 alignment:
- `para_id`: exact ID from `segments.json` (`P0001`, `P0002`, ...)
- `section`: source section heading
- `location`: original `{file, page/paragraph_id, bbox}`
- `source_text`: verbatim source paragraph
- `translated_text`: faithful target translation adhering to locked glossary
- `translation_notes`: rationale for domain terms, syntactic restructuring, or disambiguation
- `needs_human_review`: `true/false` + `review_reason` if ambiguous or source degraded

## 3. Fidelity Invariants Checked Deterministically
1. **Numbers, Units & Equations**: Every numeric value, range (`650–950 nm`), uncertainty (`18 ± 1%`), p-value, and formula reference (`Eq. (1)`) MUST survive verbatim.
2. **Citation & Figure/Table Integrity**: Bracketed citations `[1,2]`, author-year citations `(Smith et al., 2020)`, and `Fig. N` / `Table N` markers MUST remain exact and stay attached to the same claim.
3. **Negation & Hedge Strength**: Never turn `"did not significantly improve"` into a positive claim or upgrade `"may suggest"` into `"绝对证明"`.
4. **Cross-Page Continuation**: Carry the previous paragraph's ending context when translating a split sentence across page/column breaks without merging `para_id` anchors.
