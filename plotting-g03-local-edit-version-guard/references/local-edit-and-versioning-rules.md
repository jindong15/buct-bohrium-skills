# Localized Edit & Continuous Version Protection Rules (G03)

## 1. Base-Version Resolution & Lineage Discipline
- Never guess the base image by filename length or timestamp when `case.json` / `task.md` states `base_version`.
- Always resolve the topological order (`inspect_case.py` `execution_order`) so sequential rounds `R1 -> R2 -> R3` strictly chain each prior verified output as the next base image (`R2.base_version == "R1"`).
- Record `base_sha256` and `output_sha256` at every hop.

## 2. Localized Edit Attribute Guidelines
- **Color / Material change**: Preserve 3D shading gradients, specular highlights, surface reflections, and silhouette edges of the modified object while keeping adjacent components untouched.
- **Shape / Component swap**: Match scale, viewing angle, stroke width, and shadow direction of the surrounding panel; use provided replacement asset images directly as visual reference.
- **Zero Fabrication**: Never invent unrequested sub-organelles, new labels, extra arrows, or simulated experimental noise in protected background regions.

## 3. Multi-Round Drift Detection & Recovery
- After each round, inspect both visually AND via `version_audit.py --before <base> --after <output>`:
  1. Confirm the `changed_bbox_px` aligns tightly with the intended target region (if `changed_pixel_ratio` spikes unexpectedly high across the canvas, reject and re-prompt with stronger `[PROTECTED_REGIONS_UNCHANGED]` boundaries).
  2. Confirm every item under `[INHERITED_CONFIRMED_EDITS_LOCK]` is still visually identical to the previous round's confirmed output.
