---
name: plotting-g03-local-edit-version-guard
description: Localized scientific figure modification and multi-round continuous version protection workflow for Harbor G03 tasks. Resolves exact round-to-base-version DAGs, enforces cumulative inheritance of all prior confirmed edits, locks protected non-target regions, tracks SHA-256 lineage, generates before/after comparison strips and change logs, and validates result.json against output_contract.
---

# Localized Figure Editing & Continuous Version Guard (`challenge-0000dcf9` / G03)

Executes single-round and multi-round local scientific illustration edits (color, material, shape, or replacement-asset swap) without drifting unrequested regions or losing previously confirmed round edits.

---

## Core Rules (Non-Negotiable)

1. **Strict Base-Version Resolution**:
   - Before editing any round `R_k`, verify its exact `base_version` (`v0`, `v1`, `R_{k-1}`, etc.) from `case.json` / `task.md`.
   - In sequential chains, Round `k` MUST use Round `k-1`'s verified output as base — NEVER accidentally revert to `v0` unless a branch explicitly specifies `v0`.
2. **Cumulative Inheritance Lock**:
   - Every multi-round prompt MUST inject `[INHERITED_CONFIRMED_EDITS_LOCK]` listing every confirmed change from ancestor rounds so later edits never revert earlier changes.
3. **Protected Region & Scientific Integrity**:
   - Non-target structures, backgrounds, axes, labels, and layout MUST stay unchanged. Never invent experimental details that were not in the input or replacement assets.
4. **Honest Before/After Comparison & Lineage**:
   - Record base SHA-256 -> output SHA-256 per round, emit real modified images + before/after comparison strip & concise change record + contract-compliant `/app/output/result.json`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_case.py` | Parses `case.json`, `task.md`, and `environment/resources.yaml`, hashes input/asset images, and emits topological round DAG `/app/work/version_plan.json`. |
| `scripts/build_round_prompt.py` | Generates a per-round 4-block locked prompt (`[BASE_VERSION]`, `[EXACT_LOCAL_EDIT]`, `[INHERITED_CONFIRMED_EDITS_LOCK]`, `[PROTECTED_REGIONS_UNCHANGED]`). |
| `scripts/version_audit.py` | Verifies base-version lineage, computes localized pixel change stats, optionally builds side-by-side before/after comparison PNGs (with PIL), writes concise change records, and validates `/app/output/result.json` against `output_contract`. |
| `references/local-edit-and-versioning-rules.md` | Material/color/asset-swap editing guidelines, lighting/edge blending, inheritance locking, and drift recovery. |
| `examples/self_test.py` | Tests a 2-round continuous version chain (`v0 -> R1 -> R2`) in `tempfile`, verifying SHA-256 lineage, localized diff metrics, before/after comparison PNG, and wrong-base-version detection. |

---

## 4-Step Execution Workflow

### Step 1 — Inspect Case & Resolve Multi-Round Version DAG (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/inspect_case.py" \
  --input-dir /input \
  --out /app/work/version_plan.json
```
Read `/app/work/version_plan.json` and `references/local-edit-and-versioning-rules.md`. Verify every round's ID, base version dependency, local edit spec, protected regions, replacement assets, available runtime image-edit model, and `output_contract`.

### Step 2 — Iterate Rounds in Topological Order
For each round `round_id` in `version_plan.json["execution_order"]`:
1. Confirm the exact resolved base image file exists (for `R_k` depending on `R_{k-1}`, point to `R_{k-1}`'s verified output!).
2. Build the round-locked prompt:
   ```bash
   python3 "$SKILL_DIR/scripts/build_round_prompt.py" \
     --plan /app/work/version_plan.json \
     --round-id "<round_id>" \
     --base-image "<resolved_base_image_path>" \
     --out "/app/work/prompt_<round_id>.txt"
   ```
3. Invoke the image-edit model declared in `environment/resources.yaml` passing `[base_image, ...replacement_assets]` and the round prompt; save output at exact contract path (or `/app/work/<round_id>.png` if intermediate).
4. Inspect the result visually AND record diff metrics:
   - Verify the target edit (`color`/`material`/`shape`/`asset`) is accurately integrated.
   - Verify ALL inherited edits from ancestor rounds remain intact.
   - Verify protected regions did not drift. Retry up to 2 times if drift or reversion occurs.

### Step 3 — Generate Before/After Comparison, Change Record & `result.json`
Generate any requested before/after comparison image (e.g., via `version_audit.py --compare ...`) plus concise change record and `/app/output/result.json` containing `case_id`, round lineage (`round_id`, `base_version`, `base_sha256`, `output_file`, `output_sha256`, `inherited_edits`), all `output_contract` fields, `evidence`, `status`, and `uncertainties`.

### Step 4 — Deterministic Lineage & Contract Audit
```bash
python3 "$SKILL_DIR/scripts/version_audit.py" \
  --plan /app/work/version_plan.json \
  --output-dir /app/output \
  --report-out /app/work/version_audit.json
```
Confirm `"passed": true` and `"error_count": 0` before finalizing.
