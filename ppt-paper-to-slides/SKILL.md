---
name: ppt-paper-to-slides
description: Evidence-mapped, template-preserving academic presentation workflow converting scientific papers into editable .pptx decks with slide-level figure/table/metric traceability, overflow and font-size checks, non-repetitive speaker notes, rendered PDF/PNG inspection support, and deterministic Harbor output_contract verification.
---

# Paper to Academic PPT (`ppt-c7b80f0d`)

Transforms continuous scientific papers into **slide-by-slide claim-driven presentations** mapped to actual template masters/layouts, with **100% verifiable paper anchors**, **non-repetitive speaker notes**, and **editable `.pptx` + visual preview validation**.

---

## Core Operating Rules (Non-Negotiable)

1. **Contract, Audience & Template First**: Read `/input/case.json`, `/input/task.md`, paper inputs, and any `.pptx` template / starting deck. Lock slide count limit, target audience, talk duration, and required `output_contract` fields.
2. **Never Fabricate Figures, Schematics, or Numbers**: Every chart, table, and metric referenced on a slide MUST exist in `/app/work/ppt/paper_registry.json`. Never present a conceptual schematic as experimental data or modify units silently.
3. **Preserve Provided Template Masters & Layouts**: Populate existing placeholders (`Layout` / `Master` / theme fonts & footers) rather than overwriting slide masters or shrinking text below readable thresholds (`>= 14 pt`).
4. **Speaker Notes != Copy-Pasted Bullets**: Every slide MUST carry concise spoken delivery notes (transitions, emphasis, Q&A backup evidence) distinct from slide bullet strings.
5. **Render & Report Honestly**: Attempt real PDF/PNG preview rendering (via LibreOffice / `pymupdf` / `pdftoppm` if installed); log missing renderers or unextracted image formulas honestly in `uncertainty` rather than fabricating previews.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/extract_paper_storyline.py` | Extracts paper sections, problem/gap/method/results/limitations, builds verbatim Fig/Table/Metric registry, inspects `.pptx` template/starting deck placeholders, and writes compact `storyline_digest.md` (`<= 3 KB`). | Python 3.8+ stdlib (+ optional `pymupdf`, `python-pptx`) |
| `scripts/build_and_verify_deck.py` | Builds/updates editable `.pptx` from `slide_plan.json` + template (via `python-pptx` or clean OOXML fallback), verifies Fig/Table provenance, overflow & speaker-note distinctiveness, renders PDF/PNG if tools installed, and checks `result.json`. | Python 3.8+ stdlib (+ optional `python-pptx`, `soffice`) |
| `references/academic_ppt_spec.md` | Slide narrative arc, placeholder/density limits, evidence mapping schema, and visual QA rules. | Reference |
| `examples/self_test.py` | Zero-dependency end-to-end test suite (paper + OOXML `.pptx` template -> registry -> build/validate `.pptx` + fabricated-figure blocking). | Python 3.8+ stdlib |

---

## Fast 3-Step Workflow

### Step 1 — Extract Storyline, Registry & Template Spec (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/ppt /app/output
python3 "$SKILL_DIR/scripts/extract_paper_storyline.py" \
  --input-dir /input \
  --out-dir /app/work/ppt
```
Read `/app/work/ppt/storyline_digest.md` (`<= 3 KB`) first, checking slide count, layout indices, and registered Figure/Table IDs.

### Step 2 — Author Slide Plan & Initial `/app/output/result.json`
Write `/app/work/ppt/slide_plan.json` defining each slide's `slide_no`, `layout_name`/`layout_index`, `claim_title`, concise `bullets[]` (`<= 4` short phrases, `<= 16` words each), `figure_table_refs[]`, `speaker_notes` (distinct narrative cues), and `paper_anchors[]`, plus `/app/output/result.json` (`case_id`, all `output_contract` fields, `slide_evidence_map[]`, `status`, `sources`, `uncertainty`, `change_records`).

### Step 3 — Build Editable `.pptx`, Audit & Validate Contract (1 call)
```bash
python3 "$SKILL_DIR/scripts/build_and_verify_deck.py" \
  --registry /app/work/ppt/paper_registry.json \
  --plan /app/work/ppt/slide_plan.json \
  --out-pptx /app/output/presentation.pptx \
  --result /app/output/result.json \
  --case /input/case.json \
  --out-report /app/work/ppt/ppt_validation.json
```
Fix all errors (nonexistent Figure refs, bullet overflow, duplicate speaker notes, missing contract fields) until `passed: true` and `error_count: 0`.
