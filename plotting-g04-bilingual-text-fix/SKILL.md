---
name: plotting-g04-bilingual-text-fix
description: Scientific figure text correction and English/Chinese/bilingual typography workflow for Harbor G04 tasks. Inspects case.json, task.md, and environment/resources.yaml to lock exact replacement text, scientific units/symbols, target language version, balanced line wrapping, and non-target figure invariance, then guides runtime image-edit/gen execution and validates output artifacts and result.json against output_contract.
---

# Scientific Figure Text Correction & Bilingual Layout (`challenge-f2630d48` / G04)

Corrects misspelled labels, missing Greek letters/subscripts/units, expanded long labels, and English/Chinese/bilingual typography in scientific figures while keeping every non-target shape, color, arrow, and scientific relationship intact.

---

## Core Rules (Non-Negotiable)

1. **Strict Language Version Lock (`zh` / `en` / `bilingual`)**:
   - Output ONLY the exact language version specified by `/input/case.json` and `task.md`.
   - NEVER translate an English figure into Chinese just because `task.md` or user instructions are written in Chinese; NEVER emit unrequested extra language versions.
2. **Zero-Truncation Scientific Accuracy**:
   - Preserve every character, digit, decimal, scientific unit (`μM`, `mg/kg`, `cm⁻¹`, `°C`, `%`), Greek symbol (`α`, `β`, `γ`, `Δ`, `λ`, `μ`), subscript/superscript, and qualifier verbatim from the given replacement text or EN/ZH glossary.
   - NEVER delete scientific qualifiers or abbreviations to force text into a tight box — adjust line wrapping (`30–60%` max line balance), step down font size consistently within hierarchy, widen/shift the label box slightly along a clean margin, or use a clean short leader line without crossing graphics.
3. **Non-Target Invariance**:
   - Do NOT alter curves, molecules, cells, arrows, color coding, panel geometry, or non-target labels.
4. **Runtime Resource Discovery & Honest Verification**:
   - Inspect `/input/case.json`, `task.md`, and `environment/resources.yaml` (or sibling config) first to locate exact image paths, `output_contract`, and the runtime image-generation/editing model (never print or copy credentials).
   - Deliver real generated image files + label verification record + `/app/output/result.json` matching every mandatory field in `output_contract`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_case.py` | Stdlib-only Harbor parser reading `/input/case.json`, `task.md`, `environment/resources.yaml`, and PNG/JPEG/SVG dimensions to produce `/app/work/case_brief.json` (never dumps secret values). |
| `scripts/build_edit_plan.py` | Generates `/app/work/edit_plan.json` and `/app/work/edit_prompt.txt` with character/symbol lock tokens, smart scientific line-wrap suggestions (never splitting numbers+units), font-hierarchy guidance, and strict non-target preservation blocks. |
| `scripts/audit_text_edit.py` | Verifies generated image integrity, dimension parity, optional PIL pixel-drift metrics, label checklist completeness (language mode + zero dropped qualifiers/symbols), and `/app/output/result.json` against `output_contract`. |
| `references/typography-and-symbol-rules.md` | Rules for bilingual line pairing, scientific notation, CJK/Latin mixed spacing, overlap avoidance, and visual QA loop. |
| `examples/self_test.py` | Self-contained `tempfile` verification testing English, Chinese, and bilingual cases plus intentional missing-qualifier and wrong-language failure detection. |

---

## 5-Step Execution Workflow

### Step 1 — Inspect Case Inputs & Runtime Resources (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/inspect_case.py" \
  --input-dir /input \
  --out /app/work/case_brief.json
```
Read `/app/work/case_brief.json` and `references/typography-and-symbol-rules.md`. Confirm exact `case_id`, `language_mode`, `source_images`, `label_edits`, `font_requirements`, available image-edit resources, and `output_contract`.

### Step 2 — Build Locked Typography & Symbol Edit Plan
```bash
python3 "$SKILL_DIR/scripts/build_edit_plan.py" \
  --brief /app/work/case_brief.json \
  --plan-out /app/work/edit_plan.json \
  --prompt-out /app/work/edit_prompt.txt
```
Inspect `/app/work/edit_plan.json` to verify every target label's exact source text, exact target string(s), required symbols/units, and line-wrap layout.

### Step 3 — Execute Runtime Image Edit / Generation
Using the image-editing / image-generation resource discovered in `environment/resources.yaml` (documented in `case_brief.json`), pass the original source image together with `/app/work/edit_prompt.txt` (preserving original aspect ratio and resolution). Save outputs to `/app/output/` using the exact filenames specified by `output_contract`.

### Step 4 — Visual Inspection & Targeted Repair Loop
Inspect the generated output image directly AND run image integrity checks:
1. Check every label character-by-character against `edit_plan.json` (`spelling`, `units`, `subscripts`, `Greek letters`, `EN/ZH pairing`), inspecting `/app/work/diff_zoom.png` when generated with `--zoom-out /app/work/diff_zoom.png`.
2. Check `pil_drift.changed_pixel_ratio` in `/app/work/audit_report.json`: if `> 0.18` on a localized text-edit task, non-target artwork drifted — re-run from the clean source image.
2. Verify language mode matches `case_brief.json` (`en` has zero unrequested Chinese; `zh` uses exact provided Chinese terms; `bilingual` pairs EN+ZH consistently without collision).
3. Verify zero overlapping glyphs, clipping at canvas margins, or obscured arrows/nodes, and confirm non-target artwork remained unchanged.
4. If ANY defect is found, refine the prompt naming ONLY the defective label(s) and re-run on the clean source (or clean intermediate if all other labels already passed), up to 2–3 iterations. (If an image-gen model persistently corrupts a critical Greek symbol or formula, apply a clean local raster patch overlay matching background & font style rather than leaving an unreadable typo.)

### Step 5 — Emit Label Audit Report, `result.json` & Validate Contract
Write `/app/output/result.json` containing `case_id`, all `output_contract` mandatory fields, label verification status (`original -> corrected -> verified`), `evidence`, `status`, and `uncertainties`, plus any required human-readable verification table. Then run:
```bash
python3 "$SKILL_DIR/scripts/audit_text_edit.py" \
  --brief /app/work/case_brief.json \
  --plan /app/work/edit_plan.json \
  --output-dir /app/output \
  --report-out /app/work/audit_report.json
```
Ensure `"passed": true` and `"error_count": 0` before finishing.
