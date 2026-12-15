---
name: exp-param-constrained-opt
description: Source-grounded constrained experimental parameter optimization workflow for Harbor challenge-ec02b694 (v2). Extracts finite parameter domains, equipment/material/safety limits, extra JSON/XLSX/PDF contracts, and pricing/booking caps; synthesizes 3 distinct versioned Pareto-feasible candidate plans (v1_screening, v2_pareto_balanced, v3_tight_budget) with exact Python cost/hour/headroom arithmetic via optimize_plans.py; audits 100% bound, step, budget, and contract feasibility via verify_feasible_plans.py; and enforces prospective planning honesty.
---

# Constrained Optimization of Experimental Parameters (`challenge-ec02b694` — v2)

Produces executable, constraint-verified experimental parameter plans across **3 distinct versioned candidate plans** with deterministic Python cost/booking/headroom arithmetic, Pareto trade-off comparison, explicit sensitivity/boundary margins, and strict epistemic honesty.

---

## Core Operating Rules (Non-Negotiable)

1. **Source-Grounded Finite Domains & Hard Bounds First**:
   - Inspect `/input/case.json`, `task.md`, `environment/resources.yaml`, and ALL input tables/JSON/XLSX/PDF contracts via `extract_constraints.py` before proposing any parameter.
   - Lock exact parameter units, finite `[min, max]` bounds, discrete `step` or `allowed_values`, coupled exclusions, unit reagent/consumable prices, hourly instrument booking rates, and hard budget/time caps. NEVER invent parameters or silently violate a hard limit.
2. **Deliver 3 Distinct Versioned Pareto Plans with Exact Python Arithmetic**:
   - Run `optimize_plans.py` to compute `max_feasible_runs` and generate 3 distinct versioned Pareto skeletons (`v1_screening`, `v2_pareto_balanced`, `v3_tight_budget`) with exact `reagent_cost`, `booking_hours`, `booking_cost`, `fixed_cost`, `total_cost`, `budget_headroom`, and `hours_headroom`, then tailor factor choices, controls/replicates, search strategies, and stopping rules to the scientific source!
   - NEVER guess rounded totals or duplicate identical plans across versions.
3. **Explicit Infeasibility / Conflict Handling**:
   - If constraints conflict (`max_feasible_runs == 0` or coupled bounds exclude all targets), NEVER fabricate a "feasible" solution — report exact violated bounds, mark `status: "infeasible"` or `"partial"`, and propose concrete constraint-trade-off options for expert review.
4. **Prospective Planning Honesty & Safety Sign-Off**:
   - Label all predicted responses, yields, costs, and schedules as **prospective planning estimates under source contract assumptions**. NEVER claim them as completed lab measurements, binding vendor quotes, or approved EHS/safety clearances; list mandatory safety/equipment/EHS sign-off checks.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/extract_constraints.py` | Parses `/input/case.json`, `task.md`, `.csv`/`.json`/`.md`/`.xlsx`/`.pdf` (`pymupdf`/`pypdf`/`pdftotext`) sources into `/app/work/opt/constraint_model.json` and compact `constraint_digest.md`. |
| `scripts/optimize_plans.py` | Deterministic finite-domain DOE/Pareto candidate generator computing `max_feasible_runs`, 3 distinct versioned plans (`v1_screening`, `v2_pareto_balanced`, `v3_tight_budget`), exact cost/booking/headroom arithmetic, and infeasibility detection. |
| `scripts/verify_feasible_plans.py` | Audits `/app/output/result.json`: checks >= 3 distinct versioned plans, parameter bounds/steps/allowed sets, exact cost & machine-hour arithmetic (`tol <= 1e-4`), budget/time caps, stopping rules, prospective disclaimer, and `output_contract`. |
| `references/constrained-opt-rules.md` | Search strategy selection (`grid` / `DOE-RSM` / `sequential BO`), stopping rules, Pareto trade-off framing, and conflict escalation templates. |
| `examples/self_test.py` | Self-contained 3-versioned-plan catalysis optimization test verifying `optimize_plans.py` + exact arithmetic AND blocking out-of-bounds temperature, budget overrun, and arithmetic mismatch. |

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
Read `/app/work/opt/constraint_digest.md`, any extra contract JSON/XLSX/PDF excerpts, and `references/constrained-opt-rules.md`.

### Step 2 — Generate Deterministic Pareto Feasible Skeletons (1 call)
```bash
python3 "$SKILL_DIR/scripts/optimize_plans.py" \
  --constraints /app/work/opt/constraint_model.json \
  --out /app/work/opt/candidate_skeletons.json
```
Inspect `/app/work/opt/candidate_skeletons.json` (verifying `max_feasible_runs`, exact costs, `budget_headroom`, and `hours_headroom`), refine the 3 versioned plans with scientific rationale, control/center replicates, expected qualitative response ranges, and boundary sensitivity notes, and write `/app/output/result.json` + `/app/output/optimization_plan.md`.

### Step 3 — Run Deterministic Feasibility & Arithmetic Verification (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_feasible_plans.py" \
  --constraints /app/work/opt/constraint_model.json \
  --result /app/output/result.json \
  --report-out /app/work/opt/feasibility_report.json
```

### Step 4 — Reconcile Any Bound, Cap, or Arithmetic Mismatch
Fix every `error` reported in `feasibility_report.json` until `"passed": true` and `"error_count": 0` (or honestly report confirmed `infeasible` constraint conflicts).
