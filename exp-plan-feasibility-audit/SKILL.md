---
name: exp-plan-feasibility-audit
description: Source-grounded versioned experimental plan feasibility assessment Skill (challenge-2e2c5820). Audits 3 versioned candidate plans against explicit organizer prospective resource/price/booking contracts across all 7 constraint categories (hypotheses/variables, controls, 4-state equipment/materials, exact time/cost arithmetic, finite parameter ranges, risks/fallbacks, ethics/safety), never treating missing plan details as satisfied, and emits actionable feasible/conditionally_feasible/infeasible verdicts.
---

# Experimental Plan Feasibility Assessment (`exp-plan-feasibility-audit`)

Perform reproducible, clause-anchored feasibility reviews across **all 7 experimental constraint categories** for versioned candidate plans grounded in real scientific sources and explicit organizer prospective resource/price/booking contracts.

## Hard Guardrails
1. **Never Treat Omitted Information as Satisfied**: If a candidate plan omits a required control, equipment spec, reagent lead time, sample source, parameter tolerance, or ethics/safety clearance, grade that check explicitly as `missing_info` or `fail`—NEVER assume it is met.
2. **Audit All 7 Mandatory Constraint Categories Per Plan Version**:
   - `hypotheses_and_variables`
   - `controls`
   - `equipment_and_materials` (explicit 4-state readiness classification: `available` / `outsourceable` / `needs_procurement` / `unavailable`)
   - `time_and_cost_arithmetic` (exact recomputation of instrument hours, sample costs, lead times vs budget/schedule caps)
   - `parameter_ranges` (every setting checked against declared finite domains)
   - `risks_and_fallbacks` (failure modes, stop-loss triggers, degraded fallback paths)
   - `ethics_and_safety` (biosafety/animal/human/hazmat triggers, required approval body, lead-time impact)
3. **Actionable, Non-Vague Verdicts**: Classify every versioned candidate plan strictly as `feasible`, `conditionally_feasible` (listing exact numbered prerequisite conditions to unlock execution), or `infeasible` (listing exact arithmetic/domain/resource blockers).
4. **Prospective Planning Honesty**: Clearly note that feasibility reviews evaluate organizer prospective planning scenarios and do NOT constitute institutional IRB/IACUC/EHS approvals, live facility reservations, binding vendor quotes, or measured lab outcomes.

## Mandatory 3-Step Execution Workflow

### Step 1: Extract Candidate Plans, Resource/Booking Contracts & Finite Domains
```bash
python3 /skills/weekly-skill/scripts/inspect_feasibility_case.py \
  --input-dir /input \
  --out-dir /app/work/feas
```
Writes `/app/work/feas/feasibility_context.json` and `/app/work/feas/feasibility_digest.md`.

### Step 2: Execute 7-Category Feasibility Review Across All Plan Versions
```bash
python3 /skills/weekly-skill/scripts/assess_plan_feasibility.py \
  --context /app/work/feas/feasibility_context.json \
  --out-dir /app/output
```
Emits `/app/output/feasibility_matrix.json`, `/app/output/feasibility_review_report.md`, and `/app/output/result.json`.

### Step 3: Independent Completeness & Anti-Rubber-Stamp Audit
```bash
python3 /skills/weekly-skill/scripts/audit_feasibility_review.py \
  --context /app/work/feas/feasibility_context.json \
  --matrix /app/output/feasibility_matrix.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-audit /app/work/feas/review_audit.json
```
Exit code `0` confirms: all versioned candidate plans reviewed, all 7 categories scored per plan, zero rubber-stamping (no `feasible` verdict when arithmetic/domain/missing-info blockers exist), explicit numbered conditions for `conditionally_feasible` verdicts, honest prospective-planning disclaimers, and Harbor `output_contract` compliance.

## Resources
- 7-category checklist & 4-state resource rules: `references/feasibility-rubric-rules.md`
- Scripts: `scripts/inspect_feasibility_case.py`, `scripts/assess_plan_feasibility.py`, `scripts/audit_feasibility_review.py`
- Self-test: `examples/self_test.py`
