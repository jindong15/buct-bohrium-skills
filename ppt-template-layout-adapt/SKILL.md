---
name: ppt-template-layout-adapt
description: Faithful academic PPT template master/layout inheritance and deck-wide batch layout consistency auditor for Harbor ppt-710fbc72 tasks. Extracts exact slide dimensions, theme fonts, theme palette, and slideLayout placeholder bounding boxes, preserves template inheritance across ALL slides (not just slides 1-3), locks image aspect ratios (<= 5% distortion), audits OOXML canvas overflow and font hierarchy collapse, attempts PDF/PNG export parity checks, and validates output_contract.
---

# Academic Presentation Template & Layout Adaptation (`ppt-710fbc72`)

Adapts research papers or existing draft decks to an organization's `.pptx` template masters and layouts with **100% deck-wide consistency**, **zero canvas overflow**, **aspect-ratio-locked charts/figures**, and **OOXML-verified font & layout inheritance**.

---

## Core Operating Rules (Non-Negotiable)

1. **Authentic Template Master & Layout Adoption**:
   - Inspect `/input/case.json`, `task.md`, `environment/resources.yaml`, and the actual template `.pptx` via `inspect_template.py` FIRST. Map every slide role (`cover`, `agenda`, `content`, `two_column`, `figure_focus`, `conclusion`) to genuine `slideLayout` indices and placeholders instead of dumping raw paragraphs onto blank rectangles.
2. **Apply Rules Uniformly Across ALL Slides**:
   - Never polish only slides 1–3 while leaving later slides unadapted. Every slide (`1..N`) MUST preserve master footers, margins, title position, font family, and typography scale (`title >= 22 pt`, `body >= 14 pt`; never crush font `< 12 pt` to squeeze raw paragraphs).
3. **Zero Stretching on Figures & Zero Bounding-Box Overflow**:
   - Compute aspect-ratio-preserving `(cx, cy)` boxes whenever embedding images/charts (`|render_ratio - natural_ratio| / natural_ratio <= 5%`). Never allow any shape's `x + cx > slide_width` or `y + cy > slide_height`.
4. **Source Provenance & Export Parity**:
   - Keep text, numbers, captions, and Figure/Table IDs faithful to source materials; attempt real `soffice` PDF/PNG export when installed and log missing renderers or font-substitution risks honestly in `uncertainty`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_template.py` | Pure stdlib (+ optional `python-pptx`/`pymupdf`) analyzer extracting exact template slide dimensions, `majorFont`/`minorFont`, theme colors, `slideLayout` names & placeholder bounding boxes, plus paper content into `/app/work/ppt/template_profile.json` and `template_digest.md`. |
| `scripts/adapt_and_audit_deck.py` | Builds/adapts `.pptx` preserving template layouts (`python-pptx` when installed, valid OOXML fallback otherwise), then audits the generated `.pptx` zip directly for `slideLayout` links, shape canvas overflow, font-size collapse/consistency, image aspect-ratio distortion, real `soffice` PDF render check, and `result.json` `output_contract`. |
| `references/template-adaptation-spec.md` | Role-to-layout mapping guide, font hierarchy & CJK/Latin pairing rules, aspect-fit math, and batch QA checklist. |
| `examples/self_test.py` | Self-contained `tempfile` suite verifying clean template adaptation AND intentional catching of canvas overflow, stretched image aspect ratio (`> 5%`), and crushed body font (`< 12 pt`). |

---

## 4-Step Execution Workflow

### Step 1 — Profile Template Masters, Layouts & Inputs (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/ppt /app/output
python3 "$SKILL_DIR/scripts/inspect_template.py" \
  --input-dir /input \
  --out-dir /app/work/ppt
```
Read `/app/work/ppt/template_digest.md` and `references/template-adaptation-spec.md`.

### Step 2 — Map Slides to Template Layouts & Author `adapt_plan.json`
Write `/app/work/ppt/adapt_plan.json` assigning every slide (`1..N`) an explicit `layout_index`, concise `claim_title`, summarized `bullets[]` fitting placeholder bounds, `speaker_notes`, and verified `figure_refs[]`, plus `/app/output/result.json` (`case_id`, all `output_contract` fields, `layout_mapping`, `batch_consistency`, `status`, `sources`, `uncertainty`).

### Step 3 — Adapt `.pptx` & Run OOXML Batch Consistency Audit (1 call)
```bash
python3 "$SKILL_DIR/scripts/adapt_and_audit_deck.py" \
  --profile /app/work/ppt/template_profile.json \
  --plan /app/work/ppt/adapt_plan.json \
  --out-pptx /app/output/adapted_presentation.pptx \
  --result /app/output/result.json \
  --report-out /app/work/ppt/layout_audit.json
```

### Step 4 — Fix Any Layout/Overflow/Ratio Violations Before Delivery
Resolve all OOXML layout audit errors (`passed: true`, `error_count: 0`), inspect PDF/PNG preview when rendered, and confirm zero font-collapse or stretched figures across every slide.
