#!/usr/bin/env python3
"""
audit_pipeline.py — End-to-end cross-stage integrity, raw SHA-256 immutability,
SVG/PNG check, and numeric backfill reconciliation auditor for
data-multistep-analysis-agent (agent-6aefb2fd).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_pipeline(work_dir: Path, out_dir: Path, case_path: Optional[Path] = None) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    req_stages = ["stage1_ingest.json", "stage2_clean.json", "stage3_stats.json", "stage4_viz.json", "stage5_report_audit.json"]
    for sf in req_stages:
        if not (work_dir / sf).is_file():
            errors.append(f"Missing stage checkpoint: {sf}")
    if errors:
        return {"passed": False, "error_count": len(errors), "errors": errors, "warnings": warnings}

    s1 = json.loads((work_dir / "stage1_ingest.json").read_text(encoding="utf-8"))
    s2 = json.loads((work_dir / "stage2_clean.json").read_text(encoding="utf-8"))
    s3 = json.loads((work_dir / "stage3_stats.json").read_text(encoding="utf-8"))
    s5 = json.loads((work_dir / "stage5_report_audit.json").read_text(encoding="utf-8"))

    # 1. Verify raw inputs untouched
    in_dir = Path(s1["input_dir"])
    for rel, orig_hash in (s1.get("raw_checksums") or {}).items():
        fp = in_dir / rel
        if not fp.is_file() or _sha256(fp) != orig_hash:
            errors.append(f"Raw input integrity violation: {rel}")

    # 2. Verify output artifacts exist
    for fname in ("cleaned_dataset.csv", "figure_main.svg", "figure_main.png", "analysis_report.md", "result.json"):
        fp = out_dir / fname
        if not fp.is_file() or fp.stat().st_size == 0:
            errors.append(f"Missing or empty output artifact: {fname}")

    # 3. Validate SVG XML
    svg_p = out_dir / "figure_main.svg"
    if svg_p.is_file():
        try:
            root = ET.fromstring(svg_p.read_text(encoding="utf-8"))
            tags = [el.tag.split("}")[-1].lower() for el in root.iter()]
            if "image" in tags or "text" not in tags:
                errors.append("figure_main.svg must contain editable <text> and zero embedded raster <image>.")
        except Exception as exc:
            errors.append(f"Invalid SVG XML: {exc}")

    # 4. Cross-check report backfilled numbers against stage3_stats.json (tol <= 1e-4)
    rep_md = (out_dir / "analysis_report.md").read_text(encoding="utf-8") if (out_dir / "analysis_report.md").is_file() else ""
    t_col = s3.get("target_col")
    t_desc = (s3["primary"].get("descriptives") or {}).get(t_col, {}) if t_col else {}

    def _check_num_in_report(label: str, expected: Optional[float]) -> None:
        if expected is None:
            return
        m = re.search(rf"`{re.escape(label)}`:\s*([+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?)", rep_md, re.IGNORECASE)
        if not m:
            errors.append(f"analysis_report.md missing backfilled metric `{label}`.")
            return
        got = float(m.group(1))
        if abs(got - float(expected)) > 1e-4:
            errors.append(f"Number drift for `{label}`: report={got} vs stage3/stage2={expected} (> 1e-4).")

    _check_num_in_report("rows_raw", float(s2["rows_raw"]))
    _check_num_in_report("rows_cleaned", float(s2["rows_cleaned"]))
    _check_num_in_report("target_mean", t_desc.get("mean"))
    _check_num_in_report("target_sd", t_desc.get("sd"))

    # 5. Verify result.json & Harbor contract
    res_p = out_dir / "result.json"
    if res_p.is_file():
        res = json.loads(res_p.read_text(encoding="utf-8"))
        exp_cid = str(s1.get("case_id") or "")
        if case_path and case_path.is_file():
            cdata = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            exp_cid = str(cdata.get("case_id") or cdata.get("id") or exp_cid)
        if exp_cid and str(res.get("case_id") or "") != exp_cid:
            errors.append(f"result.json case_id mismatch: '{res.get('case_id')}' != '{exp_cid}'.")
        for req in ("status", "sources", "uncertainty"):
            if req not in res:
                errors.append(f"result.json missing required Harbor field '{req}'.")
        for ck in s1.get("output_contract_keys") or []:
            if ck not in res:
                errors.append(f"result.json missing output_contract field '{ck}'.")

    return {
        "passed": len(errors) == 0,
        "checkpoints_verified": len(req_stages),
        "backfilled_metrics": s5.get("backfilled_metrics"),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit 5-stage pipeline checkpoints, raw SHA-256 & numeric backfill.")
    parser.add_argument("--work-dir", default="/app/work/pipeline")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()

    rep = audit_pipeline(Path(args.work_dir), Path(args.out_dir), Path(args.case) if args.case else None)
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
