---
name: research-proposal-planner
description: Structured thesis proposal and research plan authoring workflow enforcing 7-element completeness (background/gap, falsifiable research questions, measurable objectives, technical route, milestone schedule within budget/duration constraints, categorized risk-trigger-fallback register, and expected deliverables), deterministic schedule-feasibility & dependency-DAG verification, zero hallucinated citations, and Harbor output_contract validation.
---

# Thesis Proposal & Research Plan Skill (Writing 15)

Produces feasible, advisor-ready thesis proposals and research plans (**立得住 · 对得上 · 排得开 · 说得清**) with mathematical schedule/budget bounds checking and structured risk triggers.

---

## Core Operating Rules (Non-Negotiable)

1. **Extract Constraints & Contract First**: Read `/input/task.md` and `/input/case.json`, then run `proposal_planner_toolkit.py --mode inspect`. Check duration (`total_months`), budget/resource limits, literature inputs, and `output_contract` keys in `proposal_digest.md`.
2. **Known -> Unknown -> Falsifiable Questions (立得住)**: Distill background into a concrete research gap and 1–3 falsifiable questions (`Q1..Qn`) with explicit pass/fail validation criteria (metric, sample, baseline, timepoint).
3. **1-to-1 Question -> Objective -> Route -> Deliverable Mapping (对得上)**: Every question maps to an objective, step-by-step route (with inputs/outputs), validation method, and expected outcome.
4. **Feasible Schedule & Acyclic Dependencies (排得开)**: Map all milestones (`start_month`, `end_month`, `depends_on[]`) strictly within the given project duration (`1 <= start <= end <= total_months`), identify the critical path, and flag impossible timelines honestly in `uncertainty[]`.
5. **Actionable Risk Register (说得清)**: Classify risks across `data`, `methodology`, `schedule`, and `ethics_compliance`; EVERY risk MUST specify `trigger_signal`, `impact`, `fallback_plan`, and `decision_point`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/proposal_planner_toolkit.py` | `--mode inspect` (extracts duration/budget constraints, refs, and `output_contract` keys into `proposal_index.json` + `proposal_digest.md`); `--mode verify` (validates 7-element coverage, schedule duration bounds, dependency DAG cycle check, risk-trigger-fallback completeness, zero hallucinated citations, and Harbor `output_contract`). | Python 3.8+ stdlib |
| `references/proposal_plan_and_risk_spec.md` | 7-element checklist, milestone/critical-path schema, and 4-category risk register format. | Reference |
| `examples/self_test.py` | Zero-dependency test verifying constraint extraction, schedule/DAG pass, and rejection of over-duration schedules, cyclic dependencies, or risks missing fallback plans. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Inspect Guidelines, Constraints & Corpus (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/proposal /app/output
python3 "$SKILL_DIR/scripts/proposal_planner_toolkit.py" \
  --mode inspect \
  --input-dir /input \
  --out-dir /app/work/proposal
```
Read `/app/work/proposal/proposal_digest.md` first.

### Step 2 — Author Proposal, Milestone Schedule & Risk Register
1. Write the editable proposal to `/app/output/research_proposal.md`.
2. Save `/app/work/proposal/proposal_bundle.json`:
   - `proposal_text`, `max_duration_months`
   - `research_questions[]`, `objectives[]`, `technical_route[]`, `expected_deliverables[]`
   - `milestones[]`: `[{id, title, start_month, end_month, depends_on[], deliverable}]`
   - `risk_register[]`: `[{category, risk, trigger_signal, impact, fallback_plan, decision_point}]`
3. Write `/app/output/result.json` with `case_id`, ALL `output_contract` keys, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic Schedule, Risk & Contract Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/proposal_planner_toolkit.py" \
  --mode verify \
  --index /app/work/proposal/proposal_index.json \
  --bundle /app/work/proposal/proposal_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/proposal/verify_report.json
```
Fix every reported error until `passed: true` and `error_count: 0`.
