# Experimental Feasibility Assessment Rules (7 Categories)

## 1. Seven Mandatory Assessment Categories
| # | Category | Pass Condition | Blocking / Conditional Triggers |
|---|---|---|---|
| 1 | `hypotheses_and_variables` | Operationalized hypothesis + IV/DV + units present | Missing operationalization -> `missing_info` (blocks `feasible`) |
| 2 | `controls` | Both negative/blank and positive/reference controls mapped to confounders | Missing controls -> `fail` or `missing_info` |
| 3 | `equipment_and_materials` | All required items classified in `{available, outsourceable, needs_procurement, unavailable}` | `unavailable` -> `infeasible`; `needs_procurement` or `outsourceable` -> `conditionally_feasible` with lead-time/booking condition |
| 4 | `time_and_cost_arithmetic` | Independently recomputed `total_cost <= max_budget` AND `total_hours <= max_hours` | Exceeding budget or hours -> `infeasible` (hard blocker) |
| 5 | `parameter_ranges` | Every parameter value strictly within declared finite domain (`values` or `[min, max]`) | Out-of-domain parameter -> `infeasible` (hard blocker) |
| 6 | `risks_and_fallbacks` | Explicit failure modes, stop-loss triggers, and fallback paths | Missing stop-loss/fallback -> `conditionally_feasible` (`missing_info`) |
| 7 | `ethics_and_safety` | Explicit hazmat/biosafety/animal/human screening + approval path & lead time | Unconfirmed approval or missing safety status -> `conditionally_feasible` (never assume approved) |

## 2. Anti-Rubber-Stamp Verdict Rules
- **Any hard blocker** (`infeasible` equipment `unavailable`, budget overrun, hours overrun, out-of-domain parameter) -> verdict MUST be `infeasible`.
- **No hard blockers, but any `missing_info` / `needs_procurement` / `outsourceable` / pending ethics or safety review** -> verdict MUST be `conditionally_feasible` with explicit numbered conditions.
- **Only when all 7 categories pass cleanly** -> verdict may be `feasible` (still subject to prospective-planning disclaimer).
