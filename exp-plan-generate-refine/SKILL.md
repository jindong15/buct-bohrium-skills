---
name: exp-plan-generate-refine
description: Source-grounded experimental plan generation and iterative refinement Skill (challenge-cf1995b5). Extracts explicit organizer prospective resource/price/booking contracts and finite parameter domains, generates and compares 3 versioned candidate plans covering all 6 mandatory experimental elements (hypotheses/variables, controls, equipment/materials, time/cost arithmetic, parameter ranges, risks/fallbacks), and verifies exact budget/schedule/domain feasibility without fabricating lab execution or approvals.
---

# Experimental Plan Generation & Iterative Refinement (`exp-plan-generate-refine`)

Convert research objectives, scientific source materials, and explicit organizer prospective resource/price/booking contracts into **3 versioned, quantitatively audited candidate experimental plans** (`v1_baseline`, `v2_resource_refined`, `v3_risk_hardened`) ready for scheduling and peer review.

## Hard Guardrails
1. **Strict Source & Contract Grounding**: Read `/input/case.json`, `/input/task.md`, and all attached scientific sources / pricing / booking contracts before generating any plan. Never invent equipment models, reagent prices, vendor quotes, or unstated parameter bounds.
2. **Prospective Planning Honesty**: Clearly state that all generated plans, costs, and schedules are **prospective planning scenarios derived from the provided organizer contracts**—never claim they represent completed laboratory runs, binding vendor quotes, institutional safety/ethics approvals, or measured future experimental responses.
3. **Cover All 6 Mandatory Experimental Elements**:
   - **Hypotheses & Operationalized Variables** (IV, DV, confounders, measurement method, units, acceptance criteria)
   - **Controls** (blank/negative, positive, baseline/dose gradient, explicitly stating which confounder each control rules out)
   - **Equipment & Materials** (bound to source/contract specs, replaceable vs non-replaceable items)
   - **Exact Time & Cost Arithmetic** (step duration, parallelism/critical path, sample count, unit-price × quantity cost breakdown verified against budget & booking caps)
   - **Finite Parameter Ranges** (strictly within declared finite domains with provenance and out-of-range remediation)
   - **Risks, Failure Modes & Human Confirmation Gates** (stop-loss triggers, fallback paths, explicit safety/ethics/availability sign-off checklist)
4. **3 Versioned Candidate Plans with Explicit Diff & Trade-off Table**: Always emit 3 distinct, versioned candidate plans (`v1`, `v2`, `v3`) showing exact arithmetic deltas in cost, time, coverage, and risk mitigation.

## Mandatory 3-Step Execution Workflow

### Step 1: Extract Scientific Sources, Finite Parameter Domains & Resource Contracts
```bash
python3 /skills/weekly-skill/scripts/inspect_plan_case.py \
  --input-dir /input \
  --out-dir /app/work/plan
```
Writes `/app/work/plan/plan_context.json` and `/app/work/plan/plan_digest.md`.

### Step 2: Build & Arithmetic-Check 3 Versioned Candidate Plans
```bash
python3 /skills/weekly-skill/scripts/generate_versioned_plans.py \
  --context /app/work/plan/plan_context.json \
  --out-dir /app/output
```
Emits `/app/output/versioned_plans.json`, `/app/output/experimental_plan_report.md`, and `/app/output/result.json` with exact arithmetic, 6-element structured matrices, version-to-version diff rationale, and explicit human-confirmation gates.

### Step 3: Independent Arithmetic, Domain & Contract Verification
```bash
python3 /skills/weekly-skill/scripts/verify_versioned_plans.py \
  --context /app/work/plan/plan_context.json \
  --plans /app/output/versioned_plans.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-audit /app/work/plan/plan_audit.json
```
Exit code `0` confirms: `>= 3` distinct versioned plans, 100% finite-domain compliance, exact cost/time arithmetic within declared budgets, all 6 required elements populated, honest prospective-planning disclaimers (no fabricated approvals/results), and Harbor `output_contract` compliance.

## Resources
- 6-element experimental design checklist & arithmetic rules: `references/plan-design-rules.md`
- Scripts: `scripts/inspect_plan_case.py`, `scripts/generate_versioned_plans.py`, `scripts/verify_versioned_plans.py`
- Self-test: `examples/self_test.py`
