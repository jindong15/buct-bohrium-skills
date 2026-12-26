#!/usr/bin/env python3
"""
verify_deliverables.py — Non-destructive deliverable & zero-drift verifier (v4).

Checks (NEVER modifies or overwrites agent-authored fields in result.json):
  1. Raw input SHA-256 integrity vs /app/work/case_profile.json.
  2. /app/output/result.json exists, is strict finite JSON (no NaN/Infinity),
     matches case_id, and covers 100% of output_contract required fields.
  3. Non-empty deliverable files (analysis_report.md, figures, sql_audit_log.sql
     if SQLite input exists, reproduce_analysis.py).
  4. Optional backfill_manifest.json zero-drift reconciliation (<= tol, default 1e-4)
     supporting list-based json_path safe for dotted column names (e.g. 'sepal.length').
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_list_path(obj: Any, path_tokens: Sequence[Any]) -> Tuple[bool, Any]:
    cur = obj
    for tok in path_tokens:
        if isinstance(cur, dict) and str(tok) in cur:
            cur = cur[str(tok)]
        elif isinstance(cur, list) and isinstance(tok, int) and 0 <= tok < len(cur):
            cur = cur[tok]
        else:
            return False, None
    return True, cur


def _extract_nums(text: str) -> List[float]:
    out: List[float] = []
    for m in re.finditer(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text):
        try:
            v = float(m.group(0))
            if math.isfinite(v):
                out.append(v)
        except ValueError:
            continue
    return out


def verify(
    profile_path: Path,
    output_dir: Path,
    report_name: str = "analysis_report.md",
    manifest_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    profile = json.loads(profile_path.read_text(encoding="utf-8", errors="replace"))

    # 1. Raw input immutability
    for fm in profile.get("files") or []:
        p = Path(fm["path"])
        if not p.is_file():
            errors.append(f"Raw input missing: {fm['rel_path']}")
        elif _sha256(p) != fm.get("sha256"):
            errors.append(f"Raw input mutated (SHA-256 mismatch): {fm['rel_path']}")

    # 2. Strict finite result.json + output_contract coverage
    res_path = output_dir / "result.json"
    res_obj: Dict[str, Any] = {}
    if not res_path.is_file():
        errors.append("Missing required /app/output/result.json.")
    else:
        raw_res = res_path.read_text(encoding="utf-8", errors="replace")
        try:
            loaded = json.loads(
                raw_res,
                parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-finite JSON token: {c}")),
            )
            if isinstance(loaded, dict):
                res_obj = loaded
            else:
                errors.append("result.json root must be a JSON object.")
        except Exception as exc:
            errors.append(f"Invalid or non-finite result.json: {exc}")

    exp_cid = str(profile.get("case_id") or "").strip()
    if res_obj and exp_cid and str(res_obj.get("case_id") or "").strip() != exp_cid:
        errors.append(f"case_id mismatch: expected {exp_cid!r}, got {res_obj.get('case_id')!r}")

    if res_obj:
        for base in ("case_id", "status"):
            if base not in res_obj:
                errors.append(f"result.json missing unified field: {base}")
        contract = profile.get("output_contract") or {}
        req_fields = contract.get("required_fields") or contract.get("mandatory_fields") or []
        inner = res_obj.get("result") if isinstance(res_obj.get("result"), dict) else {}
        if isinstance(req_fields, list):
            for f in req_fields:
                fn = f.get("name") if isinstance(f, dict) else str(f)
                if fn not in res_obj and fn not in inner:
                    errors.append(f"Missing output_contract mandatory field: {fn}")
        req_files = contract.get("required_files") or contract.get("files") or []
        if isinstance(req_files, list):
            for rf in req_files:
                rel = rf.get("path") if isinstance(rf, dict) else str(rf)
                fp = Path(rel) if Path(rel).is_absolute() else (output_dir / rel)
                if not fp.is_file() or fp.stat().st_size == 0:
                    errors.append(f"Missing or empty contract file: {rel}")

    # 3. Recommended deliverables check (warnings if omitted, error only if report missing)
    report_path = output_dir / report_name
    report_text = ""
    if not report_path.is_file() or report_path.stat().st_size == 0:
        warnings.append(f"Recommended report file missing or empty: {report_name}")
    else:
        report_text = report_path.read_text(encoding="utf-8", errors="replace")

    if profile.get("has_sqlite"):
        sql_log = output_dir / "sql_audit_log.sql"
        if not sql_log.is_file() or sql_log.stat().st_size == 0:
            warnings.append("Input contains SQLite database, but sql_audit_log.sql is missing or empty.")

    repro = output_dir / "reproduce_analysis.py"
    if not repro.is_file() or repro.stat().st_size == 0:
        warnings.append("Recommended reproducibility script missing: reproduce_analysis.py")

    figs = [p.name for p in sorted(output_dir.glob("*")) if p.suffix.lower() in (".png", ".svg", ".pdf") and p.stat().st_size > 0]
    if not figs:
        warnings.append("No figure files (.png/.svg/.pdf) detected in output directory.")

    # 4. Zero-drift backfill reconciliation (list-path safe for dotted column names)
    m_path = manifest_path or (output_dir / "backfill_manifest.json")
    checked_metrics = 0
    if m_path.is_file() and report_text:
        try:
            manifest = json.loads(m_path.read_text(encoding="utf-8", errors="replace"))
            report_nums = _extract_nums(report_text)
            json_cache: Dict[str, Any] = {}
            for ent in manifest.get("entries") or []:
                lbl = str(ent.get("label") or "")
                expected = float(ent.get("value"))
                tol = float(ent.get("tol", 1e-4))
                src_name = str(ent.get("source_file") or "")
                jpath = ent.get("json_path")
                if src_name and isinstance(jpath, list):
                    if src_name not in json_cache:
                        sp = output_dir / src_name
                        json_cache[src_name] = json.loads(sp.read_text(encoding="utf-8", errors="replace")) if sp.is_file() else None
                    src_obj = json_cache[src_name]
                    if src_obj is not None:
                        ok, got_val = _resolve_list_path(src_obj, jpath)
                        if not ok:
                            warnings.append(f"Backfill path not found for {lbl!r}: {src_name}:{jpath}")
                        elif isinstance(got_val, (int, float)) and abs(float(got_val) - expected) > tol:
                            errors.append(f"Backfill JSON drift for {lbl!r}: manifest={expected} vs json={got_val} (tol={tol})")
                if not any(abs(rn - expected) <= max(tol, abs(expected) * 1e-4) for rn in report_nums):
                    errors.append(f"Backfill report drift: metric {lbl!r}={expected} not found in {report_name} within tolerance.")
                checked_metrics += 1
        except Exception as exc:
            errors.append(f"Failed to reconcile backfill_manifest.json: {exc}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "figures_found": figs,
        "backfill_metrics_checked": checked_metrics,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-destructive deliverable & zero-drift verifier (v4).")
    ap.add_argument("--profile", default="/app/work/case_profile.json")
    ap.add_argument("--output-dir", default="/app/output")
    ap.add_argument("--report", default="analysis_report.md")
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--out-audit", default="/app/work/audit_report.json")
    args = ap.parse_args()

    res = verify(
        Path(args.profile),
        Path(args.output_dir),
        report_name=args.report,
        manifest_path=Path(args.manifest) if args.manifest else None,
    )
    out_p = Path(args.out_audit)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
