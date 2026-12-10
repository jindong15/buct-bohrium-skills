---
name: exp-param-constrained-opt
description: Source-grounded constrained experimental parameter optimization workflow for Harbor challenge-ec02b694. Extracts finite parameter domains, equipment/material/safety limits, and resource/price/booking contracts, designs 3 versioned candidate plans with deterministic cost/time arithmetic and search stopping criteria, audits 100% parameter-bound and budget feasibility via verify_feasible_plans.py, and enforces prospective planning honesty without claiming unexecuted lab runs or EHS approvals.
---

# Constrained Optimization of Experimental Parameters (`challenge-ec02b694`)

Produces executable, constraint-verified experimental parameter plans across **3 versioned candidate plans**, balancing response metrics against machine-hour, reagent, booking, and budget caps while preserving strict epistemic honesty.

---

## Core Operating Rules (Non-Negotiable)

1. **Source-Grounded Finite Domains & Hard Bounds First**:
   - Inspect `/input/case.json`, `task.md`, `environment/resources.yaml`, and all input tables/docs/contracts before suggesting any parameter.
   - Lock exact parameter units, finite `[min, max]` bounds, discrete `step` or `allowed_values`, coupled exclusions (e.g., max temperature for substrate stability), unit reagent/consumable prices, hourly instrument booking rates, and hard budget/time caps. NEVER invent parameters or silently violate a hard limit.
2. **Deliver 3 Versioned Candidate Plans with Deterministic Arithmetic**:
   - Generate 3 explicitly versioned plans per case (`v1` conservative/screening, `v2` Pareto-balanced, `v3` tight-budget/fine-grid or sequential refinement) specifying exact run factors, control runs, search strategy, and stopping rule.
   - Compute every `run_cost`, `booking_cost`, `reagent_cost`, `total_cost`, and `total_hours` deterministically via Python arithmetic; NEVER guess rounded totals.
3. **Explicit Infeasibility / Conflict Handling**:
   - If constraints conflict (e.g., target temperature exceeds material limit, or minimum replicates exceed budget), NEVER fabricate a "feasible" solution — report exact violated bounds, mark `status: "infeasible"` or `"partial"`, and propose concrete constraint-trade-off options for expert review.
4. **Prospective Planning Honesty & Safety Sign-Off**:
   - Label all predicted responses, yields, costs, and schedules as **prospective planning estimates under source contract assumptions**. NEVER claim them as completed lab measurements, binding vendor quotes, or approved EHS/safety clearances; list mandatory safety/equipment/EHS sign-off checks.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/extract_constraints.py` | Parses `/input/case.json`, `task.md`, `.csv`/`.json`/`.md`/`.xlsx`/`.pdf` sources into `/app/work/opt/constraint_model.json` and compact `constraint_digest.md`. |
| `scripts/verify_feasible_plans.py` | Audits `/app/output/result.json`: checks >= 3 versioned plans, parameter bounds/steps/allowed sets, coupled constraints, deterministic cost & machine-hour arithmetic (`tol <= 1e-4`), budget/time caps, stopping rules, prospective disclaimer, and `output_contract`. |
| `references/constrained-opt-rules.md` | Search strategy selection (`grid` / `DOE-RSM` / `sequential BO`), stopping rules, Pareto trade-off framing, and conflict escalation templates. |
| `examples/self_test.py` | Self-contained 3-versioned-plan catalysis parameter optimization test verifying exact cost/hour arithmetic AND blocking out-of-bounds temperature, budget overrun, and arithmetic mismatch. |

---

## 4-Step Execution Workflow

### Step 1 — Extract Constraints, Domains & Pricing Contracts (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/opt /app/output
python3 "$SKILL_DIR/scripts/extract_constraints.py" \
  --input-dir /input \
  --out-dir /app/work/opt
```
Read `/app/work/opt/constraint_digest.md` and `references/constrained-opt-rules.md`.

### Step 2 — Design 3 Versioned Candidate Plans & Cost/Time Schedule
Write `/app/output/result.json` with `case_id`, all `output_contract` fields, `candidate_plans` (`v1`, `v2`, `v3` — each containing explicit parameter runs, `search_strategy`, `stopping_criterion`, `reagent_cost`, `booking_hours`, `booking_cost`, `fixed_cost`, `total_cost`, `expected_response_range`, `tradeoff_rationale`), `recommended_plan_id`, `safety_and_expert_signoffs`, `prospective_disclaimer`, `sources`, `status`, and `uncertainty`. Also write a clean human-readable plan summary `/app/output/optimization_plan.md`.

### Step 3 — Run Deterministic Feasibility & Arithmetic Verification (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_feasible_plans.py" \
  --constraints /app/work/opt/constraint_model.json \
  --result /app/output/result.json \
  --report-out /app/work/opt/feasibility_report.json
```

### Step 4 — Reconcile Any Bound, Cap, or Arithmetic Mismatch
Fix every `error` reported in `feasibility_report.json` until `"passed": true` and `"error_count": 0` (or honestly report confirmed `infeasible` constraint conflicts).
