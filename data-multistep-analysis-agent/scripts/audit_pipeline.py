#!/usr/bin/env python3
"""
audit_pipeline.py (v5) — Non-brittle cross-stage integrity, raw SHA-256 immutability,
finite-JSON, SVG/PNG, and list-path numeric backfill auditor for
data-multistep-analysis-agent (agent-6aefb2fd).

Verifies exact numeric reconciliation between stage2/stage3 JSON, backfill_manifest.json,
and result.json (<= 1e-4) WITHOUT brittle Markdown backtick regexes so the agent can
freely enrich analysis_report.md with case-specific insights.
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


def _resolve_list_path(obj: Any, path: List[str]) -> Any:
    cur = obj
    for key in path:
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            return None
    return cur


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
    s3_raw = (work_dir / "stage3_stats.json").read_text(encoding="utf-8")
    if re.search(r"\b(?:NaN|Infinity|-Infinity)\b", s3_raw):
        errors.append("stage3_stats.json contains non-finite NaN/Infinity tokens.")
    s3 = json.loads(s3_raw)
    s5 = json.loads((work_dir / "stage5_report_audit.json").read_text(encoding="utf-8"))

    # 1. Verify raw inputs untouched
    in_dir = Path(s1["input_dir"])
    for rel, orig_hash in (s1.get("raw_checksums") or {}).items():
        fp = in_dir / rel
        if not fp.is_file() or _sha256(fp) != orig_hash:
            errors.append(f"Raw input integrity violation: {rel}")

    # 2. Verify required output artifacts exist & non-empty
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

    # 4. List-path backfill manifest reconciliation (safe for dotted column names like sepal.length)
    bm_p = work_dir / "backfill_manifest.json"
    if bm_p.is_file():
        bm = json.loads(bm_p.read_text(encoding="utf-8"))
        cache = {"stage2_clean.json": s2, "stage3_stats.json": s3}
        for mname, entry in bm.items():
            src_obj = cache.get(entry.get("source_file", ""))
            expected = _resolve_list_path(src_obj, entry.get("path") or [])
            got = entry.get("value")
            if expected is not None and got is not None:
                if abs(float(got) - float(expected)) > 1e-4:
                    errors.append(f"Backfill drift for '{mname}': manifest={got} vs source={expected} (> 1e-4).")
    else:
        warnings.append("backfill_manifest.json not found; skipped list-path check.")

    # 5. Verify result.json finite + numeric parity + Harbor contract
    res_p = out_dir / "result.json"
    if res_p.is_file():
        raw_res = res_p.read_text(encoding="utf-8")
        if re.search(r"\b(?:NaN|Infinity|-Infinity)\b", raw_res):
            errors.append("result.json contains non-finite NaN/Infinity tokens.")
        res = json.loads(raw_res)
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
        # Reconcile key metrics in result.json against stage2/stage3
        r_bm = res.get("backfilled_metrics") or {}
        if r_bm.get("rows_raw") is not None and abs(float(r_bm["rows_raw"]) - float(s2["rows_raw"])) > 1e-4:
            errors.append(f"result.json rows_raw drift: {r_bm['rows_raw']} vs {s2['rows_raw']}")
        t_col = s3.get("target_col")
        t_desc = (s3["primary"].get("descriptives") or {}).get(t_col, {}) if t_col else {}
        if r_bm.get("target_mean") is not None and t_desc.get("mean") is not None:
            if abs(float(r_bm["target_mean"]) - float(t_desc["mean"])) > 1e-4:
                errors.append(f"result.json target_mean drift: {r_bm['target_mean']} vs {t_desc['mean']}")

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
    ap = argparse.ArgumentParser(description="Audit 5-stage pipeline checkpoints, raw SHA-256 & list-path backfill (v5).")
    ap.add_argument("--work-dir", default="/app/work/pipeline")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--case", default=None)
    ap.add_argument("--out-audit", default=None)
    args = ap.parse_args()

    rep = audit_pipeline(Path(args.work_dir), Path(args.out_dir), Path(args.case) if args.case else None)
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
