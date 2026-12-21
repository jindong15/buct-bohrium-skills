---
name: plotting-g04-bilingual-text-fix
description: Scientific figure text correction and English/Chinese/bilingual typography workflow for Harbor G04 tasks (challenge-f2630d48, v2). Locks exact language version (prioritizing explicit target-only rules over bilingual glossary mentions), detects bilingual_order, locks expanded Unicode scientific symbols & units (µ/μ, ℃, Å, MPa, kg/m³, mA/cm², cm⁻¹), computes CJK+Latin balanced line wrapping, generates surgical non-target-invariant image-edit prompts, builds a Source|Output|Diff Overlay PNG, audits SVG/raster integrity & drift bounds & single-language file hygiene, emits label_verification_report.md, and validates result.json against output_contract.
---

# Scientific Figure Text Correction & Bilingual Layout (`challenge-f2630d48` / G04 — v2)

Corrects misspelled labels, missing Greek letters/subscripts/units, expanded long labels, and English/Chinese/bilingual typography in scientific figures while keeping every non-target shape, color, arrow, and scientific relationship strictly unchanged.

---

## Core Rules (Non-Negotiable)

1. **Strict Language Version Lock (`en` / `zh` / `bilingual`)**:
   - Output ONLY the exact language version specified by `/input/case.json` and `task.md`.
   - Explicit target-only rules (`仅英文`/`纯英文`/`保持英文`/`英文版`/`english only` -> `en`; `仅中文`/`纯中文`/`改为中文`/`中文版` -> `zh`) ALWAYS override mentions of a reference glossary (`中英对照表`/`中英文对照表`). NEVER output unrequested extra language versions.
2. **Zero-Truncation Scientific Symbol & Unit Accuracy**:
   - Preserve every character, digit, decimal, scientific unit (`μM`/`µM`, `mg/kg`, `cm⁻¹`, `kg/m³`, `mA/cm²`, `MPa`, `°C`, `℃`, `Å`, `%`), Greek symbol (`α`, `β`, `γ`, `Δ`, `λ`, `μ`), subscript/superscript, and scientific qualifier verbatim.
   - Adjust CJK+Latin balanced line wrapping, step font size gently within hierarchy, or shift slightly along a clean margin with a crisp leader line — NEVER truncate qualifiers.
3. **Non-Target Invariance & Visual Diff-Overlay QA**:
   - Do NOT alter curves, molecules, cells, arrows, color coding, panel borders, or non-target labels.
   - Generate and inspect `/app/work/diff_overlay.png` (**Source | Output | Red-Highlighted Diff Overlay**) to verify changed pixels stay strictly on target label regions (`0.0002 <= changed_pixel_ratio <= 0.40` guideline).
4. **Runtime Resource Discovery & Honest Verification**:
   - Read `/input/case.json`, `task.md`, and `environment/resources.yaml` safely (never leak credentials). Deliver exact contract-named image files, `label_verification_report.md`, and `/app/output/result.json`.

---

## 5-Step Execution Workflow

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work /app/output

# Step 1 — Inspect inputs, lock language_mode & bilingual_order, check resources
python3 "$SKILL_DIR/scripts/inspect_case.py" --input-dir /input --out /app/work/case_brief.json

# Step 2 — Build locked symbol/unit plan, CJK+Latin wraps & surgical prompt
python3 "$SKILL_DIR/scripts/build_edit_plan.py" \
  --brief /app/work/case_brief.json \
  --plan-out /app/work/edit_plan.json \
  --prompt-out /app/work/edit_prompt.txt

# Step 3 — Execute runtime image-edit/gen model using source image + /app/work/edit_prompt.txt
# Save outputs to /app/output/ using exact filenames required by output_contract.

# Step 4 & 5 — Audit images, build Source|Output|Diff PNG, emit report & validate result.json
python3 "$SKILL_DIR/scripts/audit_text_edit.py" \
  --brief /app/work/case_brief.json \
  --plan /app/work/edit_plan.json \
  --output-dir /app/output \
  --report-out /app/work/audit_report.json \
  --diff-overlay-out /app/work/diff_overlay.png \
  --md-report-out /app/output/label_verification_report.md \
  --sync-result
```

Inspect `/app/work/diff_overlay.png` visually and confirm every label character-by-character against `edit_plan.json`. Re-run targeted repairs (up to 2–3 iterations) naming ONLY defective labels if any typo, clipping, overlap, or unintended redraw appears. Confirm `"passed": true` and `"error_count": 0` in `audit_report.json`.

## Resources
- Bilingual typography, Unicode symbol & QA rules: `references/typography-and-symbol-rules.md`
- Scripts: `scripts/inspect_case.py`, `scripts/build_edit_plan.py`, `scripts/audit_text_edit.py`
- Offline self-test (EN glossary-trap fix, ZH CJK wrap, bilingual, 3 negative guards): `examples/self_test.py`
