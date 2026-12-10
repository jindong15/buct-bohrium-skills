---
name: plotting-g02-diagram-arrow-relayout
description: Directed scientific diagram arrow correction and horizontal/vertical layout reflow workflow for Harbor G02 tasks. Computes cycle-aware topological layer assignments, preserves 100% of nodes/labels/edges during aspect-ratio reflow, routes feedback loops along outer lanes, generates wireframe SVG & edge verification checklists for runtime image-edit/gen models, and validates target orientation and output_contract.
---

# Diagram Arrow Correction & Layout Reflow (`challenge-1233bebf` / G02)

Fixes reversed or misconnected arrows (`->`, `-|`, `<->`, dashed feedback) and cleanly reflows scientific flowcharts, frameworks, and mechanism diagrams between horizontal (`LR`) and vertical (`TB`) orientations without losing a single node, label, or relationship.

---

## Core Rules (Non-Negotiable)

1. **100% Authoritative Edge & Direction Fidelity**:
   - Every edge `(source -> target, relation_type / arrowhead / meaning)` MUST match `/input/case.json` and `task.md`.
   - Explicitly distinguish **activation (`->`, pointed triangle)**, **inhibition (`-|`, flat T-bar)**, **bidirectional (`<->`)**, and **feedback/dashed** edges. Never reverse or guess new biological/chemical mechanisms.
2. **Zero Deletion During Reflow**:
   - When reflowing horizontal -> vertical (`TB`) or vertical -> horizontal (`LR`), preserve EVERY node, label, panel group, and edge. Never delete content to make space.
3. **Uncluttered Routing & Verified Aspect Orientation**:
   - Keep uniform whitespace between layers (`>= 25%` padding), route back-edges/feedback loops around clean outer margins (`right/left` lanes in `TB`, `top/bottom` lanes in `LR`), keep edge labels off crossing lines, and verify final image orientation (`width < height` for `portrait`/`vertical`, `width > height` for `landscape`/`horizontal`).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_case.py` | Extracts nodes, edges, arrow corrections, target orientation (`TB`/`LR`), `output_contract`, and safe `environment/resources.yaml` models. |
| `scripts/plan_topology.py` | Runs cycle-aware longest-path topological layering, separates feedback edges, renders pure-SVG `/app/work/layout_wireframe.svg`, builds `/app/work/edge_checklist.json`, and emits `/app/work/diagram_prompt.txt`. |
| `scripts/validate_output.py` | Validates output diagram existence, header integrity, strict orientation compliance (`width < height` vs `width > height`), 100% edge-ID audit coverage, and `/app/output/result.json` against `output_contract`. |
| `references/diagram-arrow-and-layout-rules.md` | Arrowhead taxonomy, horizontal-to-vertical reflow patterns, feedback loop routing, and edge-by-edge visual audit steps. |
| `examples/self_test.py` | Self-contained 6-node horizontal-to-vertical test with reversed-arrow fix, inhibition `-|` edge, feedback loop, wireframe SVG, and wrong-orientation detection. |

---

## 5-Step Execution Workflow

### Step 1 — Inspect Diagram Spec, Nodes, Edges & Runtime Resources (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/inspect_case.py" \
  --input-dir /input \
  --out /app/work/case_brief.json
```
Read `/app/work/case_brief.json` and `references/diagram-arrow-and-layout-rules.md`.

### Step 2 — Compute Cycle-Aware Layer Topology, Wireframe & Checklist
```bash
python3 "$SKILL_DIR/scripts/plan_topology.py" \
  --brief /app/work/case_brief.json \
  --wireframe-out /app/work/layout_wireframe.svg \
  --checklist-out /app/work/edge_checklist.json \
  --prompt-out /app/work/diagram_prompt.txt
```
Inspect `/app/work/edge_checklist.json` and `/app/work/layout_wireframe.svg` to verify layer coordinates and explicit arrow-fix rules (`FROM -> TO`, corrected reversals, T-bar inhibitions, outer-lane feedback paths).

### Step 3 — Invoke Runtime Image Generation / Editing Model
Call the image model listed in `environment/resources.yaml` with the original diagram image + `/app/work/diagram_prompt.txt` (and aspect ratio matching the target orientation — portrait for `TB`/`vertical`, landscape for `LR`/`horizontal`). Save the output image(s) to `/app/output/` matching `output_contract`.

### Step 4 — Edge-by-Edge Visual Audit (`E1..En`)
Inspect the rendered diagram directly and verify **every single item** in `/app/work/edge_checklist.json`:
1. Confirm tail node & arrowhead tip node (`A -> B`, NOT `B -> A`) for every edge, especially corrected edges and feedback loops.
2. Confirm arrowhead shape (`->` vs `-|` vs `<->`) and line style (`solid` vs `dashed`).
3. Confirm all nodes and text labels are complete, legible, non-overlapping, and aligned with the requested vertical/horizontal layout.
4. If ANY edge is misdirected or labels overlap, regenerate/edit citing the exact failed edge IDs (`E3: A -> B was drawn backward...`) up to 2–3 passes.

### Step 5 — Write Modification Summary, `result.json` & Validate
Write concise modification notes + `/app/output/result.json` containing `case_id`, all `output_contract` fields, verified edge checklist (`E1..En`), `evidence`, `status`, and `uncertainties`. Run:
```bash
python3 "$SKILL_DIR/scripts/validate_output.py" \
  --brief /app/work/case_brief.json \
  --checklist /app/work/edge_checklist.json \
  --output-dir /app/output \
  --report-out /app/work/validation_report.json
```
Confirm `"passed": true` and `"error_count": 0`.
