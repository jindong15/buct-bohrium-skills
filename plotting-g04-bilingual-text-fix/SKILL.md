---
name: plotting-g04-bilingual-text-fix
description: Scientific figure text correction and English/Chinese/bilingual typography workflow for Harbor G04 tasks (challenge-f2630d48, v3). Locks exact language version (explicit target-only rules override bilingual glossary mentions), detects bilingual_order, locks expanded Unicode scientific symbols & units (µ/μ, ℃, °C, Å, MPa, kg/m³, mA/cm², cm⁻¹), computes CJK+Latin balanced wraps, emits surgical non-target-invariant image-edit prompts, builds Source|Output diff overlay & magnified change-region zoom crop strictly under /app/work/, and runs merge-safe non-blocking contract auditing.
---

# Scientific Figure Text Correction & Bilingual Layout (`challenge-f2630d48` / G04 — v3)

Corrects misspelled labels, missing Greek letters/subscripts/units, long labels, and English/Chinese/bilingual typography in scientific figures while keeping every non-target curve, arrow, shape, color, and background pixel 100% identical.

## Core Rules (Non-Negotiable)

1. **Strict Language Version Lock (`en` / `zh` / `bilingual`)**:
   - Output ONLY the exact language version required by `/input/case.json` and `task.md`.
   - Explicit target-only rules (`仅英文`/`纯英文`/`保持英文`/`英文版`/`english only` -> `en`; `仅中文`/`纯中文`/`改为中文`/`中文版` -> `zh`) ALWAYS override mentions of a reference glossary (`中英对照表`/`中英文对照表`). NEVER save unrequested extra language versions in `/app/output/`.
2. **Verbatim Scientific Symbol & Unit Accuracy**:
   - Preserve every character, digit, decimal, unit (`μM`/`µM`, `mg/kg`, `cm⁻¹`, `kg/m³`, `mA/cm²`, `MPa`, `°C`, `℃`, `Å`, `%`), Greek symbol (`α`, `β`, `γ`, `Δ`, `λ`, `μ`), subscript/superscript, and scientific qualifier verbatim.
   - Wrap symmetrically (CJK+Latin balanced), adjust font size gently within hierarchy, or shift slightly along a clean margin with a crisp leader line — NEVER drop qualifiers to fit a box.
3. **Pixel-Level Non-Target Invariance**:
   - Prompt the image-edit model with explicit quoted replacements, spatial anchors, and: `"KEEP ALL NON-TARGET CURVES, ARROWS, SHAPES, COLORS, AND BACKGROUND PIXELS 100% IDENTICAL."`
4. **Clean Output Hygiene**:
   - Keep ALL QA artifacts (`diff_overlay.png`, `diff_zoom.png`, `edit_prompt.txt`, `audit_report.json`) strictly under `/app/work/`. Keep `/app/output/` clean with ONLY the contract-named target image(s), `label_verification_report.md` (if requested/helpful), and `/app/output/result.json`.

## 4-Step Execution Workflow

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work /app/output

# Step 1 — Inspect case.json, task.md, environment/resources.yaml & lock language_mode
python3 "$SKILL_DIR/scripts/inspect_case.py" --input-dir /input --out /app/work/case_brief.json

# Step 2 — Build locked symbol/unit plan, CJK+Latin wraps & surgical edit prompt
python3 "$SKILL_DIR/scripts/build_edit_plan.py" \
  --brief /app/work/case_brief.json \
  --plan-out /app/work/edit_plan.json \
  --prompt-out /app/work/edit_prompt.txt
```

**Step 3 — Call runtime image-edit/gen tool & visually verify**:
- Pass the source figure + `/app/work/edit_prompt.txt` (spatial anchors, font hierarchy, exact quoted replacements, and strict non-target invariance) to the runtime image-edit model. Save the edited figure to `/app/output/` using the exact filename required by `output_contract`.
- Generate visual diff & magnified change-region crops in `/app/work/` and run the non-blocking contract audit:

```bash
# Step 4 — Generate /app/work/diff_overlay.png & diff_zoom.png + contract check (merge-safe)
python3 "$SKILL_DIR/scripts/audit_text_edit.py" \
  --brief /app/work/case_brief.json \
  --plan /app/work/edit_plan.json \
  --output-dir /app/output \
  --report-out /app/work/audit_report.json \
  --diff-overlay-out /app/work/diff_overlay.png \
  --zoom-out /app/work/diff_zoom.png \
  --md-report-out /app/work/label_verification_report.md \
  --sync-result
```

Inspect **both** `/app/work/diff_overlay.png` and `/app/work/diff_zoom.png` character-by-character against `edit_plan.json`. **If even 1 typo, missing symbol/unit, overlap, clipping, or artwork drift appears, execute 1 targeted repair pass naming ONLY the defective label(s) and re-inspect.** (Pass `--md-report-out /app/output/label_verification_report.md` if `output_contract` requests a markdown verification report.)

`audit_text_edit.py` blocks ONLY fatal contract/artifact defects (`result.json` JSON/schema/`case_id`, missing/empty/corrupt output images, invalid SVG XML); heuristic text/symbol/drift checks emit non-blocking `warnings` so accurate visual edits are never falsely rejected. `--sync-result` only fills missing keys and never overwrites custom fields you wrote.

## Resources
- Bilingual typography, Unicode symbol & QA rules: `references/typography-and-symbol-rules.md`
- Scripts: `scripts/inspect_case.py`, `scripts/build_edit_plan.py`, `scripts/audit_text_edit.py`
- Offline self-test: `examples/self_test.py`
