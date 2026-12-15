# Experimental Plan Generation & Refinement Rules

## 1. Six Mandatory Plan Elements
1. **Hypotheses & Operationalized Variables**: Testable primary hypothesis, independent variables (with finite levels & units), dependent variables (measurement method & readout units), and controlled confounders.
2. **Control Matrix**: Must include at least negative/blank control and positive/reference control (plus baseline or dose-response control where applicable), explicitly stating which confounder each control excludes.
3. **Equipment & Materials**: Bound to exact models/specs/consumables in the source contract, tagged as `non_replaceable` vs `replaceable_with_fallback`.
4. **Exact Time & Cost Arithmetic**: `total_cost = sum(unit_cost * quantity) + booking_hours * hourly_rate`; `total_hours = critical_path_hours` (distinguishing parallel vs sequential steps). Must strictly satisfy `total_cost <= max_budget` and `total_hours <= max_hours`.
5. **Finite Parameter Ranges**: Every numeric or categorical parameter value MUST belong to its declared finite domain (`values` or `[min, max]`) with explicit provenance (`source_doc` / `contract`) and out-of-range remediation trigger.
6. **Risks, Stop-Loss & Human Confirmations**: Explicit failure modes (contamination, zero signal, low repeatability, booking overrun), objective stop-loss thresholds, fallback paths, and explicit items requiring PI/EHS/ethics/facility confirmation.

## 2. Prospective Planning Honesty Boundary
- NEVER state or imply that a prospective plan is an executed lab run, a binding commercial vendor quote, an approved biosafety/ethics protocol, or a measured future experimental outcome.
- All 3 versioned plans (`v1`, `v2`, `v3`) must document exact quantitative trade-offs (cost, schedule, replicates, risk buffer) so reviewers can select or revise deterministically.
