# Conservative Cross-Paper Entity Alignment & Conflict Resolution Rules

This playbook documents the exact deterministic policy enforced by `scripts/kg_align_and_merge.py` and required when auditing multi-paper knowledge graphs.

---

## 1. Three-Way Alignment Decision Policy

Every cross-paper candidate entity pair `(node_a, node_b)` with surface or acronym overlap is classified into exactly one of three transparent outcomes:

| Outcome | Recorded In | Criteria |
|---|---|---|
| **Merge** | `merge_decisions[]` | Identical `type` (not `Finding` or `Condition`) **AND** non-generic term **AND** compatible `instance_scope` **AND** either exact normalized canonical surface match OR verified acronym-to-full-expansion match (e.g., `"Graph Neural Network (GNN)"` ↔ `"GNN"`). |
| **Non-Merge Conflict** | `non_merge_conflicts[]` | Any of: (1) generic scientific term across papers (`model`, `method`, `baseline`, `catalyst`, `sample`, `dataset`, `control`, `accuracy`, etc.); (2) distinct `instance_scope` (different physical samples, datasets, or model checkpoints); (3) conflicting `entity_type`; (4) paper-scoped `Finding` or `Condition`; (5) homonym acronym clash (identical acronym with conflicting full expansions). |
| **Uncertain Alignment** | `uncertain_alignments[]` | Shared bare acronym without confirmed matching full expansion in both papers; kept unmerged and surfaced for human verification. |

---

## 2. Why Generic Terms Must Never Be Force-Merged Across Papers
Two independent papers may both mention `"baseline model"`, `"catalyst"`, `"sample"`, or `"accuracy"`. Merging them into one shared node falsely implies:
- Both papers tested the same physical material batch or specimen,
- Both papers evaluated the same model instance or dataset split, or
- Their reported quantitative metrics are directly comparable.

Our engine keeps them as distinct paper-scoped nodes (e.g., `p1_baseline` and `p2_baseline`), records the surface similarity in `non_merge_conflicts[]` with `conflict_type: "generic_term_different_instance"`, and surfaces that boundary in `Q3_non_merge_and_conflict_audit`.

---

## 3. Relation-Level Conflicts & Cross-Paper Comparability
- **Opposing Polarity (`SUPPORTS` vs. `CONTRADICTS`)**: If Paper 1 reports `A SUPPORTS B` and Paper 2 reports `A CONTRADICTS B`, BOTH edges are preserved with their respective `source_id`, `paragraph_id`, verbatim `quote`, and experimental `conditions`, and logged in `relation_conflicts[]`.
- **Reversed Superiority (`A OUTPERFORMS B` vs. `B OUTPERFORMS A`)**: Both edges are preserved with separate experimental conditions rather than overwriting either claim.
- **No Head-to-Head Comparison**: When Paper 1 evaluates Method X on Dataset D1 and Paper 2 evaluates Method Y on Dataset D2, `Q4_cross_paper_direct_comparison` returns `status: "indeterminable"` rather than fabricating a ranking.

---

## 4. Incremental Update Guarantee (`--base-graph`)
When a new paper arrives:
1. Run `kg_align_and_merge.py --base-graph existing_kg.json --incoming new_paper_kg.json --out updated_kg.json`.
2. Every existing canonical node ID in `base-graph` is preserved verbatim.
3. Newly aligned entities merge their aliases and provenance into the existing canonical ID (`merged_into_existing_ids[]`).
4. Distinct entities receive new unique IDs (`added_node_ids[]`), and all cross-paper non-merge or relation conflicts are appended cleanly to `incremental_update_log`.

---

## 5. JATS XML Inline Formula Verification
When `secondary-publisher.xml` is present:
- `ingest_corpus.py` reconstructs `<sub>`, `<sup>`, `<inline-formula>`, `<disp-formula>`, and `<tex-math>` into `xml_formula_audits[]`.
- Before writing chemical formulas, units, or mathematical expressions into entity names or `Finding`/`Condition` nodes, verify linearized JSON strings (e.g., `CO2`, `10-3`) against `xml_formula_audits[]` (e.g., `CO_{2}`, `10^{-3}`) and log verified corrections in `change_records`.
