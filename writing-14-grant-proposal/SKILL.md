---
name: grant-proposal-writer
description: Evidence-anchored grant proposal drafting and 7-element consistency workflow (立项依据, 科学问题, 研究目标, 创新点, 技术路线, 研究基础与可行性, 考核指标/计划). Auto-ingests /input/case.json and organizer-workorder.json, enforces 1-to-1 alignment across Objectives -> Contents -> Technical Route -> Deliverables, rejects unverifiable hype ('首次'/'国际领先'/'填补空白'), separates external literature from missing applicant evidence and completed vs proposed work, and validates Harbor output_contract.
---

# Grant Proposal Writing Skill (Writing 14)

Solves the four core grant-writing failures (**立得住 · 说得准 · 对得上 · 查得到**) with deterministic 7-element alignment and strict applicant-evidence honesty.

---

## Core Operating Rules (Non-Negotiable)

1. **Read `case.json` AND `organizer-workorder.json` First**: Run `grant_proposal_toolkit.py --mode inspect` to capture all funding/writing constraints, 7-element requirements, reference papers, and `output_contract` keys into compact `grant_digest.md`.
2. **Strict Ownership & Status Separation (查得到)**:
   - **External Literature vs. Applicant Evidence**: Input papers belong to their external authors unless explicitly attributed to the applicant. NEVER fabricate applicant preliminary data, past grants, lab equipment, or team CVs — explicitly record missing applicant evidence in `missing_applicant_evidence[]` and `uncertainty[]`.
   - **Completed vs. Proposed**: Clearly tag every item as `[已完成 / External Prior Work]` vs `[拟开展 / Proposed]` — never blur proposed plans into achieved results.
3. **1-to-1 Alignment Across All 7 Elements (对得上)**: Every Objective (`G1..Gn`) MUST map 1-to-1 to a Research Content (`C1..Cn`), Technical Route step (`R1..Rn` with inputs/outputs/fallback), and Verifiable Deliverable/Metric (`M1..Mn`). Never output 3 objectives, 2 routes, and unrelated metrics.
4. **Evidence-Grounded Innovation — Zero Empty Slogans (立得住 / 说得准)**: Ground innovation in concrete differences vs specific cited prior works; NEVER use unverifiable promotional clichés (`首次`, `国际领先`, `填补国内外空白`, `world-first`, `groundbreaking`).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/grant_proposal_toolkit.py` | `--mode inspect` (parses `/input/case.json`, `organizer-workorder.json`, refs, and corpus into `grant_index.json` + compact `grant_digest.md`); `--mode verify` (audits 7-element coverage, 1-to-1 Objective↔Route↔Metric alignment, bans empty hype clichés, checks `completed` vs `proposed` & `missing_applicant_evidence` honesty, and validates Harbor `output_contract`). | Python 3.8+ stdlib |
| `references/grant_seven_elements_spec.md` | 7-element mapping table, forbidden hype list, and external-vs-applicant attribution rules. | Reference |
| `examples/self_test.py` | Zero-dependency test verifying `organizer-workorder.json` ingestion, 7-element alignment pass, and rejection of hype clichés, broken Goal↔Metric mapping, or missing contract keys. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Inspect Case, Workorder & Source Corpus (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/grant /app/output
python3 "$SKILL_DIR/scripts/grant_proposal_toolkit.py" \
  --mode inspect \
  --input-dir /input \
  --out-dir /app/work/grant
```
Read `/app/work/grant/grant_digest.md` first.

### Step 2 — Draft Proposal Sections & 7-Element Alignment Matrix
1. Write editable proposal sections to `/app/output/grant_proposal.md`.
2. Save `/app/work/grant/grant_bundle.json`:
   - `proposal_text`
   - `seven_elements`: `{rationale, scientific_questions, objectives, innovations, technical_route, foundation_feasibility, deliverables_schedule}`
   - `alignment_matrix[]`: `[{goal_id, objective, content, route_step, fallback_plan, metric, status_tag}]`
   - `missing_applicant_evidence[]`
3. Write `/app/output/result.json` with `case_id`, ALL `output_contract` fields, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Deterministic 7-Element & Anti-Hype Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/grant_proposal_toolkit.py" \
  --mode verify \
  --index /app/work/grant/grant_index.json \
  --bundle /app/work/grant/grant_bundle.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/grant/verify_report.json
```
Fix every reported error until `passed: true` and `error_count: 0`.
