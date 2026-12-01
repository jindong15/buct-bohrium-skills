# Academic Style, Edit Taxonomy & Hedge-Conservation Guardrails (v2)

## 1. Edit Type Taxonomy (`change_log[].edit_type`)
- `grammar`: subject-verb agreement, articles (`a`/`an`/`the`), prepositions, tense/voice, countability (`researches` -> `studies`)
- `syntax`: run-on splitting, dangling modifier fix, parallel structure, topic-comment flow
- `collocation`: idiomatic scientific verb/noun pairing (`conduct experiments` vs `do experiments`)
- `terminology`: glossary locking, acronym first-use expansion, US/UK spelling & hyphenation uniformity
- `register`: removing colloquialisms, contractions (`don't`), and promotional hype (`revolutionary`, `very huge`)
- `conciseness`: pruning filler (`it can be seen from Fig. 1 that` -> `Fig. 1 shows`) without losing qualifiers
- `chinglish_fix`: rewriting literal Chinese-to-English phrasing (`with the rapid development of`, `more and more`, `according to the above`)

## 2. Bidirectional Hedge & Causality Ladder (NEVER Cross Tiers!)
1. **Tentative**: `may`, `might`, `could`, `appears to`, `potentially`, `likely` / `可能`、`或许`
2. **Suggestive / Correlational**: `suggests`, `indicates`, `associated with`, `correlates with`, `linked to` / `提示`、`相关`
3. **Causal / Definitive**: `causes`, `proves`, `induces`, `conclusively demonstrates`, `always`, `guarantees` / `证明`、`导致`、`必然`

**Rules**:
- **Upward promotion (Tier 1/2 -> Tier 3)** is a HARD ERROR (e.g., changing `is associated with` -> `causes` or `may suggest` -> `proves`).
- **Silent downward weakening (Tier 3 -> Tier 1)** is flagged as a warning unless justified in `uncertainty` / `requires_author_confirmation`.
- **Negation & scope conservation**: Never drop `not`, `no significant`, `without`, `failed to`, `并未`, `无明显`.
