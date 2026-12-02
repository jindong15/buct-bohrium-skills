# Evidence Grading Hierarchy & Claim Ledger Specification (Writing 05)

## 1. Evidence Strength Hierarchy -> Calibrated Wording
| Grade | Source Type | Appropriate Phrasing | Forbidden Overclaim |
|---|---|---|---|
| **Level A** | Systematic review / meta-analysis / multi-center replication | *"converging evidence indicates"*, *"consistently observed across cohorts"* | Absolute universal claims ignoring exceptions |
| **Level B** | Single peer-reviewed experiment / moderate cohort | *"observed in [X] under [conditions]"*, *"supports"* | *"universally established"*, *"field consensus"* |
| **Level C** | Pilot study (`n` small), observational/correlational study, or preprint | *"preliminary data suggest"*, *"was associated with"* | *"causes"*, *"proves"*, *"conclusively demonstrates"* |
| **Level D** | Unsupported / conflicting / abstract-only missing full methods | Flag explicitly in `uncertainty[]` & `conflicting_evidence[]` | Presenting unverified claim as fact |

## 2. Claim Ledger Entry Schema (`claim_ledger[]`)
- `claim_id`: `"C001"`
- `claim_text`: exact sentence from manuscript
- `cited_keys`: `["smith2023"]`
- `evidence_grade`: `"Level A"` | `"Level B"` | `"Level C"` | `"Level D"`
- `support_verdict`: `"strong_support"` | `"partial_support"` | `"contradicted"` | `"unsupported"`
- `anchors`: `[{"source_key": "smith2023", "location": "abstract_or_body", "verbatim_quote": "..."}]`
- `rationale`: why the cited passage supports (or limits) this claim
