#!/usr/bin/env python3
"""
audit_pub_figure.py (v3) — Non-destructive publication figure & reconciliation auditor.

Checks (NEVER overwrites custom agent-authored fields in result.json):
  1. Raw input SHA-256 immutability vs viz_profile.json.
  2. Output SVG XML validity, editable <text> presence, and zero embedded raster <image>.
  3. Output PNG header integrity & dimensions.
  4. 1-to-1 numeric reconciliation between figure_data_manifest.json and figure_caption.md.
  5. Strict finite result.json (`allow_nan=False`), case_id & output_contract compliance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _png_dims(path: Path):
    data = path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    return None


def _extract_nums(txt: str) -> List[float]:
    vals: List[float] = []
    for m in re.finditer(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", txt):
        try:
            v = float(m.group(0))
            if math.isfinite(v):
                vals.append(v)
        except ValueError:
            continue
    return vals


def audit(profile_path: Path, output_dir: Path) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    prof = json.loads(profile_path.read_text(encoding="utf-8", errors="replace"))

    # 1. Raw input integrity
    for fm in prof.get("files") or []:
        p = Path(fm["path"])
        if not p.is_file():
            errors.append(f"Raw input missing: {fm['rel_path']}")
        elif _sha256(p) != fm.get("sha256"):
            errors.append(f"Raw input mutated (SHA-256 mismatch): {fm['rel_path']}")

    # 2. SVG checks (valid XML, editable text, no embedded raster <image>)
    svgs = sorted(output_dir.glob("*.svg"))
    pngs = sorted(output_dir.glob("*.png"))
    if not svgs and not pngs:
        errors.append("No figure files (.svg or .png) found in output directory.")
    for sp in svgs:
        try:
            root = ET.fromstring(sp.read_text(encoding="utf-8", errors="replace"))
            tags = [el.tag.split("}")[-1].lower() for el in root.iter()]
            if "image" in tags:
                errors.append(f"SVG {sp.name} contains embedded raster <image> element (must be pure editable vector).")
            if "text" not in tags:
                warnings.append(f"SVG {sp.name} has no editable <text> elements.")
        except Exception as exc:
            errors.append(f"Invalid SVG XML in {sp.name}: {exc}")

    # 3. PNG header integrity
    for pp in pngs:
        dims = _png_dims(pp)
        if dims is None or dims[0] < 100 or dims[1] < 100:
            errors.append(f"Corrupt or tiny PNG header: {pp.name} ({dims})")

    # 4. 1-to-1 reconciliation: figure_data_manifest.json <-> figure_caption.md
    manifest_p = output_dir / "figure_data_manifest.json"
    caption_p = output_dir / "figure_caption.md"
    reconciled = 0
    if manifest_p.is_file() and caption_p.is_file():
        try:
            man = json.loads(manifest_p.read_text(encoding="utf-8", errors="replace"))
            cnums = _extract_nums(caption_p.read_text(encoding="utf-8", errors="replace"))
            for m in man.get("metrics") or []:
                expected = float(m["value"])
                tol = float(m.get("tol", 1e-4))
                if not any(abs(cn - expected) <= max(tol, abs(expected) * 1e-4) for cn in cnums):
                    errors.append(f"Caption reconciliation drift: {m.get('panel')} {m.get('label')}={expected} not found in figure_caption.md.")
                reconciled += 1
        except Exception as exc:
            errors.append(f"Failed manifest reconciliation: {exc}")
    else:
        if not caption_p.is_file():
            warnings.append("Standalone figure_caption.md missing.")

    # 5. Strict finite result.json + output_contract
    res_p = output_dir / "result.json"
    res_obj: Dict[str, Any] = {}
    if not res_p.is_file():
        errors.append("Missing required result.json.")
    else:
        try:
            loaded = json.loads(
                res_p.read_text(encoding="utf-8", errors="replace"),
                parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-finite JSON token: {c}")),
            )
            if isinstance(loaded, dict):
                res_obj = loaded
            else:
                errors.append("result.json root must be a JSON object.")
        except Exception as exc:
            errors.append(f"Invalid/non-finite result.json: {exc}")
    if res_obj:
        exp_cid = str(prof.get("case_id") or "").strip()
        if exp_cid and str(res_obj.get("case_id") or "").strip() != exp_cid:
            errors.append(f"case_id mismatch: expected {exp_cid!r}, got {res_obj.get('case_id')!r}")
        for req in ("case_id", "status"):
            if req not in res_obj:
                errors.append(f"result.json missing unified field: {req}")
        contract = prof.get("output_contract") or {}
        inner = res_obj.get("result") if isinstance(res_obj.get("result"), dict) else {}
        req_fields = contract.get("required_fields") or contract.get("mandatory_fields") or []
        if isinstance(req_fields, list):
            for f in req_fields:
                fn = f.get("name") if isinstance(f, dict) else str(f)
                if fn not in res_obj and fn not in inner:
                    errors.append(f"Missing output_contract mandatory field: {fn}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "svgs": [p.name for p in svgs],
        "pngs": [p.name for p in pngs],
        "metrics_reconciled": reconciled,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-destructive publication figure auditor (v3).")
    ap.add_argument("--profile", default="/app/work/viz/viz_profile.json")
    ap.add_argument("--output-dir", default="/app/output")
    ap.add_argument("--out-audit", default="/app/work/viz/audit_report.json")
    args = ap.parse_args()
    rep = audit(Path(args.profile), Path(args.output_dir))
    op = Path(args.out_audit); op.parent.mkdir(parents=True, exist_ok=True)
    op.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
