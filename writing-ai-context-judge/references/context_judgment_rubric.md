# Contextual AI-Feature Judgment Rubric (`ai-53cb5f80`)

## Core Principle: 3-Level Context Check
A deterministic script flags **forms** (parallel clauses, transition words, hedges, degree qualifiers). Always verify **contextual function** across three levels before deciding:
1. **Current sentence**: Does the flagged phrase carry an operational definition, condition, negation, or causal qualifier?
2. **Adjacent paragraphs**: Does surrounding context already supply or contradict the claim?
3. **Distant sections (`distant_context_anchors`)**: Do Methods, Results, Limitations, Ethics, or Theory/Proposition sections support or refute the statement? (Critical for C02 Ecology management overreach and C03 Sociology ethics/theory boundaries.)

## 1. Keep (`应保留`) — Functional Academic Prose (Hard-Cap Guard)
- **Formal Definitions / Exclusion & Clinical/Ethical Criteria**: Operational definitions, inclusion/exclusion rules, clinical applicability limits, or ethical safeguards.
- **Methodological Sequence & Measurement Cross-Checks**: Ordered steps (*"First..., second..."*) or intentional cross-validation between independent proxies/assays (*"consistent with..."*, *"互证"*).
- **Evidence, Negation & Scope Boundaries**: Observational hedges, non-significant findings, degree/causal qualifiers (*"associated with rather than caused by"*), and non-extrapolation caveats.

## 2. Revise (`应修改`) — Genuine AI / Editorial Defects
- **Empty Meta-Commentary Wrappers**: Boilerplate lead-ins (*"It is worth noting that..."*, *"值得强调的是，这不仅...而且..."*) carrying zero domain information.
- **Mechanical Parallelism Inflation**: Padding one simple claim into triple symmetric clauses without new evidence.
- **Observational-to-Management Overreach**: Observational/correlational data extrapolated into clinical or management mandates (*"should immediately implement..."*, *"必须推广..."*) unsupported by Results/Limitations.
- **Redundant Transition Padding**: Repeated or mismatched connector phrases that distort logic without adding precision.

## 3. Dual-Part `handling_direction` Requirements (R3 / S2)
- If **`应保留`**: Specify the exact protected academic function (e.g., *measurement cross-check*, *clinical/ethical scope boundary*, *method sequence*) and instruct editors NOT to strip or weaken it.
- If **`应修改`**: Explicitly name BOTH (a) what wrapper/overreach to remove AND (b) what factual/evidential anchor must be **preserved** (*"保留……"*, *"retain..."*)—**WITHOUT writing a rewritten manuscript**.
