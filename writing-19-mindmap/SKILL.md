---
name: scientific-mindmap-builder
description: Evidence-anchored scientific mind-map authoring and compilation workflow (papers, reviews, research plans, meeting minutes, and knowledge taxonomies). Enforces single-root balanced hierarchy, duplicate-node & dangling-edge prevention, typed cross-links (supports/contrasts/depends_on/causes/contradicts), explicit fact/summary/inference epistemic tagging with source anchors, multi-format editable exports (Markdown/Markmap, Mermaid, OPML XML, clean SVG/PNG visual preview), and Harbor output_contract validation.
---

# Scientific Mind Map Builder Skill (Writing 19)

Transforms dense scientific documents into clean, editable, evidence-grounded mind maps (**抓得准 · 理得清 · 连得对 · 证据可追溯 · 实际有用**) with deterministic multi-format compilation (Markmap `.md`, Mermaid `.mmd`, `.opml`, and visual `.svg`/`.png` preview).

---

## Core Operating Rules (Non-Negotiable)

1. **Index Materials & Contract First**: Read `/input/task.md` and `/input/case.json`, then run `mindmap_toolkit.py --mode inspect` to capture source sections, entities, milestones/tasks, and `output_contract` keys into compact `mindmap_digest.md`.
2. **Clean Balanced Hierarchy (抓得准 / 理得清)**: Use ONE clear root node, 3–7 coherent Level-1 branches, consistent sibling granularity, zero duplicate node IDs/labels, and depth `<= 5` to prevent unreadable node explosion.
3. **Typed Grounded Relations (连得对)**: Every cross-branch edge MUST carry a valid relation type (`supports`, `contradicts`, `depends_on`, `causes`, `contrasts`, `cites`, `temporal_next`) and NEVER invent unsupported causal links.
4. **Traceable Evidence & Epistemic Tags (证据可追溯)**: Every key node MUST record `epistemic_type` (`fact` | `summary` | `inference`) and `source_anchor` (`file / page / section / paragraph_id`).
5. **Multi-Format Editable + Visual Delivery (实际有用)**: Run `--mode compile-and-verify` to export editable `/app/output/mindmap.md` (Markmap/Markdown), `/app/output/mindmap.mmd` (Mermaid), `/app/output/mindmap.opml` (XMind/FreeMind importable XML), and `/app/output/mindmap_preview.svg` (plus `.png` if Pillow is installed) in ONE command!

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/mindmap_toolkit.py` | `--mode inspect` (extracts source structure/headings/key units into `mindmap_digest.md`); `--mode compile-and-verify` (validates single-root tree, zero duplicate IDs/cycles/dangling edges, evidence anchors & epistemic tags, Harbor `output_contract`, AND compiles `.md`, `.mmd`, `.opml`, and visual `.svg` preview). | Python 3.8+ stdlib |
| `references/mindmap_schema_and_relations.md` | JSON node/edge schema, allowed cross-link relations, and visual readability limits. | Reference |
| `examples/self_test.py` | Zero-dependency test verifying inspection, multi-format compilation (`.md`/`.mmd`/`.opml`/`.svg`), and rejection of duplicate IDs, dangling cross-edges, or missing anchors. | Python 3.8+ stdlib |
| `examples/minimal_example.md` | Minimal illustrative workflow and example output. | Example |

---

## Fast 3-Step Workflow

### Step 1 — Inspect Source Material & Outline (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/mindmap /app/output
python3 "$SKILL_DIR/scripts/mindmap_toolkit.py" \
  --mode inspect \
  --input-dir /input \
  --out-dir /app/work/mindmap
```
Read `/app/work/mindmap/mindmap_digest.md` first.

### Step 2 — Author Grounded Mind Map JSON (`/app/work/mindmap/mindmap.json`)
Construct `mindmap.json` with:
- `title`, `root_id`
- `nodes[]`: `{id, parent_id (null for root), label, category, epistemic_type ("fact"|"summary"|"inference"), source_anchor, note}`
- `cross_links[]`: `{from_id, to_id, relation, evidence_anchor}`
Write `/app/output/result.json` populating ALL `output_contract` keys + `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.

### Step 3 — Compile Editable Artifacts, Visual Preview & Verify Contract (1 call)
```bash
python3 "$SKILL_DIR/scripts/mindmap_toolkit.py" \
  --mode compile-and-verify \
  --mindmap /app/work/mindmap/mindmap.json \
  --export-dir /app/output \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/mindmap/verify_report.json
```
Resolve any reported errors until `passed: true` and `error_count: 0`.
