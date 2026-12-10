#!/usr/bin/env python3
"""
build_round_prompt.py — Emits a 4-block constraint-locked edit prompt for a single
round of plotting-g03-local-edit-version-guard so earlier edits & protected zones
are never overwritten.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_prompt(plan: Dict[str, Any], round_id: str, base_image: Path) -> str:
    rounds = {r["round_id"]: r for r in (plan.get("rounds") or [])}
    if round_id not in rounds:
        raise KeyError(f"Unknown round_id {round_id!r}; available={list(rounds.keys())}")
    r = rounds[round_id]
    base_sha = _sha256(base_image) if base_image.is_file() else "MISSING_FILE"

    inherited = r.get("inherited_confirmed_edits") or []
    protected = r.get("protected_regions") or []
    assets = r.get("replacement_assets") or []

    lines: List[str] = [
        f"Perform ONE localized scientific illustration edit for round {round_id} on the provided base image.",
        "",
        "[BASE_VERSION]",
        f"- Expected logical base: {r.get('base_version')}",
        f"- Actual base image path: {base_image} (sha256: {base_sha})",
        "",
        "[EXACT_LOCAL_EDIT]",
        f"- Target object / region: {r.get('target_object') or 'as specified in task'}",
        f"- Modification: {r.get('edit_instruction') or 'as specified in task'}",
    ]
    if assets:
        lines.append(f"- Use exact replacement asset(s): {', '.join(str(a) for a in assets)}")
    lines.extend(
        [
            "- Seamlessly match scene perspective, lighting, shading, and line weight at the edit boundary.",
            "",
            "[INHERITED_CONFIRMED_EDITS_LOCK]",
        ]
    )
    if inherited:
        for anc in inherited:
            lines.append(
                f"- KEEP CONFIRMED ({anc['round_id']}): {anc['target_object']} -> {anc['edit_instruction']} (DO NOT revert!)"
            )
    else:
        lines.append("- None (first edit round on initial base image).")

    lines.extend(["", "[PROTECTED_REGIONS_UNCHANGED]"])
    if isinstance(protected, list) and protected:
        for p in protected:
            lines.append(f"- Preserve verbatim: {p}")
    elif isinstance(protected, str) and protected:
        lines.append(f"- Preserve verbatim: {protected}")
    else:
        lines.append("- Keep ALL non-target objects, labels, arrows, scales, and background pixels completely unchanged.")
    lines.append("- Never fabricate new experimental details not present in inputs or replacement assets.")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build 4-block locked prompt for a G03 edit round.")
    parser.add_argument("--plan", default="/app/work/version_plan.json")
    parser.add_argument("--round-id", required=True)
    parser.add_argument("--base-image", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8", errors="replace"))
    prompt = build_prompt(plan, args.round_id, Path(args.base_image))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(prompt, encoding="utf-8")
    print(f"Wrote round prompt for {args.round_id} -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
