# Controlled Predicate Vocabulary & Nanopublication Four-Graph Spec

## 1. Controlled Predicates (`CONTROLLED_PREDICATES`)
| Predicate Key | Semantic URI | Typical Scientific Usage |
|---|---|---|
| `increases` / `decreases` | `biolink:increases` / `biolink:decreases` | Quantitative directional effect under defined condition |
| `causes` / `inhibits` / `treats` | `biolink:causes` / `biolink:inhibits` / `biolink:treats` | Mechanistic or therapeutic intervention |
| `associated_with` / `correlates_with` | `biolink:associated_with` / `biolink:correlated_with` | Non-causal observational link (never upgrade to `causes`!) |
| `outperforms` / `achieves` / `measured_as` | `ex:outperforms` / `ex:achieves` / `ex:measured_as` | Benchmark/experimental performance with mandatory `conditions` |
| `uses` / `interacts_with` / `localized_in` / `catalyzes` | `ex:uses` / `biolink:*` | Experimental/molecular relation |
| `supports` / `contradicts` | `cito:supports` / `cito:disputes` | Inter-claim corroboration or conflict |
| `does_not_affect` | `ex:does_not_affect` | Explicit null/negative experimental finding |

## 2. Four-Graph Nanopublication Structure (TriG)
Every Nanopublication contains 4 linked named graphs:
1. `:Head` — binds `:assertion`, `:provenance`, and `:pubinfo` under `np:Nanopublication`
2. `:assertion` — single atomic claim `(subject, predicate, object, conditions, polarity, claimText)`
3. `:provenance` — minimal sufficient verbatim quote (`prov:value`), `evidenceType`, `paragraphId`, `source_id`, DOI/citation
4. `:pubinfo` — UTC creation timestamp, schema version, and deterministic SHA-256 content digest

## 3. Atomicity & Minimal-Sufficiency Gate
- **Pass**: Single falsifiable claim (`<= 280 chars`, 1–2 sentences), explicit experimental condition/scope, minimal verbatim quote (`6..500 chars`) verified in `source_index.json`.
- **Fail**: Multi-claim paragraph dump, ungrounded quote, `cited_claim` disguised as `direct_experimental`, or fabricated PDF page number.
